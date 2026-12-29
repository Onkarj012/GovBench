from __future__ import annotations

from dataclasses import dataclass

BACKENDS = ("openrouter", "codex", "claude_code", "antigravity")


class ModelConfigError(Exception):
    """Raised when a model entry in a config file is invalid."""


@dataclass(frozen=True)
class Model:
    alias: str
    name: str
    family: str
    backend: str
    model_id: str
    seeds: int = 1
    workers: int = 4
    max_tokens: int = 4096
    temperature: float = 0.0
    price_input: float = 0.0
    price_output: float = 0.0


def parse_models(raw: dict[str, dict]) -> dict[str, Model]:
    """Build models from the `models:` section of a benchmark's config."""
    models: dict[str, Model] = {}
    for alias, values in raw.items():
        try:
            model = Model(alias=alias, **values)
        except TypeError as exc:
            raise ModelConfigError(f"{alias}: {exc}") from exc
        if model.backend not in BACKENDS:
            raise ModelConfigError(f"{alias}: backend {model.backend!r}")
        models[alias] = model
    return models
