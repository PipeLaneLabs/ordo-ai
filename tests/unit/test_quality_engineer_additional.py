"""Additional QualityEngineerAgent tests for file reading and coverage JSON."""

from __future__ import annotations

import json
from pathlib import Path
from unittest.mock import MagicMock

import pytest

from src.agents.tier_3.quality_engineer import QualityEngineerAgent
from src.config import Settings


@pytest.fixture
def quality_engineer() -> QualityEngineerAgent:
    return QualityEngineerAgent(
        name="QualityEngineerAgent",
        llm_client=MagicMock(),
        budget_guard=MagicMock(),
        settings=MagicMock(spec=Settings),
        token_budget=12000,
    )


@pytest.mark.asyncio
async def test_read_src_files_collects_content(
    quality_engineer: QualityEngineerAgent,
    tmp_path: Path,
) -> None:
    (tmp_path / "src").mkdir()
    (tmp_path / "src" / "sample.py").write_text("print('hi')", encoding="utf-8")

    content = await quality_engineer._read_src_files()

    assert "sample.py" in content
    assert "print('hi')" in content


@pytest.mark.asyncio
async def test_read_existing_tests_reads_files(
    quality_engineer: QualityEngineerAgent,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    tests_dir = tmp_path / "tests"
    tests_dir.mkdir()
    test_file = tests_dir / "test_sample.py"
    test_file.write_text("def test_ok():\n    assert True\n", encoding="utf-8")

    monkeypatch.chdir(tmp_path)

    content = await quality_engineer._read_existing_tests()

    assert "Existing Test" in content
    assert "test_sample.py" in content


def test_extract_coverage_from_json(
    quality_engineer: QualityEngineerAgent,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    coverage_data = {"totals": {"percent_covered": 88.5}}
    (tmp_path / "coverage.json").write_text(json.dumps(coverage_data), encoding="utf-8")

    monkeypatch.chdir(tmp_path)
    quality_engineer._last_pytest_run_at = 1.0

    coverage = quality_engineer._extract_coverage(
        {"command": "pytest", "return_code": 0, "stdout": "", "stderr": ""}
    )

    assert coverage == 88.5


def test_extract_coverage_json_error_returns_zero(
    quality_engineer: QualityEngineerAgent,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    (tmp_path / "coverage.json").write_text("not-json", encoding="utf-8")

    monkeypatch.chdir(tmp_path)
    quality_engineer._last_pytest_run_at = 1.0

    coverage = quality_engineer._extract_coverage(
        {"command": "pytest", "return_code": 0, "stdout": "", "stderr": ""}
    )

    assert coverage == 0.0
