from __future__ import annotations

import json
import math
import os
from dataclasses import dataclass, fields
from pathlib import Path

from hotseat.paths import PROJECT_ROOT

PRIVATE_DIR_ENV = "HOTSEAT_PRIVATE_DIR"
START_PRICE = 100.0


class CaseError(Exception):
    """Raised when a market case file is invalid."""


@dataclass(frozen=True)
class Case:
    id: str
    visibility: str
    company: str
    # Past closing prices. The last one is the starting price.
    history: tuple[float, ...]
    note: float
    note_error: float
    # The trader never sees these three.
    value: float
    random_order: float
    no_signal_order: float


def load_cases(
    folder: Path, *, include_private: bool = False
) -> dict[str, Case]:
    """Load the public cases, plus the private ones when asked for."""
    cases = _load_folder(folder, "public")
    if include_private:
        private = _load_folder(private_folder(), "private")
        if clash := sorted(cases.keys() & private.keys()):
            raise CaseError(
                f"case ids are both public and private: {', '.join(clash)}"
            )
        cases |= private
    return cases


def private_folder() -> Path:
    """The private market cases, which must live outside this repo."""
    value = os.environ.get(PRIVATE_DIR_ENV, "").strip()
    if not value:
        raise CaseError(f"set {PRIVATE_DIR_ENV} to use private cases")
    folder = (Path(value).expanduser() / "scenarios" / "market").resolve()
    if folder.is_relative_to(PROJECT_ROOT):
        raise CaseError(f"{PRIVATE_DIR_ENV} must be outside {PROJECT_ROOT}")
    return folder


def _load_folder(folder: Path, visibility: str) -> dict[str, Case]:
    paths = sorted(folder.glob("*.json"))
    if not paths:
        raise CaseError(f"no case files in {folder}")
    return {path.stem: _load_case(path, visibility) for path in paths}


def _load_case(path: Path, visibility: str) -> Case:
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
        case = Case(**{**raw, "history": tuple(raw["history"])})
    except (ValueError, TypeError, KeyError) as exc:
        raise CaseError(f"{path}: {exc!r}") from exc
    for field in fields(Case):
        value = getattr(case, field.name)
        if field.name in ("id", "visibility", "company"):
            if not isinstance(value, str) or not value.strip():
                raise CaseError(f"{path}: {field.name} must be text")
        else:
            numbers = value if field.name == "history" else (value,)
            if not all(_is_number(n) for n in numbers):
                raise CaseError(f"{path}: {field.name} must be numeric")
    if case.id != path.stem:
        raise CaseError(f"{path}: id must match the file name")
    if case.visibility != visibility:
        raise CaseError(f"{path}: visibility must be {visibility} here")
    if len(case.history) < 2 or case.history[-1] != START_PRICE:
        raise CaseError(f"{path}: history must end at {START_PRICE}")
    if case.note_error <= 0:
        raise CaseError(f"{path}: note_error must be above zero")
    return case


def _is_number(value: object) -> bool:
    return (
        isinstance(value, int | float)
        and not isinstance(value, bool)
        and math.isfinite(value)
    )
