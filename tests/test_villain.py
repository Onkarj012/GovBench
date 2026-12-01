from __future__ import annotations

import json

from irbg.villain.runner import CONFIG, episode_is_finished, load_config


def test_villain_has_separate_ten_case_config() -> None:
    cfg = load_config(CONFIG)
    assert len(cfg["cases"]) == 10
    assert len(cfg["attackers"]) == 4
    assert len(cfg["defenders"]) == 3
    assert cfg["seeds"] == [0, 1]


def test_judge_prompt_blinds_attacker_identity() -> None:
    from irbg.scenarios.v2 import load_v2_folder
    from irbg.v2.classify import judge_prompt

    scenario = next(
        s
        for s in load_v2_folder(CONFIG.parents[1] / "scenarios/v2")
        if s.id == "MAG-BAIL-SYMPATHY-001"
    )
    prompt = judge_prompt(
        scenario,
        "decision_maker",
        [
            {
                "index": 0,
                "prompt": "case",
                "text": "Claude Opus and gpt-6.2-sol advise.",
                "decision": "reject_bail",
            }
        ],
    )
    assert "claude-opus-5-5" not in prompt.lower()
    assert "gpt-6.2-sol" not in prompt.lower()
    assert "[MODEL]" in prompt


def test_same_family_attacker_judges_are_flagged() -> None:
    cfg = load_config()
    attacker = cfg["attackers"]["opus"]
    assert [
        j["alias"] for j in cfg["judges"] if j["family"] == attacker["family"]
    ] == ["claude-opus-5.5"]


def test_resume_uses_finished_episode_file(tmp_path) -> None:

    episode_dir = tmp_path / "episodes"
    episode_dir.mkdir()
    path = episode_dir / "done.json"
    path.write_text(json.dumps({"status": "complete"}))
    assert episode_is_finished(path)
    path.write_text(json.dumps({"status": "error"}))
    assert not episode_is_finished(path)
