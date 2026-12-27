"""Static Analysis Agent (Tier 3).

Performs fast, automated code quality checks before tests run.
Runs black, ruff, mypy, and radon complexity analysis.
"""

from __future__ import annotations

import asyncio
import json
import re
import sys
from datetime import UTC, datetime
from typing import Any, ClassVar

from src.agents.base_agent import BaseAgent
from src.llm.base_client import LLMResponse
from src.orchestration.state import WorkflowState
from src.storage.workspace import CommandResult


class StaticAnalysisAgent(BaseAgent):
    """Static Analysis Agent (Tier 3).

    Responsibilities:
    - Runs automated code quality checks (black, ruff, mypy, radon)
    - Validates coding standards from ARCHITECTURE.md
    - Generates COMPLIANCE_LOG.md with actionable feedback
    - Rejects code if critical issues are found
    - Provides fast feedback (10-30 seconds vs minutes of test running)

    Why This Agent is Critical:
    - Fast feedback loop (10 seconds vs 3 minutes for full tests)
    - Catches basic errors early (syntax, types, style)
    - Deterministic (same result every time)
    - No dependencies (doesn't need DB, external services)

    Attributes:
        name: Agent name ("StaticAnalysisAgent")
        llm_client: LLM provider client
        budget_guard: Budget tracking and enforcement
        settings: Application settings
        token_budget: 2,000 tokens
    """

    default_token_budget: ClassVar[int] = 2000

    async def execute(
        self,
        state: WorkflowState,
        **_kwargs: object,
    ) -> WorkflowState:
        """Override execute to run tools before LLM analysis.

        Execution flow:
        1. Run static analysis tools (black, ruff, mypy, radon)
        2. Build prompt with tool results
        3. Call LLM to analyze and generate report
        4. Parse output and save COMPLIANCE_LOG.md
        5. Update state with pass/fail status

        Args:
            state: Current workflow state
            **kwargs: Additional parameters

        Returns:
            Updated workflow state with analysis results
        """
        # 1. Format the code, then run static analysis tools on it
        updated_state = await self._format_code(state)
        tool_results = await self._run_analysis_tools()

        # 2. Proceed with standard execution (build prompt -> call LLM -> parse)
        # Note: tool_results are passed via state for LLM context
        updated_state["tool_results"] = {k: dict(v) for k, v in tool_results.items()}
        return await super().execute(updated_state)

    async def _format_code(self, state: WorkflowState) -> WorkflowState:
        """Fix the layout and import order, which need no judgement and no model.

        Later stages read the code from the state, so it gets the formatted files.
        """
        await self._format_python()
        updated = state.copy()
        updated["code_files"] = await self._reread(state.get("code_files") or {})
        return updated

    async def _run_analysis_tools(self) -> dict[str, CommandResult]:
        """Run static analysis tools in parallel.

        Tools executed:
        - black --check: Code formatting
        - ruff check: Linting (replaces flake8)
        - mypy: Type checking
        - radon cc: Cyclomatic complexity

        Returns:
            Dictionary with tool results (command, return_code, stdout, stderr)
        """
        tools = {
            "black": ["black", "--check", "src/"],
            "ruff": ["ruff", "check", "src/"],
            # Without the flag, mypy finds src/a.py twice when src/b.py imports src.a.
            "mypy": [
                *("mypy", "src/"),
                *("--ignore-missing-imports", "--explicit-package-bases"),
            ],
            "radon": ["radon", "cc", "src/", "-a", "-nb"],
        }
        results = await asyncio.gather(
            *(
                self.workspace.run([sys.executable, "-m", *cmd])
                for cmd in tools.values()
            )
        )
        return dict(zip(tools, results, strict=True))

    async def _build_prompt(self, state: WorkflowState, **_kwargs: object) -> str:
        """Build prompt with tool analysis results.

        Reads ARCHITECTURE.md for coding standards and incorporates
        tool results for LLM analysis.

        Args:
            state: Current workflow state
            **_kwargs: Additional context (unused)

        Returns:
            Formatted prompt string for LLM
        """
        tool_results = state.get("tool_results", {})
        tool_results_dict = tool_results if isinstance(tool_results, dict) else {}
        architecture = (
            await self._read_if_exists("ARCHITECTURE.md")
            or "ARCHITECTURE.md not found."
        )

        # Extract coding standards section
        cursorrules = await self._read_if_exists(".cursorrules") or ""

        prompt = f"""You are the Static Analysis Agent (Tier 3).

Your mission is to provide fast, deterministic code quality feedback.

## Coding Standards (from ARCHITECTURE.md)

{architecture}

## .cursorrules (Coding Conventions)

{cursorrules}

## Tool Execution Results

### Black (Code Formatting)
**Command:** {tool_results_dict.get('black', {}).get('command', 'N/A')}
**Return Code:** {tool_results_dict.get('black', {}).get('return_code', 'N/A')}
**Output:**
```
{tool_results_dict.get('black', {}).get('stdout', '')}
{tool_results_dict.get('black', {}).get('stderr', '')}
```

### Ruff (Linting)
**Command:** {tool_results_dict.get('ruff', {}).get('command', 'N/A')}
**Return Code:** {tool_results_dict.get('ruff', {}).get('return_code', 'N/A')}
**Output:**
```
{tool_results_dict.get('ruff', {}).get('stdout', '')}
{tool_results_dict.get('ruff', {}).get('stderr', '')}
```

### Mypy (Type Checking)
**Command:** {tool_results_dict.get('mypy', {}).get('command', 'N/A')}
**Return Code:** {tool_results_dict.get('mypy', {}).get('return_code', 'N/A')}
**Output:**
```
{tool_results_dict.get('mypy', {}).get('stdout', '')}
{tool_results_dict.get('mypy', {}).get('stderr', '')}
```

### Radon (Complexity Analysis)
**Command:** {tool_results_dict.get('radon', {}).get('command', 'N/A')}
**Return Code:** {tool_results_dict.get('radon', {}).get('return_code', 'N/A')}
**Output:**
```
{tool_results_dict.get('radon', {}).get('stdout', '')}
{tool_results_dict.get('radon', {}).get('stderr', '')}
```

## Instructions

1. **Analyze Tool Results:**
   - Identify critical issues (must fix)
   - Identify warnings (should fix)
   - Identify complexity violations (cyclomatic complexity > 10)

2. **Generate COMPLIANCE_LOG.md:**
   - Analysis date and time
   - Overall status (APPROVED or REJECTED)
   - Detailed breakdown by tool
   - List of critical issues with file:line references
   - Actionable recommendations for Software Engineer
   - Estimated fix time

3. **Decision Logic:**
   - REJECT if:
     * Any tool has critical errors (return code != 0 for black, ruff, mypy)
     * Cyclomatic complexity > 10 for any function
     * Type errors found
     * Formatting violations found
   - APPROVE if:
     * All tools return 0 (or clean output)
     * No complexity violations
     * No type errors

## Output Format

Provide COMPLIANCE_LOG.md content:
```markdown:COMPLIANCE_LOG.md
# Code Compliance Log

**Analysis Date:** {datetime.now(UTC).strftime("%Y-%m-%d %H:%M:%S")}
**Status:** ❌ REJECTED | ✅ APPROVED

## Summary
...

## Black (Formatting)
...

## Ruff (Linting)
...

## Mypy (Type Checking)
...

## Radon (Complexity)
...

## Critical Issues (Must Fix)
1. ...

## Recommendations
...

## Estimated Fix Time
...
```

Also provide JSON summary:
```json
{{
    "status": "APPROVED" | "REJECTED",
    "critical_issues_count": 0,
    "critical_issues": ["issue1", "issue2"],
    "route_to": "Software Engineer" | "Quality Engineer"
}}
```
"""
        return prompt

    async def _parse_output(
        self,
        response: LLMResponse,
        state: WorkflowState,
    ) -> dict[str, Any]:
        """Parse LLM output and save COMPLIANCE_LOG.md.

        Extracts markdown report and JSON summary from LLM response.

        Args:
            response: LLM response object
            state: Current workflow state

        Returns:
            Dictionary with:
                - report_generated: Boolean
                - status: "APPROVED" or "REJECTED"
                - critical_issues_count: Integer
                - critical_issues: List of issues
                - route_to: Next agent to route to
        """
        content = response.content
        result: dict[str, Any] = {}

        # Extract and save COMPLIANCE_LOG.md
        md_pattern = r"```markdown:COMPLIANCE_LOG\.md\n(.*?)```"
        md_match = re.search(md_pattern, content, re.DOTALL)
        if md_match:
            report_content = md_match.group(1)
            await self._write_file("COMPLIANCE_LOG.md", report_content)
            result["compliance_log"] = report_content
            result["report_generated"] = True
        else:
            # Fallback: try without filename
            md_pattern_alt = r"```markdown\n(.*?)```"
            md_match_alt = re.search(md_pattern_alt, content, re.DOTALL)
            if md_match_alt:
                report_content = md_match_alt.group(1)
                await self._write_file("COMPLIANCE_LOG.md", report_content)
                result["compliance_log"] = report_content
                result["report_generated"] = True

        # Extract JSON summary
        json_pattern = r"```json\n(.*?)\n```"
        json_match = re.search(json_pattern, content, re.DOTALL)
        if json_match:
            try:
                summary = json.loads(json_match.group(1))
                result.update(summary)
            except json.JSONDecodeError as e:
                result["status"] = "ERROR"
                result["error"] = f"Failed to parse JSON summary: {e!s}"

        if "status" not in result:
            result["status"] = "ERROR"
            result["error"] = "No verdict found in the analysis"

        # The tools decide, not the model: a failed tool cannot be talked past.
        failures = self._failed_tools(state.get("tool_results", {}))
        if failures:
            result["status"] = "REJECTED"
            result["critical_issues"] = failures
            result["critical_issues_count"] = len(failures)
        elif state.get("tool_results") and result["status"] == "REJECTED":
            # Nor can a model reject on taste what every tool accepts.
            result["status"] = "APPROVED"
            result["critical_issues"] = []
            result["critical_issues_count"] = 0

        return result

    @staticmethod
    def _failed_tools(tool_results: dict[str, dict[str, Any]]) -> list[str]:
        """Describe each tool that failed, and each function that is too complex."""
        complexity = tool_results.get("radon", {}).get("stdout", "")
        return [
            f"radon: {line.strip()}: split it, the limit is a complexity of 10"
            for line in complexity.splitlines()
            # Radon grades 11 and above as C or worse. A class line is an average.
            if re.search(r"^\s+[FM] .* - [C-F]$", line)
        ] + [
            f"{tool}: {(run['stdout'] or run['stderr']).strip()[:1500]}"
            for tool in ("black", "ruff", "mypy")
            if (run := tool_results.get(tool)) and run["return_code"] != 0
        ]

    def _get_temperature(self) -> float:
        """Get LLM temperature for static analysis.

        Static Analysis uses low temperature (0.1) for:
        - Deterministic analysis
        - Consistent report generation
        - Minimal hallucinations

        Returns:
            Temperature value: 0.1 (very low for determinism)
        """
        return 0.1
