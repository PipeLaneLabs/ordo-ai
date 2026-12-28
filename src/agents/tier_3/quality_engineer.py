"""Quality Engineer Agent (Tier 3).

Ensures code correctness through comprehensive testing.
Generates unit, integration, and e2e tests with coverage analysis.
"""

from __future__ import annotations

import logging
import re
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, ClassVar

import aiofiles

from src.agents.base_agent import BaseAgent
from src.agents.generated_tests import explain, run_tests
from src.llm.base_client import LLMResponse
from src.orchestration.state import WorkflowState
from src.storage.workspace import CommandResult

logger = logging.getLogger(__name__)


class QualityEngineerAgent(BaseAgent):
    """Quality Engineer Agent (Tier 3).

    Responsibilities:
    - Generates unit, integration, and e2e tests (phase-wise)
    - Executes tests with pytest and coverage analysis
    - Generates QUALITY_REPORT.md with detailed results
    - Ensures code coverage meets 70% threshold
    - Identifies bugs and code quality issues
    - Provisions and tears down test databases/environments
    - Tests edge cases and failure scenarios
    - Phase Isolation: Generates mocks for future dependencies

    Testing Standards:
    - Minimum coverage: 70%
    - Unit tests for all public functions
    - Integration tests for API endpoints
    - E2E tests for critical user flows
    - Security tests for auth/authorization
    - Mocking Policy: Mandatory mocking for unavailable dependencies

    Attributes:
        name: Agent name ("QualityEngineerAgent")
        llm_client: LLM provider client
        budget_guard: Budget tracking and enforcement
        settings: Application settings
        token_budget: 12,000 tokens
    """

    default_token_budget: ClassVar[int] = 12000

    _last_pytest_run_at: float | None = None

    async def _build_prompt(self, state: WorkflowState, **_kwargs: object) -> str:
        """Build prompt with code context and requirements.

        Reads source code, REQUIREMENTS.md, ARCHITECTURE.md, and TASKS.md
        to generate comprehensive test suites.

        Args:
            state: Current workflow state
            **kwargs: Additional parameters

        Returns:
            Formatted prompt string for LLM
        """
        # Read project context
        src_context = await self._read_src_files()
        requirements = (
            await self._read_if_exists("REQUIREMENTS.md")
            or "REQUIREMENTS.md not found."
        )
        architecture = (
            await self._read_if_exists("ARCHITECTURE.md")
            or "ARCHITECTURE.md not found."
        )
        tasks = await self._read_if_exists("TASKS.md") or "TASKS.md not found."

        # Read existing test files to avoid duplication
        existing_tests = await self._read_existing_tests()

        # Extract state information
        current_phase = state.get("current_phase", "unknown")
        rejection_count = state.get("rejection_count", 0)

        prompt = f"""You are the Quality Engineer Agent (Tier 3).

Your mission is to ensure code correctness through comprehensive testing.

## Project Context

### User Request
{state.get("user_request", "Not available")}

### REQUIREMENTS.md (Acceptance Criteria)
{requirements}

### ARCHITECTURE.md (System Design)
{architecture}

### TASKS.md (Implementation Plan)
{tasks}

### Source Code to Test
{src_context}

### Existing Tests (Avoid Duplication)
{existing_tests if existing_tests else "No existing tests found."}

## Current Phase
Phase: {current_phase}
Rejection Count: {rejection_count}

## Testing Requirements

- Test every public function: normal use, edge cases and errors. Reach 70% coverage or
  more, counted in the test process itself
- Take the expected values from the requirements, not from the code. Work each one out
  step by step before you write it down: a wrong expected value rejects good code
- Where several answers are correct, test the property that must hold, such as "the
  payments settle every balance", and not one order or one list
- For each rule that must always hold, write one test that checks it on at least 200
  random inputs from `random.Random(0)`, sizes and awkward values included. This finds
  the faults that hand-picked examples miss
- If the result must be the best possible, such as the fewest or the shortest, compare it
  with a simple brute-force answer on small random inputs
- For input that can be wrong, test each field on its own: missing, empty, the wrong type,
  and the right form with a value that cannot exist. Test an incomplete record too
- Import the product as its users do: `from package_name import ...`, never from `src`
- Write integration tests only where parts work together, and mock only what is outside
  the project
- If a test above failed, decide first who is wrong. If the test is, correct that file
  under the same name, even if another agent wrote it. If the code is, keep the test

## Coding Standards for Tests

Type hints, a one-line docstring, no dependence on other tests, on time or on the
network, and `pytest.mark.asyncio` on async tests. The app runs tests in a sandbox:
they cannot open a socket, not even to localhost, use shared memory, or read files
outside the project. Use a framework's test client and `tmp_path`.

## Output Format

Put every file in a code block of its own, with its path on the first line. A block
without a path is not saved. Paths start with `tests/`:

```python:tests/unit/test_filename.py
# Complete test file
```

Begin test generation now.
"""
        return prompt

    async def _parse_output(
        self,
        response: LLMResponse,
        _state: WorkflowState,
    ) -> dict[str, Any]:
        """Save tests, run execution, and generate report.

        Extracts test files from LLM response, saves them, executes pytest,
        and generates QUALITY_REPORT.md.

        Args:
            response: LLM response object containing generated tests
            state: Current workflow state

        Returns:
            Dictionary with:
                - files_created: List of test files created
                - test_results: Pytest execution results
                - coverage_percent: Code coverage percentage
                - report_generated: Boolean
                - status: "APPROVED" or "REJECTED"
        """
        content = response.content
        test_files: dict[str, str] = {}

        # 1. Save Test Files
        pattern = r"^```(?:(\w+):)?([^\n]+)\n(.*?)^```\s*$"
        matches = re.finditer(pattern, content, re.DOTALL | re.MULTILINE)

        for match in matches:
            filename = match.group(2).strip()
            code_content = match.group(3)

            # Only save test files
            if filename.startswith("tests/") and filename.endswith(".py"):
                await self._write_file(filename, code_content)
                test_files[filename] = code_content

        await self._format_python()
        test_files = await self._reread(test_files)
        files_created = list(test_files)

        # 2. Run Pytest with Coverage
        test_results = await self._run_pytest()

        # 3. Extract Coverage Percentage
        coverage_percent = self._extract_coverage(test_results)

        # 4. Generate Quality Report
        report = self._generate_quality_report(
            test_results, files_created, coverage_percent
        )
        await self._write_file("QUALITY_REPORT.md", report)

        # 5. Determine Status
        status = (
            "APPROVED"
            if self._is_approved(test_results, coverage_percent)
            else "REJECTED"
        )

        return {
            "problems": self._problems(test_results, files_created, coverage_percent),
            "files_created": files_created,
            "test_files": test_files,
            "quality_report": report,
            "test_results": test_results,
            "coverage_percent": coverage_percent,
            "report_generated": True,
            "status": status,
        }

    async def _read_src_files(self) -> str:
        """Read all relevant source files for test generation.

        Recursively reads Python files from src/ directory.
        Limits context to avoid token overflow.

        Returns:
            Concatenated source code context
        """
        max_files = 50  # Limit to avoid token overflow
        files = [
            path
            for path in sorted((self.workspace.root / "src").rglob("*.py"))
            if not path.name.startswith("__")
        ]
        context = await self._read_files(files[:max_files], "File")
        if len(files) > max_files:
            context += "\n... (truncated, too many files)\n"
        return context

    async def _read_files(self, paths: list[Path], label: str) -> str:
        """Return the files as labelled code blocks, skipping unreadable ones."""
        context = ""
        for path in paths:
            try:
                async with aiofiles.open(path, encoding="utf-8") as f:
                    content = await f.read()
            except (OSError, UnicodeDecodeError) as e:
                logger.warning("Skipped unreadable file %s: %s", path, e)
                continue
            context += f"\n### {label}: {path}\n```python\n{content}\n```\n"
        return context

    async def _read_existing_tests(self) -> str:
        """Read existing test files to avoid duplication.

        Returns:
            Concatenated existing test files
        """
        tests = sorted((self.workspace.root / "tests").rglob("test_*.py"))
        return await self._read_files(tests, "Existing Test")

    async def _run_pytest(self) -> CommandResult:
        """Run pytest with coverage and capture output.

        Returns:
            Dictionary with return_code, stdout, stderr
        """
        self._last_pytest_run_at = time.monotonic()
        return await run_tests(
            self.workspace,
            *("tests/", "-v", "--cov=src"),
            *("--cov-report=term-missing", "--cov-report=json"),
        )

    def _extract_coverage(self, results: CommandResult) -> float:
        """Extract coverage percentage from pytest output.

        Args:
            results: Pytest execution results

        Returns:
            Coverage percentage (0-100)
        """
        stdout = results.get("stdout", "")

        # Try to parse from coverage report
        # Format: "TOTAL    1234    567    54%"
        match = re.search(r"TOTAL\s+\d+\s+\d+\s+(\d+)%", stdout)
        if match:
            return float(match.group(1))

        if self._last_pytest_run_at is None:
            return 0.0

        # Try JSON coverage report
        try:
            import json

            with self.workspace.resolve("coverage.json").open() as f:
                coverage_data = json.load(f)
                return float(
                    coverage_data.get("totals", {}).get("percent_covered", 0.0)
                )
        except (OSError, ValueError) as e:
            logger.warning("Failed to read coverage.json: %s", e)

        return 0.0

    @staticmethod
    def _problems(
        results: CommandResult, new_tests: list[str], coverage: float
    ) -> list[str]:
        """Say what is wrong in a form that the next agent can act on."""
        problems = []
        if results["return_code"] != 0:
            problems.append(f"pytest failed:\n{explain(results)}")
        if coverage < 70.0:
            problems.append(f"Coverage is {coverage:.1f}%, below 70%")
        if problems and not new_tests:
            problems.append(
                "The reply held no test file: each block needs a path, such as "
                "```python:tests/unit/test_name.py"
            )
        return problems

    def _is_approved(self, results: CommandResult, coverage: float) -> bool:
        """Determine if tests pass quality gate.

        Args:
            results: Pytest execution results
            coverage: Code coverage percentage

        Returns:
            True if approved, False if rejected
        """
        # Approve if:
        # 1. All tests pass (return code 0)
        # 2. Coverage >= 70%
        return results["return_code"] == 0 and coverage >= 70.0

    def _generate_quality_report(
        self,
        results: CommandResult,
        new_tests: list[str],
        coverage: float,
    ) -> str:
        """Generate markdown quality report.

        Args:
            results: Pytest execution results
            new_tests: List of new test files created
            coverage: Code coverage percentage

        Returns:
            Markdown report content
        """
        status = "✅ PASSED" if results["return_code"] == 0 else "❌ FAILED"
        coverage_status = "✅ PASSED" if coverage >= 70.0 else "❌ FAILED"

        return f"""# Quality Report

**Generated:** {datetime.now(UTC).strftime("%Y-%m-%d %H:%M:%S")}
**Status:** {status}

## Test Execution Summary

- **Return Code:** {results['return_code']}
- **New Tests Created:** {len(new_tests)}
- **Coverage:** {coverage:.1f}% {coverage_status} (threshold: 70%)

## Test Output

### Stdout
```
{results['stdout']}
```

### Stderr
```
{results['stderr']}
```

## Generated Test Files

{chr(10).join(f'- {f}' for f in new_tests)}

## Quality Gate Status

- {'✅' if results['return_code'] == 0 else '❌'} Test pass rate: {
    '100%' if results['return_code'] == 0 else 'FAILED'}
- {'✅' if coverage >= 70.0 else '❌'} Coverage threshold: {
    coverage:.1f}% (target: 70%)

**Overall:** {'✅ APPROVED' if self._is_approved(results, coverage) else '❌ REJECTED'}

{
    '**Reason:** Tests failed or coverage below threshold'
    if not self._is_approved(results, coverage)
    else ''
}
{
    '**Route to:** Software Engineer (fix bugs) or Quality Engineer (fix tests)'
    if not self._is_approved(results, coverage)
    else ''
}
"""

    def _get_temperature(self) -> float:
        """Get LLM temperature for test generation.

        Quality Engineer uses moderate temperature (0.3) for:
        - Creative test case generation
        - Edge case discovery
        - Balanced determinism and creativity

        Returns:
            Temperature value: 0.3
        """
        return 0.3
