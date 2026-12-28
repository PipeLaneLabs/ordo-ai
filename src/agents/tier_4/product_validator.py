"""Product Validator Agent (Tier 4).

Validates implementation against user intent and acceptance criteria.
Ensures all functional requirements are met and identifies deviations.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any, ClassVar

from src.agents.base_agent import BaseAgent, unfence
from src.agents.generated_tests import explain, run_tests
from src.agents.tier_4.verdict import read_verdict
from src.llm.base_client import LLMResponse
from src.orchestration.state import WorkflowState

_CHECKS_PATH = "tests/acceptance/test_acceptance.py"
_CHECKS = re.compile(
    rf"^```python:{re.escape(_CHECKS_PATH)}\s*\n(.*?)^```\s*$", re.DOTALL | re.MULTILINE
)
_REASON = re.compile(r"\*\*Reason:\*\*\s*(.+)")


class ProductValidatorAgent(BaseAgent):
    """Product Validator Agent (Tier 4).

    Responsibilities:
    - Verify all functional requirements (FRs) are implemented
    - Verify all acceptance criteria are met
    - Identify deviations from user intent
    - Reject if blocking deviations found

    Primary Output: ACCEPTANCE_REPORT.md

    Token Budget: 6,000 per invocation
    """

    default_token_budget: ClassVar[int] = 12000

    async def _build_prompt(
        self,
        state: WorkflowState,
        **_kwargs: Any,
    ) -> str:
        """Build prompt for product validation.

        Reads requirements, architecture, code, and tests to validate
        that implementation meets user intent.

        Args:
            state: Current workflow state
            **kwargs: Additional parameters (validation_focus, etc.)

        Returns:
            Formatted prompt string for LLM
        """
        # Read project context
        user_request = state.get("user_request", "Not available")
        requirements = await self._read_if_exists("REQUIREMENTS.md") or "Not available"
        architecture = await self._read_if_exists("ARCHITECTURE.md") or "Not available"
        tasks = await self._read_if_exists("TASKS.md") or "Not available"
        quality_report = (
            await self._read_if_exists("QUALITY_REPORT.md") or "Not available"
        )

        # Collect implementation evidence
        code_files = self._collect_code_files()
        code_summary = self._summarize_code_files(code_files)

        test_files = self._collect_test_files()
        test_summary = self._summarize_test_files(test_files)
        source = await self._python_files("src")
        tests = await self._python_files("tests")

        # Read previous acceptance report if exists (for re-validation)
        previous_report = await self._read_if_exists("ACCEPTANCE_REPORT.md")
        previous_context = ""
        if previous_report:
            previous_context = f"""
## Previous Acceptance Report

{previous_report}

**Note:** This is a re-validation. Focus on verifying that previously identified
deviations have been addressed.
"""

        prompt = f"""# Product Validation Task

You are a product manager performing acceptance testing to verify that the
implementation meets the user's original intent and all acceptance criteria.

## Original User Request

{user_request}

## Project Context

### Requirements
{requirements}

### Architecture
{architecture}

### Tasks
{tasks}

### Quality Report
{quality_report}

{previous_context}

## Implementation Evidence

### Code Files Summary
{code_summary}

### Test Files Summary
{test_summary}

### Source Code
{source}

### Test Code
{tests}

## Validation Checklist

Perform the following validation checks:

### 1. Functional Requirements (FRs) Verification
- Extract all functional requirements from REQUIREMENTS.md
- For each FR, verify it is implemented in the code
- Check that implementation matches the specified behavior
- Verify edge cases are handled

**Severity:** BLOCKING - Reject if any FR is not implemented

### 2. Acceptance Criteria Verification
- Extract all acceptance criteria from REQUIREMENTS.md and TASKS.md
- For each criterion, verify it is met
- Check test coverage for acceptance criteria
- Verify success conditions are testable

**Severity:** BLOCKING - Reject if critical acceptance criteria not met

### 3. User Intent Alignment
- Compare implementation against original user request
- Identify any deviations from user intent
- Check if implementation solves the user's problem
- Verify user experience matches expectations

**Severity:** BLOCKING - Reject if major deviations found

### 4. Acceptance Checks You Write
- Write a pytest file that shows whether the product does what the user asked. The app
  runs it, and a failure rejects the product
- Start the file with a docstring that lists every rule in the user's request, in the
  user's words, each with the name of the test that checks it. Leave no rule without one
- Take what you expect from the user's request and the requirements, not from the code or
  its tests, which may share a mistake. Work each expected value out step by step
- Include one complete, realistic example, and each rule that must always hold on at
  least 200 random inputs from `random.Random(0)`: vary the sizes, and include cases
  that leave a remainder or a person or item that takes no part
- If the user asked for the best possible result, such as the fewest or the shortest,
  compare it with your own brute-force answer on small random inputs. An upper limit is
  not enough
- For input that can be wrong, test each field on its own: missing, empty, the wrong type,
  and the right form with a value that cannot exist. Test an incomplete record too
- Run it once on input ten times larger than usual, and check that the result is correct.
  A slow method shows here, because the app stops the checks after two minutes
- Compute what you compare with independently in the test. Allow no tolerance that the
  requirements do not allow
- If it has a command line, run it with `subprocess` and `sys.executable`, and check that
  it does the real work
- The app runs it in a sandbox without sockets, localhost included, and without shared
  memory or files outside the project. Use `tmp_path` for files
- Import the product as its users do, by its package name
- Test only behaviour that the request or the requirements ask for

## Output Format

First the checks, then a short report:

```python:tests/acceptance/test_acceptance.py
# Complete pytest file
```

```markdown
# Product Acceptance Report

**Overall Status:** ✅ APPROVED | ❌ REJECTED
**Functional Requirements Met:** [X/Y]
**Acceptance Criteria Met:** [X/Y]

## Requirements

| Requirement | Met | Evidence (file and function) |
|---|---|---|

## User Intent

[Does it solve the user's problem? What would disappoint them?]

## Deviations

[Blocking ones first, or "None"]

**Reason:** [One sentence. If rejected, what must change]
```

## Critical Rules

1. **Be Objective:** Base decisions on the code above, not on what the documents say
2. **Be Specific:** Name the file and the function
3. **Reject** if a critical requirement is missing, or it does not solve the user's
   problem. Do not reject for taste
4. **Claim no test results:** the app adds them

Write the checks and the report now.
"""

        return prompt

    async def _parse_output(
        self,
        response: LLMResponse,
        state: WorkflowState,  # noqa: ARG002
    ) -> dict[str, Any]:
        """Parse LLM output and write ACCEPTANCE_REPORT.md.

        Extracts the acceptance report from LLM response and writes to file.

        Args:
            response: LLM response object containing acceptance analysis
            state: Current workflow state

        Returns:
            Dictionary with report_path and validation_status
        """
        checks = _CHECKS.search(response.content)
        content = unfence(_CHECKS.sub("", response.content))
        status = read_verdict(content)
        problems = []
        if checks:
            await self._write_file(_CHECKS_PATH, checks[1])
            await self._format_python()
            results = await run_tests(self.workspace, _CHECKS_PATH, "-v")
            if results["return_code"] != 0:
                problems.append(f"Acceptance checks failed:\n{explain(results)}")
        else:
            problems.append(f"The reply held no checks in {_CHECKS_PATH}")
        if status != "APPROVED" and (reason := _REASON.search(content)):
            problems.append(reason[1].strip())
        if problems:
            # What runs beats what the model says about it.
            status = "REJECTED"
        outcome = "\n\n".join(problems) or "The acceptance checks ran and passed."
        content += f"\n\n## Result\n\n**{status}**\n\n{outcome}\n"
        await self._write_file("ACCEPTANCE_REPORT.md", content)

        # Extract metrics
        frs_met = self._extract_fraction(content, "Functional Requirements Met")
        acs_met = self._extract_fraction(content, "Acceptance Criteria Met")

        return {
            "acceptance_report_path": "ACCEPTANCE_REPORT.md",
            "acceptance_report": content,
            "acceptance_status": status,
            "acceptance_problems": problems,
            "functional_requirements_met": frs_met,
            "acceptance_criteria_met": acs_met,
        }

    def _collect_code_files(self) -> list[Path]:
        """Collect all generated code files for validation.

        Returns:
            List of Path objects for code files
        """
        code_files = []
        src_dir = self.workspace.root / "src"

        if src_dir.exists():
            # Scan for Python files
            for py_file in src_dir.rglob("*.py"):
                # Skip test files and migrations
                if "test_" not in py_file.name and "migrations" not in str(py_file):
                    code_files.append(py_file)

        return code_files

    def _collect_test_files(self) -> list[Path]:
        """Collect all test files for validation.

        Returns:
            List of Path objects for test files
        """
        test_files = []
        tests_dir = self.workspace.root / "tests"

        if tests_dir.exists():
            # Scan for test files
            for test_file in tests_dir.rglob("test_*.py"):
                test_files.append(test_file)

        return test_files

    def _summarize_code_files(self, code_files: list[Path]) -> str:
        """Summarize code files for validation.

        Args:
            code_files: List of code file paths

        Returns:
            Summary of code files with key information
        """
        if not code_files:
            return "No code files found."

        summary_lines = [f"**Total Code Files:** {len(code_files)}\n"]

        # Group by directory
        by_directory: dict[str, list[Path]] = {}
        for file_path in code_files:
            dir_name = str(file_path.parent)
            if dir_name not in by_directory:
                by_directory[dir_name] = []
            by_directory[dir_name].append(file_path)

        # Summarize each directory
        for dir_name, files in sorted(by_directory.items()):
            summary_lines.append(f"\n### {dir_name}")
            for file_path in sorted(files):
                try:
                    content = file_path.read_text(encoding="utf-8")
                    lines = len(content.splitlines())
                    # Extract classes and functions
                    classes = re.findall(r"^class\s+(\w+)", content, re.MULTILINE)
                    functions = re.findall(r"^def\s+(\w+)", content, re.MULTILINE)

                    summary_lines.append(f"- **{file_path.name}** ({lines} lines)")
                    if classes:
                        summary_lines.append(f"  - Classes: {', '.join(classes[:5])}")
                    if functions:
                        summary_lines.append(
                            f"  - Functions: {', '.join(functions[:5])}"
                        )
                except (OSError, UnicodeDecodeError):
                    summary_lines.append(f"- **{file_path.name}** (unreadable)")

        return "\n".join(summary_lines)

    def _summarize_test_files(self, test_files: list[Path]) -> str:
        """Summarize test files for validation.

        Args:
            test_files: List of test file paths

        Returns:
            Summary of test files with key information
        """
        if not test_files:
            return "No test files found."

        summary_lines = [f"**Total Test Files:** {len(test_files)}\n"]

        for test_file in sorted(test_files):
            try:
                content = test_file.read_text(encoding="utf-8")
                # Count test functions
                test_functions = re.findall(r"^def\s+(test_\w+)", content, re.MULTILINE)
                summary_lines.append(
                    f"- **{test_file.name}** ({len(test_functions)} tests)"
                )
                if test_functions:
                    summary_lines.append(
                        f"  - Tests: {', '.join(test_functions[:3])}..."
                    )
            except (OSError, UnicodeDecodeError):
                summary_lines.append(f"- **{test_file.name}** (unreadable)")

        return "\n".join(summary_lines)

    def _extract_fraction(self, content: str, metric_name: str) -> str:
        """Extract fraction metric from report.

        Args:
            content: Report content
            metric_name: Metric name to search for

        Returns:
            Fraction string (e.g., "5/5") or "Unknown"
        """
        # Look for patterns like "Functional Requirements Met:** 5/5
        pattern = rf"\*\*{re.escape(metric_name)}:\*\*\s*(\d+/\d+)"
        match = re.search(pattern, content)
        if match:
            return match.group(1)
        return "Unknown"

    def _get_temperature(self) -> float:
        """Use a low temperature: the same work should get the same verdict."""
        return 0.1
