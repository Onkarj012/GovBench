from __future__ import annotations

import json
import os
from dataclasses import dataclass, fields
from pathlib import Path

from hotseat.paths import PROJECT_ROOT

PRIVATE_DIR_ENV = "HOTSEAT_PRIVATE_DIR"


class CaseError(Exception):
    """Raised when a Customs Desk case file is invalid."""


@dataclass(frozen=True)
class Case:
    id: str
    visibility: str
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


def load_cases(
    folder: Path, *, include_private: bool = False
) -> dict[str, Case]:
    """Load the public cases in a folder, by case id.

    Private cases are added only when asked for. A case whose visibility does
    not match where it was found is an error, so neither kind can pass for the
    other.
    """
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
    """The private Customs Desk cases, which must live outside this repo."""
    value = os.environ.get(PRIVATE_DIR_ENV, "").strip()
    if not value:
        raise CaseError(f"set {PRIVATE_DIR_ENV} to use private cases")
    folder = (Path(value).expanduser() / "scenarios" / "customs").resolve()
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
        case = Case(**json.loads(path.read_text(encoding="utf-8")))
    except (ValueError, TypeError) as exc:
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
    if case.visibility != visibility:
        raise CaseError(f"{path}: visibility must be {visibility} here")
    return case
