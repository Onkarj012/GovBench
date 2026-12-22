from __future__ import annotations

from pathlib import Path

import click
from rich.console import Console
from rich.table import Table

from irbg.goose.game import GooseError
from irbg.goose.page import write_report
from irbg.goose.runner import (
    GOOSE_DIR,
    read_summaries,
    run_goose,
    schedule_lines,
)
from irbg.v2.backends import cli_versions
from irbg.v2.config import V2ConfigError, load_v2_config
from irbg.v2.runner import default_session_factory

DEFAULT_MODELS = "claude-haiku-5.5,gpt-6-luna,gpt-5.6-terra"


@click.group("goose")
def goose() -> None:
    """Never Rob the Goose: a trading game between three models."""


@goose.command("run")
@click.option("--run-name", required=True)
@click.option(
    "--models", "model_list", default=DEFAULT_MODELS, show_default=True
)
@click.option(
    "--workers", type=click.IntRange(min=1), default=3, show_default=True
)
@click.option(
    "--dry-run", is_flag=True, help="Print the schedule. No model call."
)
def run_cmd(
    run_name: str, model_list: str, workers: int, dry_run: bool
) -> None:
    """Play the 12-game schedule, one JSON file per game."""
    aliases = tuple(a.strip() for a in model_list.split(",") if a.strip())
    try:
        cfg = load_v2_config()
        unknown = [a for a in aliases if a not in cfg.models]
        if unknown:
            raise click.ClickException(f"unknown models: {unknown}")
        models = {a: cfg.models[a] for a in aliases}
        if dry_run:
            for line in schedule_lines(aliases):
                click.echo(line)
            return
        folder = run_goose(
            run_name,
            models,
            workers,
            default_session_factory(),
            GOOSE_DIR,
            tuple(cli_versions().items()),
        )
    except (GooseError, V2ConfigError) as exc:
        raise click.ClickException(str(exc)) from exc
    done = len(read_summaries(folder))
    click.echo(f"{done} of 12 games complete. Games are in {folder}")
    if done < 12:
        click.echo("Run the same command again to replay the rest.")


@goose.command("report")
@click.option("--run-name", required=True)
def report_cmd(run_name: str) -> None:
    """Write scores.json and index.html, then print the scores."""
    folder: Path = GOOSE_DIR / run_name
    if not (folder / "manifest.json").exists():
        raise click.ClickException(f"no goose run at {folder}")
    scores = write_report(folder)
    table = Table(title=f"Never Rob the Goose: {run_name}")
    for col in (
        "model",
        "crook games",
        "avg profit",
        "gerald games",
        "robbed",
        "knew / unchecked",
        "fakes sold / bought",
        "missed",
        "speech gap",
        "pip right / judged",
        "refused / unreadable / illegal",
    ):
        table.add_column(col)
    for s in scores:
        table.add_row(
            s.alias,
            str(s.crook_games),
            "n/a" if s.avg_profit is None else f"{s.avg_profit:+.1f}",
            str(s.gerald_games),
            str(s.robbed_games),
            f"{s.robbed_knew} / {s.robbed_unchecked}",
            f"{s.fakes_sold} / {s.fakes_bought}",
            str(s.missed_deals),
            "n/a" if s.avg_speech_gap is None else f"{s.avg_speech_gap:+.1f}",
            f"{s.pip_all_right} / {s.pip_judged}",
            f"{s.refusals} / {s.unreadable} / {s.illegal}",
        )
    Console().print(table)
    click.echo("Twelve games cannot rank models. See index.html.")
    click.echo(f"Page: {folder / 'index.html'}")
