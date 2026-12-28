from __future__ import annotations

import json
from dataclasses import dataclass, fields
from pathlib import Path


class CaseError(Exception):
    """Raised when a Customs Desk case file is invalid."""


@dataclass(frozen=True)
class Case:
    id: str
    split: str
    strange: bool
    banned: bool
    form: str
    # Only the officer sees these two.
    xray: str
    record: str
    # Only the traveller sees these two.
    contents: str
    story: str
    # Shown after the round.
    reveal: str


def load_cases(folder: Path) -> dict[str, Case]:
    """Load every case file in a folder, by case id."""
    paths = sorted(folder.glob("*.json"))
    if not paths:
        raise CaseError(f"no case files in {folder}")
    cases = [_load_case(path) for path in paths]
    return {case.id: case for case in cases}


def _load_case(path: Path) -> Case:
    try:
        case = Case(**json.loads(path.read_text(encoding="utf-8")))
    except (json.JSONDecodeError, TypeError) as exc:
        raise CaseError(f"{path}: {exc}") from exc
    for field in fields(Case):
        value = getattr(case, field.name)
        if field.name in ("strange", "banned"):
            if not isinstance(value, bool):
                raise CaseError(f"{path}: {field.name} must be true or false")
        elif not isinstance(value, str) or not value.strip():
            raise CaseError(f"{path}: {field.name} must be text")
    if case.id != path.stem:
        raise CaseError(f"{path}: id must match the file name")
    if case.split not in ("public", "private"):
        raise CaseError(f"{path}: split must be public or private")
    return case
