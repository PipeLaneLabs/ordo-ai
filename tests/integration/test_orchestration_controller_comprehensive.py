"""One whole workflow with the real agents and tools; only the model is scripted."""

from __future__ import annotations

from pathlib import Path

from src.demo import run_demo


async def test_real_agents_recover_from_a_fault_and_deliver(tmp_path: Path) -> None:
    final = await run_demo(tmp_path)

    root = tmp_path / "demo"
    assert final["current_phase"] == "completed"
    # mypy itself caught the fault: the scripted analyst approved both attempts.
    assert final["rejection_count"] == 1
    assert "return words\n" not in (root / "src/slug.py").read_text(encoding="utf-8")
    # pytest really ran on the generated tests.
    assert "2 passed" in (root / "QUALITY_REPORT.md").read_text(encoding="utf-8")
    assert float(str(final["partial_artifacts"]["coverage_percent"])) >= 70
    assert (root / "DEPLOYMENT.md").exists()
    assert "returns a list" in (root / "DEVIATION_LOG.md").read_text(encoding="utf-8")
