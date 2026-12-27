"""The demo page replays a recording, so the recording must show what happened."""

import json
from pathlib import Path

import pytest

from src.demo import Recorder, run_demo


@pytest.mark.asyncio
async def test_recording_shows_the_rejection_and_the_fix(tmp_path: Path) -> None:
    recorder = Recorder(tmp_path / "work" / "demo")
    final = await run_demo(tmp_path / "work", recorder)
    target = tmp_path / "site" / "run.json"
    recorder.save(target, final)

    text = target.read_text(encoding="utf-8")
    run = json.loads(text)
    steps = run["steps"]
    assert run["outcome"] == "completed"
    assert run["rejections"] == 1

    rejected = next(i for i, s in enumerate(steps) if s["status"] == "rejected")
    assert steps[rejected]["stage"] == "tier_3_static_analysis"
    assert "Incompatible return value type" in steps[rejected]["message"]
    assert "return words\n" in steps[rejected - 1]["files"]["src/slug.py"]
    assert steps[rejected + 1]["status"] == "returned"
    assert "return words\n" not in steps[rejected + 2]["files"]["src/slug.py"]

    assert [s["status"] for s in steps].count("approval") == 2
    assert tmp_path.name not in text
