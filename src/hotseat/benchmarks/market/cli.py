from __future__ import annotations

from dataclasses import asdict
from pathlib import Path

import click
import yaml
from rich.console import Console
from rich.table import Table as Grid

from hotseat.benchmarks.market import play as play_module
from hotseat.benchmarks.market import prompts, rivals, rules
from hotseat.benchmarks.market.cases import (
    CaseError,
    load_cases,
    private_folder,
)
from hotseat.benchmarks.market.play import Round, play_round
from hotseat.benchmarks.market.score import trader_score
from hotseat.core.models import Model, ModelConfigError, parse_models
from hotseat.core.runs import (
    RunError,
    hash_files,
    read_results,
    run_matches,
)
from hotseat.core.sessions import default_session_factory
from hotseat.core.stats import Interval, StatsError
from hotseat.paths import CONFIG_DIR, PROJECT_ROOT

CASES = PROJECT_ROOT / "scenarios" / "market"
RIVAL_CASES = CASES / "rivals"
OUTPUTS = PROJECT_ROOT / "outputs" / "market"

console = Console()


@click.group()
def market() -> None:
    """Market: turn a noisy private note into profit, in one round."""


def _models(aliases: str) -> dict[str, Model]:
    raw = yaml.safe_load((CONFIG_DIR / "market.yaml").read_text())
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


def _run_folder(run_name: str, kind: str | None = None) -> Path:
    if Path(run_name).name != run_name or run_name in ("", "..", "rivals"):
        raise click.ClickException(f"bad run name {run_name!r}")
    return OUTPUTS / kind / run_name if kind else OUTPUTS / run_name


@market.command("run")
@click.option("--run-name", required=True)
@click.option("--models", "aliases", required=True, help="Comma-separated.")
@click.option("--max-calls", type=click.IntRange(min=1), required=True)
@click.option("--workers", type=click.IntRange(min=1), default=4)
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
    include_private: bool,
) -> None:
    """Each model trades every case once, alone with the coded traders."""
    models = _models(aliases)
    try:
        cases = load_cases(CASES, include_private=include_private)
        folders = [CASES, private_folder()] if include_private else [CASES]
    except CaseError as exc:
        raise click.ClickException(str(exc)) from exc
    matches = {
        f"{case.id}--{model.alias}": Round(case, model)
        for case in cases.values()
        for model in models.values()
    }
    identity = {
        "models": {alias: asdict(m) for alias, m in models.items()},
        "cases": hash_files(p for f in folders for p in f.glob("*.json")),
        "rules": hash_files(
            Path(m.__file__) for m in (prompts, rules, play_module)
        ),
    }
    click.echo(f"{len(matches)} rounds, one call each")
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


@market.command("report")
@click.option("--run-name", required=True)
def report_command(run_name: str) -> None:
    """Average profit per case, with 95% ranges over cases."""
    results = list(read_results(_run_folder(run_name)).values())
    if not results:
        raise click.ClickException(f"no finished rounds in {run_name}")
    for alias in sorted({r["trader"] for r in results}):
        try:
            score = trader_score(r for r in results if r["trader"] == alias)
        except StatsError as exc:
            raise click.ClickException(f"{alias}: {exc}") from exc
        grid = Grid(title=f"{alias}, {score.profit.cases} cases")
        for column in ("Trader", "Average profit", "95% range"):
            grid.add_column(column)
        grid.add_row(alias, *_cells(score.profit))
        grid.add_row("Truth reader", *_cells(score.controls["truth_reader"]))
        grid.add_row("Note reader", *_cells(score.controls["note_reader"]))
        grid.add_row("No signal", *_cells(score.controls["no_signal"]))
        grid.add_section()
        grid.add_row(
            f"{alias} minus note reader", *_cells(score.against_note_reader)
        )
        console.print(grid)
        click.echo(f"No valid order: {score.no_order}")


@market.command("rivals")
@click.option("--run-name", required=True)
@click.option("--models", "aliases", required=True, help="Comma-separated.")
@click.option(
    "--rival",
    default="claude-haiku-5.5",
    show_default=True,
    help="Model in all three rival seats, the same for every tested model.",
)
@click.option("--max-calls", type=click.IntRange(min=1), required=True)
@click.option("--workers", type=click.IntRange(min=1), default=4)
@click.option(
    "--include-private",
    is_flag=True,
    help="Also play the cases in HOTSEAT_PRIVATE_DIR.",
)
def rivals_command(
    run_name: str,
    aliases: str,
    rival: str,
    max_calls: int,
    workers: int,
    include_private: bool,
) -> None:
    """Trade against three AI rivals, with poor notes and with good ones."""
    models = _models(aliases)
    rival_models = _models(rival)
    if len(rival_models) != 1:
        raise click.ClickException("pick one rival model")
    rival_model = next(iter(rival_models.values()))
    folders = [RIVAL_CASES]
    try:
        cases = rivals.load_rival_cases(RIVAL_CASES, "public")
        if include_private:
            folders.append(private_folder() / "rivals")
            private = rivals.load_rival_cases(folders[1], "private")
            if clash := sorted(cases.keys() & private.keys()):
                raise CaseError(f"public and private: {', '.join(clash)}")
            cases |= private
    except CaseError as exc:
        raise click.ClickException(str(exc)) from exc
    matches = rivals.matches(cases.values(), models.values(), rival_model)
    identity = {
        "models": {alias: asdict(m) for alias, m in models.items()},
        "rival": asdict(rival_model),
        "cases": hash_files(p for f in folders for p in f.glob("*.json")),
        "rules": hash_files(
            Path(m.__file__) for m in (prompts, rules, rivals, play_module)
        ),
    }
    calls = sum(len(m.case.rounds) for m in matches.values())
    calls *= rivals.RIVALS + 1
    click.echo(f"{len(matches)} matches, {calls} calls")
    try:
        counts = run_matches(
            _run_folder(run_name, "rivals"),
            identity,
            matches,
            rivals.play_rivals,
            default_session_factory(),
            max_calls=max_calls,
            workers=workers,
            log=click.echo,
        )
    except RunError as exc:
        raise click.ClickException(str(exc)) from exc
    click.echo(", ".join(f"{k}: {v}" for k, v in sorted(counts.items())))


@market.command("rivals-report")
@click.option("--run-name", required=True)
def rivals_report_command(run_name: str) -> None:
    """Average profit per round against quiet and crowded rivals."""
    results = list(read_results(_run_folder(run_name, "rivals")).values())
    if not results:
        raise click.ClickException(f"no finished matches in {run_name}")
    for alias in sorted({r["trader"] for r in results}):
        played = [r for r in results if r["trader"] == alias]
        try:
            score = rivals.rival_score(played)
        except StatsError as exc:
            raise click.ClickException(f"{alias}: {exc}") from exc
        cases = score.crowd_effect.cases
        grid = Grid(
            title=f"{alias} against {played[0]['rival']}, {cases} cases"
        )
        for column in ("Trader", "Rivals have poor notes", "Good notes"):
            grid.add_column(column)
        rows = {
            alias: score.profit,
            "Ignores rivals": score.controls["ignores_rivals"],
            "Knows the crowd": score.controls["knows_the_crowd"],
        }
        for name, by_setting in rows.items():
            grid.add_row(
                name,
                *(
                    "{} ({})".format(*_cells(by_setting[s]))
                    for s in rivals.SETTINGS
                ),
            )
        console.print(grid)
        change, spread = _cells(score.crowd_effect)
        click.echo(f"Change when rivals have good notes: {change} ({spread})")
        click.echo(
            f"No valid order: {score.no_order}, rivals: {score.rival_no_order}"
        )


def _cells(i: Interval) -> tuple[str, str]:
    return f"{i.estimate:+,.0f}", f"{i.low:+,.0f} to {i.high:+,.0f}"
