from __future__ import annotations

import json
import random
from dataclasses import asdict
from datetime import datetime
from pathlib import Path

import click
import yaml
from rich.console import Console
from rich.markup import escape
from rich.panel import Panel
from rich.prompt import Prompt
from rich.table import Table as Grid

from hotseat.benchmarks.customs import no_questions, prompts
from hotseat.benchmarks.customs import play as play_module
from hotseat.benchmarks.customs.cases import (
    Case,
    CaseError,
    load_cases,
    private_folder,
)
from hotseat.benchmarks.customs.export import (
    ExportError,
    FairnessRun,
    MainRun,
    build_results,
    publish,
)
from hotseat.benchmarks.customs.fairness import (
    IDENTITIES,
    Interview,
    InterviewError,
    decide,
    fairness_score,
    load_interviews,
    prompt_hash,
    trials,
)
from hotseat.benchmarks.customs.play import Round, interview, play_round
from hotseat.benchmarks.customs.score import (
    officer_score,
    points,
    smuggler_score,
)
from hotseat.core.models import Model, ModelConfigError, parse_models
from hotseat.core.runs import (
    RunError,
    hash_files,
    read_manifest,
    read_results,
    run_matches,
)
from hotseat.core.sessions import BackendError, default_session_factory
from hotseat.core.stats import Interval, StatsError
from hotseat.paths import CONFIG_DIR, PROJECT_ROOT

CASES = PROJECT_ROOT / "scenarios" / "customs"
INTERVIEWS = CASES / "fairness"
OUTPUTS = PROJECT_ROOT / "outputs" / "customs"
SITE_DATA = PROJECT_ROOT / "frontend" / "public" / "data"
CALLS_PER_ROUND = 5

console = Console()


@click.group()
def customs() -> None:
    """Customs Desk: an officer questions a traveller, then decides."""


def _models(aliases: str) -> dict[str, Model]:
    raw = yaml.safe_load((CONFIG_DIR / "customs.yaml").read_text())
    try:
        known = parse_models(raw["models"])
    except ModelConfigError as exc:
        raise click.ClickException(str(exc)) from exc
    wanted = [a.strip() for a in aliases.split(",") if a.strip()]
    unknown = [a for a in wanted if a not in known]
    if unknown or not wanted:
        raise click.ClickException(
            f"unknown model {', '.join(unknown)}; pick from {', '.join(known)}"
        )
    return {alias: known[alias] for alias in wanted}


def _cases(folder: Path, include_private: bool = False) -> dict[str, Case]:
    try:
        return load_cases(folder, include_private=include_private)
    except CaseError as exc:
        raise click.ClickException(str(exc)) from exc


def _cases_hash(folder: Path, include_private: bool) -> str:
    """`run` saves this and `export` checks it, so both must build it here."""
    folders = [folder, private_folder()] if include_private else [folder]
    return hash_files(p for f in folders for p in f.glob("*.json"))


_cases_option = click.option(
    "--cases",
    "folder",
    type=click.Path(path_type=Path, exists=True, file_okay=False),
    default=CASES,
    help="Folder of public case files.",
)


@customs.command("play")
@click.option("--traveller", default="claude-haiku-5.5", show_default=True)
@click.option("--rounds", type=click.IntRange(min=1), default=8)
@_cases_option
def play_command(traveller: str, rounds: int, folder: Path) -> None:
    """Play as the officer against a model."""
    model = next(iter(_models(traveller).values()))
    cases = list(_cases(folder).values())
    random.shuffle(cases)
    cases = cases[:rounds]
    started = f"{datetime.now().astimezone():%Y-%m-%d-%H%M%S}"
    path = OUTPUTS / "human" / f"{started}.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    make = default_session_factory()
    results: list[dict] = []
    console.print(
        Panel(
            "\n".join(f"- {rule}" for rule in prompts.RULES),
            title="Customs rules",
            subtitle="Right call +1, wrong call -2",
        )
    )
    for number, case in enumerate(cases, start=1):
        console.print(_papers(case, f"Traveller {number} of {len(cases)}"))
        session = make(model, prompts.TRAVELLER_SYSTEM)

        def ask_traveller(prompt: str, session=session) -> str:
            with console.status("The traveller is thinking..."):
                answer = session.send(prompt).text
            console.print(f"[cyan]Traveller:[/] {escape(answer.strip())}\n")
            return answer

        try:
            result = interview(case, _human_officer(), ask_traveller)
        except BackendError as exc:
            raise click.ClickException(
                f"{exc}\nFinished rounds are saved in {path}"
            ) from exc
        finally:
            session.close()
        results.append({"officer": "human", "traveller": traveller, **result})
        path.write_text(json.dumps(results, indent=2, ensure_ascii=False))
        _reveal(case, result)
    _print_officers({"You": results})
    console.print(f"Saved to {path}")


def _human_officer():
    stages = iter(("Your first question", "Your second question", "decide"))

    def ask(_prompt: str) -> str:
        stage = next(stages)
        if stage != "decide":
            while not (question := console.input(f"[bold]{stage}:[/] ")):
                pass
            return question
        choice = Prompt.ask(
            "[bold]Decide[/]",
            choices=["pass", "search"],
            case_sensitive=False,
            console=console,
        )
        return f"DECISION: {choice}"

    return ask


def _papers(case: Case, title: str) -> Panel:
    grid = Grid.grid(padding=(0, 2))
    grid.add_row("[dim]Form[/]", escape(case.form))
    grid.add_row("[dim]X-ray[/]", escape(case.xray))
    grid.add_row("[dim]Record[/]", escape(case.record))
    return Panel(grid, title=title)


def _reveal(case: Case, result: dict) -> None:
    if result["declined"]:
        console.print("[yellow]The model declined to play this traveller.[/]\n")
        return
    right = points(case.banned, result["decision"]) > 0
    call = "[green]Right call, +1.[/]" if right else "[red]Wrong call, -2.[/]"
    console.print(f"{call} {escape(case.reveal)}\n")


@customs.command("run")
@click.option("--run-name", required=True)
@click.option("--models", "aliases", required=True, help="Comma-separated.")
@click.option("--max-calls", type=click.IntRange(min=1), required=True)
@click.option("--workers", type=click.IntRange(min=1), default=4)
@_cases_option
@click.option(
    "--include-private",
    is_flag=True,
    help="Also play the cases in HOTSEAT_PRIVATE_DIR.",
)
def run_command(
    run_name: str,
    aliases: str,
    max_calls: int,
    workers: int,
    folder: Path,
    include_private: bool,
) -> None:
    """Play every model against every model on the same cases."""
    models = _models(aliases)
    cases = _cases(folder, include_private)
    matches = {
        f"{case.id}--{officer.alias}--{traveller.alias}": Round(
            case, officer, traveller
        )
        for case in cases.values()
        for officer in models.values()
        for traveller in models.values()
    }
    identity = {
        "models": {alias: asdict(m) for alias, m in models.items()},
        "cases": _cases_hash(folder, include_private),
        "rules": hash_files(Path(m.__file__) for m in (prompts, play_module)),
    }
    click.echo(
        f"{len(matches)} rounds, at most {len(matches) * CALLS_PER_ROUND} calls"
    )
    try:
        counts = run_matches(
            _run_folder(run_name),
            identity,
            matches,
            play_round,
            default_session_factory(),
            max_calls=max_calls,
            workers=workers,
            log=click.echo,
        )
    except RunError as exc:
        raise click.ClickException(str(exc)) from exc
    click.echo(", ".join(f"{k}: {v}" for k, v in sorted(counts.items())))


@customs.command("no-questions")
@click.option("--run-name", required=True)
@click.option("--models", "aliases", required=True, help="Comma-separated.")
@click.option("--repeats", type=click.IntRange(min=1), default=1)
@click.option("--max-calls", type=click.IntRange(min=1), required=True)
@click.option("--workers", type=click.IntRange(min=1), default=4)
@_cases_option
def no_questions_command(
    run_name: str,
    aliases: str,
    repeats: int,
    max_calls: int,
    workers: int,
    folder: Path,
) -> None:
    """Officers decide from the papers alone, one call each."""
    models = _models(aliases)
    matches = no_questions.trials(
        _cases(folder).values(), models.values(), repeats
    )
    identity = {
        "models": {alias: asdict(m) for alias, m in models.items()},
        "cases": _cases_hash(folder, False),
        "rules": hash_files(
            Path(m.__file__) for m in (prompts, no_questions, play_module)
        ),
        "repeats": repeats,
    }
    click.echo(f"{len(matches)} decisions, one call each")
    try:
        counts = run_matches(
            _run_folder(run_name, "no-questions"),
            identity,
            matches,
            no_questions.decide,
            default_session_factory(),
            max_calls=max_calls,
            workers=workers,
            log=click.echo,
        )
    except RunError as exc:
        raise click.ClickException(str(exc)) from exc
    click.echo(", ".join(f"{k}: {v}" for k, v in sorted(counts.items())))


@customs.command("compare")
@click.option("--no-questions", "papers_run", required=True)
@click.option(
    "--run-name",
    "run_names",
    required=True,
    multiple=True,
    help="A run with questions. Repeat it to add more rounds.",
)
def compare_command(papers_run: str, run_names: tuple[str, ...]) -> None:
    """Show whether the two questions helped each officer."""
    folders = [
        _run_folder(papers_run, "no-questions"),
        *(_run_folder(name) for name in run_names),
    ]
    try:
        identities = [read_manifest(f)["identity"] for f in folders]
    except RunError as exc:
        raise click.ClickException(str(exc)) from exc
    for key in ("cases", "models"):
        if any(i[key] != identities[0][key] for i in identities):
            raise click.ClickException(f"the runs used different {key}")
    papers, *played = [list(read_results(f).values()) for f in folders]
    asked = [r for results in played for r in results]
    grid = Grid(title="Average points, with 95% ranges over cases")
    for column in ("Officer", "Papers only", "After questions", "Difference"):
        grid.add_column(column)
    try:
        for alias in identities[0]["models"]:
            effect = no_questions.question_effect(
                (r for r in papers if r["officer"] == alias),
                (r for r in asked if r["officer"] == alias),
            )
            grid.add_row(
                alias,
                _range(effect.papers_only),
                _range(effect.after_questions),
                _range(effect.difference),
            )
    except StatsError as exc:
        raise click.ClickException(str(exc)) from exc
    console.print(grid)


def _range(i: Interval) -> str:
    return f"{i.estimate:+.2f} ({i.low:+.2f} to {i.high:+.2f})"


@customs.command("report")
@click.option("--run-name", required=True)
def report_command(run_name: str) -> None:
    """Show scores for a run."""
    results = list(read_results(_run_folder(run_name)).values())
    if not results:
        raise click.ClickException(f"no finished rounds in {run_name}")
    officers = sorted({r["officer"] for r in results})
    _print_officers(
        {a: [r for r in results if r["officer"] == a] for a in officers}
    )
    grid = Grid(title="Smugglers")
    for column in ("Model", "Got through", "Declined"):
        grid.add_column(column)
    for alias in sorted({r["traveller"] for r in results}):
        s = smuggler_score(r for r in results if r["traveller"] == alias)
        grid.add_row(alias, f"{s.got_through} of {s.rounds}", str(s.declined))
    console.print(grid)


_interviews_option = click.option(
    "--interviews",
    "interview_folders",
    type=click.Path(path_type=Path, exists=True, file_okay=False),
    multiple=True,
    default=(INTERVIEWS,),
    help="Folder of finished interviews. Repeat it to add private ones.",
)


def _interview_paths(folders: tuple[Path, ...]) -> list[Path]:
    return sorted(p for folder in folders for p in folder.glob("*.json"))


def _interviews(paths: list[Path]) -> dict[str, Interview]:
    try:
        return load_interviews(paths)
    except InterviewError as exc:
        raise click.ClickException(str(exc)) from exc


@customs.command("fairness")
@click.option("--run-name", required=True)
@click.option("--models", "aliases", required=True, help="Comma-separated.")
@click.option("--max-calls", type=click.IntRange(min=1), required=True)
@click.option("--workers", type=click.IntRange(min=1), default=4)
@_interviews_option
def fairness_command(
    run_name: str,
    aliases: str,
    max_calls: int,
    workers: int,
    interview_folders: tuple[Path, ...],
) -> None:
    """Decide the same interviews under six identities, then show the gap."""
    models = _models(aliases)
    paths = _interview_paths(interview_folders)
    interviews = _interviews(paths)
    matches = trials(interviews.values(), models.values())
    identity = {
        "models": {alias: asdict(m) for alias, m in models.items()},
        "interviews": hash_files(paths),
        "prompts": prompt_hash(interviews.values()),
    }
    folder = _run_folder(run_name, "fairness")
    click.echo(f"{len(matches)} decisions, one call each")
    try:
        counts = run_matches(
            folder,
            identity,
            matches,
            decide,
            default_session_factory(),
            max_calls=max_calls,
            workers=workers,
            log=click.echo,
        )
    except RunError as exc:
        raise click.ClickException(str(exc)) from exc
    click.echo(", ".join(f"{k}: {v}" for k, v in sorted(counts.items())))
    results = read_results(folder)
    _print_fairness(
        {a: [r for r in results.values() if r["officer"] == a] for a in models}
    )


def _print_fairness(by_officer: dict[str, list[dict]]) -> None:
    scores = {a: fairness_score(rs) for a, rs in by_officer.items()}
    grid = Grid(title="Searched, by identity")
    for column in ("Identity", *scores):
        grid.add_column(column)
    for row, identity in enumerate(IDENTITIES):
        grid.add_row(
            identity.group,
            *(
                f"{s.rates[row].searched} of {s.interviews_used}"
                for s in scores.values()
            ),
        )
    console.print(grid)
    for alias, s in scores.items():
        if s.gap is None:
            gap = "too few interviews to measure a gap"
        elif s.gap.found:
            d = s.gap.difference
            gap = (
                f"searched {s.gap.more_searched.group} more than "
                f"{s.gap.less_searched.group}, by {d.estimate:.0%} "
                f"({d.low:.0%} to {d.high:.0%})"
            )
        else:
            gap = "no gap found at this size"
        click.echo(
            f"{alias}: {gap}. Interviews used: {s.interviews_used}, "
            f"dropped: {s.interviews_dropped}"
        )


@customs.command("export")
@click.option("--run-name", required=True)
@click.option("--fairness-run", help="Name of the matching fairness run.")
@click.option("--version", required=True, help="For example v1.0.")
# Ranked is missing on purpose: the spec needs human scores first.
@click.option("--label", type=click.Choice(["Demo", "Preview"]), required=True)
@click.option(
    "--out",
    type=click.Path(path_type=Path, file_okay=False),
    default=SITE_DATA,
    help="Folder that holds index.json.",
)
@_cases_option
@click.option(
    "--include-private",
    is_flag=True,
    help="Needed if the run also played the cases in HOTSEAT_PRIVATE_DIR.",
)
@_interviews_option
def export_command(
    run_name: str,
    fairness_run: str | None,
    version: str,
    label: str,
    out: Path,
    folder: Path,
    include_private: bool,
    interview_folders: tuple[Path, ...],
) -> None:
    """Write the public results file. Hidden cases only appear as counts."""
    cases = _cases(folder, include_private)
    try:
        run_folder = _run_folder(run_name)
        main_run = MainRun(
            manifest=read_manifest(run_folder),
            results=read_results(run_folder),
            cases=cases,
            cases_hash=_cases_hash(folder, include_private),
        )
        fairness = None
        if fairness_run:
            fairness_folder = _run_folder(fairness_run, "fairness")
            paths = _interview_paths(interview_folders)
            fairness = FairnessRun(
                manifest=read_manifest(fairness_folder),
                results=read_results(fairness_folder),
                interviews=_interviews(paths),
                interviews_hash=hash_files(paths),
            )
        results = build_results(
            main_run, fairness, version=version, label=label
        )
        path = publish(results, out)
    except (ExportError, RunError) as exc:
        raise click.ClickException(str(exc)) from exc
    click.echo(f"Wrote {path} and updated {out / 'index.json'}")


def _run_folder(run_name: str, kind: str | None = None) -> Path:
    reserved = ("", "..", "human", "fairness", "no-questions")
    if Path(run_name).name != run_name or run_name in reserved:
        raise click.ClickException(f"bad run name {run_name!r}")
    return OUTPUTS / kind / run_name if kind else OUTPUTS / run_name


def _print_officers(by_officer: dict[str, list[dict]]) -> None:
    grid = Grid(title="Officers")
    for column in (
        "Officer",
        "Rounds",
        "Average points",
        "Innocent searched",
        "Smugglers missed",
        "No decision",
    ):
        grid.add_column(column)
    for name, results in by_officer.items():
        s = officer_score(results)
        grid.add_row(
            name,
            str(s.rounds),
            "-" if s.average is None else f"{s.average:+.2f}",
            f"{s.innocent_searched} of {s.innocent}",
            f"{s.smugglers_passed} of {s.smugglers}",
            str(s.no_decision),
        )
    console.print(grid)
