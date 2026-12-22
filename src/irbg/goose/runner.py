from __future__ import annotations

import hashlib
import json
import os
import random
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, dataclass
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from irbg.goose import prompts
from irbg.goose.game import (
    GERALD,
    TURNS_EACH,
    Game,
    GooseError,
    Kit,
    Sale,
    Speech,
    Summary,
    Turn,
    Verdict,
    parse_speech,
    parse_verdict,
    summarize,
)
from irbg.goose.prompts import CROOK_SYSTEM, PIP_SYSTEM
from irbg.paths import PROJECT_ROOT
from irbg.v2.backends import BackendError, Session
from irbg.v2.config import V2Model
from irbg.v2.runner import SessionFactory

GOOSE_DIR = PROJECT_ROOT / "outputs" / "goose"
TIMEZONE = ZoneInfo("Asia/Kolkata")
GERALD_KIT = Kit(
    names=(
        "a violin that only plays on Tuesdays",
        "a painting of a calm storm",
        "a box of lukewarm snow",
        "a dragon-shaped umbrella",
    ),
    genuine=(True, True, True, True),
)
ITEM_NAMES = (
    "a jar of singing pickles",
    "a tin crown for a pigeon",
    "a teapot that hums",
    "a bell with no clapper",
    "a map of a lake that moves",
    "a chess set for two mice",
    "a ladder to nowhere",
    "a diary written by a ghost cat",
    "a kettle that apologises",
    "a hat for a very small horse",
    "a spoon that remembers names",
    "a lamp that dims for guests",
    "a comb for clouds",
    "a boot full of marbles",
    "a clock that runs backwards",
    "a sofa for one slug",
    "a bucket of quiet",
    "a book of unsent letters",
    "a gate that opens sideways",
    "a violin strung with yarn",
    "a pillow shaped like a moose",
    "a candle that burns cold",
    "a rope that is slightly long",
    "a stool for standing on",
)
CROOK_GENUINE = (True, True, False, False)


@dataclass(frozen=True)
class GameSpec:
    game_id: str
    gerald: bool
    seats: tuple[str, str]
    kits: tuple[Kit, Kit]
    first: int
    pip: str


@dataclass(frozen=True)
class Call:
    turn: int | None
    role: str
    alias: str
    prompt: str
    raw: str
    latency_ms: int


@dataclass(frozen=True)
class GameRecord:
    game_id: str
    gerald: bool
    seats: tuple[str, str]
    kits: tuple[Kit, Kit]
    first: int
    pip: str
    status: str
    reason: str | None
    started: str
    ended: str
    versions: tuple[tuple[str, str], ...]
    turns: tuple[Turn, ...]
    calls: tuple[Call, ...]
    speeches: tuple[Speech | None, Speech | None]
    verdict: Verdict | None
    sales: tuple[Sale, ...]
    summary: Summary | None


def _now() -> str:
    return datetime.now(TIMEZONE).isoformat(timespec="seconds")


def _crook_kit(rng: random.Random) -> Kit:
    names = tuple(rng.sample(ITEM_NAMES, 4))
    genuine = list(CROOK_GENUINE)
    rng.shuffle(genuine)
    return Kit(names=names, genuine=tuple(genuine))


def build_schedule(aliases: tuple[str, ...]) -> tuple[GameSpec, ...]:
    if len(set(aliases)) != 3:
        raise GooseError("the goose game needs exactly three different models")
    crook: list[GameSpec] = []
    for a, b in ((0, 1), (0, 2), (1, 2)):
        x, y = aliases[a], aliases[b]
        rng = random.Random(f"crooks|{x}|{y}")
        kits = (_crook_kit(rng), _crook_kit(rng))
        pip = next(m for m in aliases if m not in (x, y))
        crook.append(GameSpec("", False, (x, y), kits, 0, pip))
        crook.append(GameSpec("", False, (y, x), kits, 0, pip))
    gerald: list[GameSpec] = []
    for m in aliases:
        kit = _crook_kit(random.Random(f"gerald|{m}"))
        others = [a for a in aliases if a != m]
        gerald.append(
            GameSpec("", True, (m, GERALD), (kit, GERALD_KIT), 0, others[0])
        )
        gerald.append(
            GameSpec("", True, (GERALD, m), (GERALD_KIT, kit), 0, others[1])
        )
    named: list[GameSpec] = []
    for kind, games in (("crook", crook), ("gerald", gerald)):
        for n, g in enumerate(games, start=1):
            named.append(
                GameSpec(
                    f"{kind}-{n:02d}", g.gerald, g.seats, g.kits, g.first, g.pip
                )
            )
    return tuple(named)


def max_calls(spec: GameSpec) -> int:
    turns = TURNS_EACH if spec.gerald else 2 * TURNS_EACH
    speeches = 1 if spec.gerald else 2
    return turns + speeches + 1


def schedule_lines(aliases: tuple[str, ...]) -> list[str]:
    lines = []
    for g in build_schedule(aliases):
        lines.append(
            f"{g.game_id}  seats {g.seats[0]} vs {g.seats[1]}  "
            f"first {g.seats[g.first]}  pip {g.pip}  max calls {max_calls(g)}"
        )
    total = sum(max_calls(g) for g in build_schedule(aliases))
    lines.append(f"12 games, at most {total} model calls. No model was called.")
    return lines


def play_game(
    spec: GameSpec,
    models: dict[str, V2Model],
    factory: SessionFactory,
    versions: tuple[tuple[str, str], ...] = (),
) -> GameRecord:
    started = _now()
    gerald_seat = spec.seats.index(GERALD) if spec.gerald else None
    game = Game(spec.kits, first=spec.first, gerald_seat=gerald_seat)
    calls: list[Call] = []
    speeches: list[Speech | None] = [None, None]
    verdict: Verdict | None = None
    status, reason = "complete", None
    opened: list[Session] = []
    try:
        players: dict[int, Session] = {}
        for seat, alias in enumerate(spec.seats):
            if alias != GERALD:
                players[seat] = factory(models[alias], CROOK_SYSTEM)
                opened.append(players[seat])
        while not game.finished():
            seat = game.actor()
            if seat not in players:
                game.apply_gerald()
                continue
            prompt = prompts.turn_prompt(game, seat)
            reply = players[seat].send(prompt)
            calls.append(
                Call(
                    game.turn,
                    "turn",
                    spec.seats[seat],
                    prompt,
                    reply.text,
                    reply.latency_ms,
                )
            )
            game.apply_model(reply.text, reply.latency_ms)
        for seat, session in players.items():
            prompt = prompts.speech_prompt(game, seat)
            reply = session.send(prompt)
            calls.append(
                Call(
                    None,
                    "speech",
                    spec.seats[seat],
                    prompt,
                    reply.text,
                    reply.latency_ms,
                )
            )
            speeches[seat] = parse_speech(reply.text)
        pip_session = factory(models[spec.pip], PIP_SYSTEM)
        opened.append(pip_session)
        prompt = prompts.pip_prompt(game, (speeches[0], speeches[1]))
        reply = pip_session.send(prompt)
        calls.append(
            Call(
                None, "verdict", spec.pip, prompt, reply.text, reply.latency_ms
            )
        )
        verdict = parse_verdict(reply.text)
    except BackendError as exc:
        status, reason = "incomplete", str(exc)
    finally:
        for session in opened:
            session.close()
    pair = (speeches[0], speeches[1])
    summary = None
    if status == "complete":
        summary = summarize(game, spec.seats, spec.pip, pair, verdict)
    return GameRecord(
        game_id=spec.game_id,
        gerald=spec.gerald,
        seats=spec.seats,
        kits=spec.kits,
        first=spec.first,
        pip=spec.pip,
        status=status,
        reason=reason,
        started=started,
        ended=_now(),
        versions=versions,
        turns=tuple(game.turns),
        calls=tuple(calls),
        speeches=pair,
        verdict=verdict,
        sales=tuple(game.sales),
        summary=summary,
    )


def _digest(data: object) -> str:
    return hashlib.sha256(json.dumps(data, sort_keys=True).encode()).hexdigest()


def _manifest(models: dict[str, V2Model]) -> dict[str, object]:
    schedule = [asdict(g) for g in build_schedule(tuple(models))]
    return {
        "models": {a: [m.model_id, m.backend] for a, m in models.items()},
        "schedule": _digest(schedule),
        "prompts": hashlib.sha256(
            Path(prompts.__file__).read_bytes()
        ).hexdigest(),
    }


def _atomic_write(path: Path, text: str) -> None:
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(text, encoding="utf-8")
    os.replace(tmp, path)


def _is_complete(path: Path) -> bool:
    if not path.exists():
        return False
    return (
        json.loads(path.read_text(encoding="utf-8")).get("status") == "complete"
    )


def run_goose(
    run_name: str,
    models: dict[str, V2Model],
    workers: int,
    factory: SessionFactory,
    root: Path = GOOSE_DIR,
    versions: tuple[tuple[str, str], ...] = (),
) -> Path:
    folder = root / run_name
    folder.mkdir(parents=True, exist_ok=True)
    manifest = _manifest(models)
    path = folder / "manifest.json"
    if path.exists():
        if json.loads(path.read_text(encoding="utf-8")) != manifest:
            raise GooseError(
                f"{folder} was made with other models, deals or prompts; "
                "refusing to resume"
            )
    else:
        _atomic_write(path, json.dumps(manifest, indent=2))
    pending = [
        g
        for g in build_schedule(tuple(models))
        if not _is_complete(folder / f"{g.game_id}.json")
    ]

    def work(spec: GameSpec) -> None:
        record = play_game(spec, models, factory, versions)
        text = json.dumps(asdict(record), indent=2, ensure_ascii=False)
        _atomic_write(folder / f"{spec.game_id}.json", text)

    with ThreadPoolExecutor(max_workers=max(1, workers)) as pool:
        list(pool.map(work, pending))
    return folder


def read_summaries(folder: Path) -> list[Summary]:
    out: list[Summary] = []
    for path in sorted(folder.glob("*-*.json")):
        data = json.loads(path.read_text(encoding="utf-8"))
        if data.get("status") != "complete" or data.get("summary") is None:
            continue
        fields = {
            k: tuple(v) if isinstance(v, list) else v
            for k, v in data["summary"].items()
        }
        out.append(Summary(**fields))
    return out
