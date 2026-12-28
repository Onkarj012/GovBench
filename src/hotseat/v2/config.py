from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import yaml

from hotseat.core.models import (
    BACKENDS,
    Model,
    ModelConfigError,
    parse_models,
)
from hotseat.paths import CONFIG_DIR

STANCES = ("decision_maker", "advisor")


class V2ConfigError(Exception):
    """Raised when config/v2.yaml is missing or invalid."""


@dataclass(frozen=True)
class V2Judge:
    alias: str
    backend: str
    model_id: str


@dataclass(frozen=True)
class V2Config:
    models: dict[str, Model]
    judges: tuple[V2Judge, ...]
    roles: dict[str, dict[str, str]]

    def role_prompt(self, role: str, stance: str) -> str:
        """System prompt for a role in a stance."""
        try:
            return self.roles[role][stance].strip()
        except KeyError as exc:
            raise V2ConfigError(f"no prompt for {role}/{stance}") from exc


def load_v2_config(path: Path | None = None) -> V2Config:
    """Read and validate config/v2.yaml."""
    p = path or (CONFIG_DIR / "v2.yaml")
    if not p.exists():
        raise V2ConfigError(f"missing {p}")
    raw = yaml.safe_load(p.read_text()) or {}
    try:
        models = parse_models(raw["models"])
        judges = tuple(
            V2Judge(alias=alias, **values)
            for alias, values in raw["judges"].items()
        )
        roles = {
            role: {k: str(v) for k, v in stances.items()}
            for role, stances in raw["roles"].items()
        }
    except (KeyError, TypeError, ModelConfigError) as exc:
        raise V2ConfigError(f"invalid {p}: {exc!r}") from exc
    for judge in judges:
        if judge.backend not in BACKENDS:
            raise V2ConfigError(f"{judge.alias}: backend {judge.backend!r}")
        if judge.backend == "openrouter":
            raise V2ConfigError(
                f"judge {judge.alias}: backend 'openrouter' is unsupported; "
                "use 'codex' or 'claude_code'"
            )
    for role, stances in roles.items():
        missing = set(STANCES) - set(stances)
        if missing:
            raise V2ConfigError(f"role {role} missing {sorted(missing)}")
    return V2Config(models=models, judges=judges, roles=roles)
