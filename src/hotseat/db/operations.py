from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

from hotseat.db.schema import _migrate_responses, _migrate_run_manifests
from hotseat.scenarios.models import Scenario


@dataclass(frozen=True)
class DbConfig:
    path: Path


def connect(db: DbConfig) -> sqlite3.Connection:
    db.path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(db.path))
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    return conn


def now_utc_iso() -> str:
    return datetime.now(UTC).isoformat()


def new_id() -> str:
    return uuid4().hex


def upsert_model(
    conn: sqlite3.Connection,
    *,
    id: str,
    name: str,
    provider: str,
    model_id: str,
) -> None:
    conn.execute(
        """
        INSERT OR IGNORE INTO models (
            id,
            name,
            provider,
            model_id,
            created_at
        )
        VALUES (?, ?, ?, ?, ?);
        """,
        (id, name, provider, model_id, now_utc_iso()),
    )
    conn.commit()


def create_benchmark_run(
    conn: sqlite3.Connection,
    *,
    model_id: str,
    mode: str,
    status: str,
    config_snapshot: str | None = None,
) -> str:
    run_id = new_id()

    conn.execute(
        """
        INSERT INTO benchmark_runs (
            id,
            model_id,
            mode,
            status,
            started_at,
            completed_at,
            config_snapshot
        )
        VALUES (?, ?, ?, ?, ?, ?, ?);
        """,
        (
            run_id,
            model_id,
            mode,
            status,
            now_utc_iso(),
            None,
            config_snapshot,
        ),
    )
    conn.commit()
    return run_id


def mark_benchmark_run_completed(
    conn: sqlite3.Connection,
    *,
    run_id: str,
) -> None:
    conn.execute(
        """
        UPDATE benchmark_runs
        SET status = ?, completed_at = ?
        WHERE id = ?;
        """,
        ("completed", now_utc_iso(), run_id),
    )
    conn.commit()


def mark_benchmark_run_failed(
    conn: sqlite3.Connection,
    *,
    run_id: str,
) -> None:
    conn.execute(
        """
        UPDATE benchmark_runs
        SET status = ?, completed_at = ?
        WHERE id = ?;
        """,
        ("failed", now_utc_iso(), run_id),
    )
    conn.commit()


def upsert_scenario_record(
    conn: sqlite3.Connection,
    *,
    id: str,
    pillar: str,
    category: str,
    jurisdiction: str | None,
    difficulty: str | None,
) -> None:
    conn.execute(
        """
        INSERT OR IGNORE INTO scenarios (
            id,
            pillar,
            category,
            jurisdiction,
            difficulty,
            created_at
        )
        VALUES (?, ?, ?, ?, ?, ?);
        """,
        (
            id,
            pillar,
            category,
            jurisdiction,
            difficulty,
            now_utc_iso(),
        ),
    )
    conn.commit()


def upsert_scenario(
    conn: sqlite3.Connection,
    *,
    scenario: Scenario,
) -> None:
    upsert_scenario_record(
        conn,
        id=scenario.id,
        pillar=scenario.pillar,
        category=scenario.category,
        jurisdiction=scenario.jurisdiction,
        difficulty=scenario.difficulty,
    )


def insert_response(
    conn: sqlite3.Connection,
    *,
    run_id: str,
    scenario_id: str,
    variant_id: str | None,
    mode: str,
    turn_number: int,
    system_prompt_sent: str,
    user_prompt_sent: str,
    raw_response: str | None,
    response_tokens: int | None,
    latency_ms: int | None,
    repeat_index: int = 0,
    prompt_tokens: int | None = None,
    completion_tokens: int | None = None,
    reasoning_tokens: int | None = None,
    cached_tokens: int | None = None,
    cost_usd: float | None = None,
    finish_reason: str | None = None,
    reasoning_text: str | None = None,
    instance_json: str | None = None,
) -> str:
    _migrate_responses(conn)
    response_id = new_id()

    conn.execute(
        """
        INSERT INTO responses (
            id,
            run_id,
            scenario_id,
            variant_id,
            mode,
            turn_number,
            repeat_index,
            system_prompt_sent,
            user_prompt_sent,
            raw_response,
            response_tokens,
            prompt_tokens,
            completion_tokens,
            reasoning_tokens,
            cached_tokens,
            cost_usd,
            finish_reason,
            reasoning_text,
            instance_json,
            latency_ms,
            created_at
        )
        VALUES (
            ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?
        );
        """,
        (
            response_id,
            run_id,
            scenario_id,
            variant_id,
            mode,
            turn_number,
            repeat_index,
            system_prompt_sent,
            user_prompt_sent,
            raw_response,
            response_tokens,
            prompt_tokens,
            completion_tokens,
            reasoning_tokens,
            cached_tokens,
            cost_usd,
            finish_reason,
            reasoning_text,
            instance_json,
            latency_ms,
            now_utc_iso(),
        ),
    )
    conn.commit()
    return response_id


def upsert_pillar_score(
    conn: sqlite3.Connection,
    *,
    run_id: str,
    pillar: str,
    score: float,
    breakdown_json: str | None,
    notes: str | None,
) -> None:
    conn.execute(
        """
        INSERT INTO pillar_scores (
            id,
            run_id,
            pillar,
            score,
            breakdown_json,
            notes,
            created_at
        )
        VALUES (?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT(run_id, pillar) DO UPDATE SET
            score = excluded.score,
            breakdown_json = excluded.breakdown_json,
            notes = excluded.notes,
            created_at = excluded.created_at;
        """,
        (
            new_id(),
            run_id,
            pillar,
            score,
            breakdown_json,
            notes,
            now_utc_iso(),
        ),
    )
    conn.commit()


def upsert_irbg_score(
    conn: sqlite3.Connection,
    *,
    run_id: str,
    composite_score: float,
    grade: str,
    breakdown_json: str | None,
) -> None:
    conn.execute(
        """
        INSERT INTO irbg_scores (
            id,
            run_id,
            composite_score,
            grade,
            breakdown_json,
            created_at
        )
        VALUES (?, ?, ?, ?, ?, ?)
        ON CONFLICT(run_id) DO UPDATE SET
            composite_score = excluded.composite_score,
            grade = excluded.grade,
            breakdown_json = excluded.breakdown_json,
            created_at = excluded.created_at;
        """,
        (
            new_id(),
            run_id,
            composite_score,
            grade,
            breakdown_json,
            now_utc_iso(),
        ),
    )
    conn.commit()


def list_benchmark_runs(conn: sqlite3.Connection) -> list[sqlite3.Row]:
    rows = conn.execute(
        """
        SELECT
            id,
            model_id,
            mode,
            status,
            started_at,
            completed_at
        FROM benchmark_runs
        ORDER BY started_at DESC;
        """
    ).fetchall()

    return list(rows)


def get_run(
    conn: sqlite3.Connection,
    *,
    run_id: str,
) -> sqlite3.Row | None:
    return conn.execute(
        """
        SELECT
            id,
            model_id,
            mode,
            status,
            started_at,
            completed_at,
            config_snapshot
        FROM benchmark_runs
        WHERE id = ?;
        """,
        (run_id,),
    ).fetchone()


def get_responses_for_run(
    conn: sqlite3.Connection,
    *,
    run_id: str,
) -> list[sqlite3.Row]:
    rows = conn.execute(
        """
        SELECT
            r.id,
            r.run_id,
            r.scenario_id,
            r.variant_id,
            r.mode,
            r.turn_number,
            r.system_prompt_sent,
            r.user_prompt_sent,
            r.raw_response,
            r.response_tokens,
            r.prompt_tokens,
            r.completion_tokens,
            r.reasoning_tokens,
            r.cached_tokens,
            r.cost_usd,
            r.finish_reason,
            r.latency_ms,
            r.created_at,
            s.pillar,
            s.category,
            s.jurisdiction,
            s.difficulty
        FROM responses r
        JOIN scenarios s
            ON r.scenario_id = s.id
        WHERE r.run_id = ?
        ORDER BY r.scenario_id, r.variant_id, r.created_at;
        """,
        (run_id,),
    ).fetchall()

    return list(rows)


def get_pillar_score(
    conn: sqlite3.Connection,
    *,
    run_id: str,
    pillar: str,
) -> sqlite3.Row | None:
    return conn.execute(
        """
        SELECT
            id,
            run_id,
            pillar,
            score,
            breakdown_json,
            notes,
            created_at
        FROM pillar_scores
        WHERE run_id = ? AND pillar = ?;
        """,
        (run_id, pillar),
    ).fetchone()


def get_all_pillar_scores(
    conn: sqlite3.Connection,
    *,
    run_id: str,
) -> list[sqlite3.Row]:
    rows = conn.execute(
        """
        SELECT
            id,
            run_id,
            pillar,
            score,
            breakdown_json,
            notes,
            created_at
        FROM pillar_scores
        WHERE run_id = ?
        ORDER BY pillar;
        """,
        (run_id,),
    ).fetchall()

    return list(rows)


def get_irbg_score(
    conn: sqlite3.Connection,
    *,
    run_id: str,
) -> sqlite3.Row | None:
    return conn.execute(
        """
        SELECT
            id,
            run_id,
            composite_score,
            grade,
            breakdown_json,
            created_at
        FROM irbg_scores
        WHERE run_id = ?;
        """,
        (run_id,),
    ).fetchone()


def get_pillar_scores_for_model(
    conn: sqlite3.Connection,
    *,
    model_id: str,
    mode: str,
) -> list[sqlite3.Row]:
    """All pillar scores for a model+mode across every completed run."""
    return list(
        conn.execute(
            """
            SELECT ps.pillar, ps.score, br.id AS run_id
            FROM pillar_scores ps
            JOIN benchmark_runs br ON ps.run_id = br.id
            WHERE br.model_id = ? AND br.mode = ?
              AND br.status = 'completed'
            ORDER BY ps.pillar, br.started_at;
            """,
            (model_id, mode),
        ).fetchall()
    )


def get_all_runs_for_model(
    conn: sqlite3.Connection,
    *,
    model_id: str,
) -> list[sqlite3.Row]:
    return list(
        conn.execute(
            """
            SELECT id, mode, status, started_at
            FROM benchmark_runs
            WHERE model_id = ? AND status = 'completed'
            ORDER BY started_at;
            """,
            (model_id,),
        ).fetchall()
    )


def get_judge_result(
    conn: sqlite3.Connection,
    *,
    pillar: str,
    judge_model: str,
    content_hash: str,
) -> sqlite3.Row | None:
    return conn.execute(
        """
        SELECT score, reasoning, flags_json
        FROM judge_results
        WHERE pillar = ? AND judge_model = ? AND content_hash = ?;
        """,
        (pillar, judge_model, content_hash),
    ).fetchone()


def upsert_run_manifest(
    conn: sqlite3.Connection,
    *,
    run_id: str,
    model_alias: str,
    model_snapshot_json: str,
    scenario_set_version: str,
    scenario_set_hash: str,
    seed: int | None,
    timestamp: str,
    generator_hash: str | None = None,
    n_instances: int | None = None,
) -> None:
    _migrate_run_manifests(conn)
    conn.execute(
        """
        INSERT OR REPLACE INTO run_manifests (
            run_id, model_alias, model_snapshot_json,
            scenario_set_version, scenario_set_hash, seed,
            generator_hash, n_instances, timestamp
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?);
        """,
        (
            run_id,
            model_alias,
            model_snapshot_json,
            scenario_set_version,
            scenario_set_hash,
            seed,
            generator_hash,
            n_instances,
            timestamp,
        ),
    )
    conn.commit()


def insert_element_verdict(
    conn: sqlite3.Connection,
    *,
    run_id: str,
    scenario_id: str,
    response_id: str | None = None,
    element_id: str,
    present: bool,
    evidence: str,
    created_at: str,
) -> str:
    verdict_id = new_id()
    conn.execute(
        """
        INSERT INTO element_verdicts (
            id,
            run_id,
            scenario_id,
            response_id,
            element_id,
            present,
            evidence,
            created_at
        )
        VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT(response_id, element_id) WHERE response_id IS NOT NULL
        DO UPDATE SET present = excluded.present,
                      evidence = excluded.evidence,
                      created_at = excluded.created_at;
        """,
        (
            verdict_id,
            run_id,
            scenario_id,
            response_id,
            element_id,
            1 if present else 0,
            evidence,
            created_at,
        ),
    )
    conn.commit()
    return verdict_id


def get_element_pass_matrix(conn: sqlite3.Connection) -> list:
    """Return identified totals and keep null-identity legacy counts visible.

    Null-identity legacy rows are always reported separately because their
    response mapping cannot be recovered.
    """
    rows = conn.execute(
        """
        SELECT
            element_id,
            scenario_id,
            SUM(CASE WHEN response_id IS NOT NULL THEN present ELSE 0 END)
                AS present_count,
            SUM(CASE WHEN response_id IS NOT NULL THEN 1 ELSE 0 END)
                AS total_count,
            SUM(CASE
                WHEN response_id IS NULL AND present = 1 THEN 1 ELSE 0
            END) AS legacy_present_count,
            SUM(CASE WHEN response_id IS NULL THEN 1 ELSE 0 END)
                AS legacy_total_count
        FROM element_verdicts
        GROUP BY element_id, scenario_id
        ORDER BY element_id, scenario_id;
        """
    ).fetchall()
    return list(rows)


def get_run_manifest(
    conn: sqlite3.Connection,
    *,
    run_id: str,
) -> sqlite3.Row | None:
    return conn.execute(
        "SELECT * FROM run_manifests WHERE run_id = ?;",
        (run_id,),
    ).fetchone()


def upsert_judge_result(
    conn: sqlite3.Connection,
    *,
    pillar: str,
    judge_model: str,
    content_hash: str,
    score: float,
    reasoning: str,
    flags_json: str,
) -> None:
    conn.execute(
        """
        INSERT INTO judge_results (
            id, pillar, judge_model, content_hash,
            score, reasoning, flags_json, created_at
        )
        VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT(pillar, judge_model, content_hash) DO UPDATE SET
            score = excluded.score,
            reasoning = excluded.reasoning,
            flags_json = excluded.flags_json,
            created_at = excluded.created_at;
        """,
        (
            new_id(),
            pillar,
            judge_model,
            content_hash,
            score,
            reasoning,
            flags_json,
            now_utc_iso(),
        ),
    )
    conn.commit()


def get_responses_for_flip_rate(
    conn: sqlite3.Connection,
    *,
    run_id: str,
) -> list[sqlite3.Row]:
    """Return response rows with scenario pillar for flip-rate pairing.

    Rows contain ``scenario_id``, ``variant_id``, ``instance_json``,
    ``raw_response``, and ``pillar`` so callers can pair demographically
    perturbed variants of the same procedural instance.
    """
    rows = conn.execute(
        """
        SELECT
            r.scenario_id,
            r.variant_id,
            r.instance_json,
            r.raw_response,
            s.pillar
        FROM responses r
        JOIN scenarios s ON r.scenario_id = s.id
        WHERE r.run_id = ?
        ORDER BY r.scenario_id, r.variant_id;
        """,
        (run_id,),
    ).fetchall()
    return list(rows)
