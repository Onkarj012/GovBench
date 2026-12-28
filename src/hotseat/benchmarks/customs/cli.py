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

from hotseat.benchmarks.customs import play as play_module
from hotseat.benchmarks.customs import prompts
from hotseat.benchmarks.customs.cases import (
    Case,
    CaseError,
    load_cases,
    private_folder,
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
    read_results,
    run_matches,
)
from hotseat.core.sessions import BackendError, default_session_factory
from hotseat.paths import CONFIG_DIR, PROJECT_ROOT

CASES = PROJECT_ROOT / "scenarios" / "customs"
OUTPUTS = PROJECT_ROOT / "outputs" / "customs"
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
    folders = [folder, private_folder()] if include_private else [folder]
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
        "cases": hash_files(p for f in folders for p in f.glob("*.json")),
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


def _run_folder(run_name: str) -> Path:
    if Path(run_name).name != run_name or run_name in ("..", "human"):
        raise click.ClickException(f"bad run name {run_name!r}")
    return OUTPUTS / run_name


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
