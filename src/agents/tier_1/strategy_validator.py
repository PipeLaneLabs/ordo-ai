"""Strategy Validator Agent for Tier 1.

Validates requirements for:
- Feasibility and logical consistency
- Conflicting requirements
- Technical feasibility assessment
- Risk assessment
- Quality gate enforcement
"""

import re
from typing import Any, ClassVar

from src.agents.base_agent import BaseAgent, unfence
from src.exceptions import AgentRejectionError
from src.llm.base_client import LLMResponse
from src.orchestration.state import WorkflowState

# An entry that says there is no blocking issue, such as "None." or "**N/A**".
_SAYS_NONE = re.compile(r"[*_]*(none|n/?a)\b(?! of)", re.IGNORECASE)

_MUST_FIX = "### Must-Fix (Blocking Issues)"


def should_fix(report: str) -> list[str]:
    """Return the points that the next agents settle, without another review."""
    return _points(report, "### Should-Fix")


def _points(report: str, heading: str) -> list[str]:
    """Return the list under a heading, without entries that say there is nothing."""
    issues = []
    for line in report.partition(heading)[2].split("\n"):
        if line.startswith(("## ", "### ")):
            break
        item = re.match(r"\s*(?:\d+\.|[-*])\s*(.+)", line)
        if item and not _SAYS_NONE.match(item[1]):
            issues.append(item[1].strip())
    return issues


def _earlier_review(report: str | None) -> str:
    """Remind the reviewer of what it asked for, so that it does not start over."""
    issues = _points(report or "", _MUST_FIX)
    if not issues:
        return ""
    points = "\n".join(f"- {issue}" for issue in issues)
    return f"""
## You Reviewed an Earlier Version

You rejected it for these points, and the requirements were changed since:

{points}

First judge whether each point is settled. Then look for a contradiction that the change
itself caused. Anything else that you did not object to the first time belongs under
"Should-Fix".
"""


class StrategyValidatorAgent(BaseAgent):
    """Tier 1 agent for requirements validation and feasibility assessment.

    Generates VALIDATION_REPORT.md and blocks progression if critical issues found.

    Attributes:
        token_budget: 6,000 tokens for validation analysis
    """

    default_token_budget: ClassVar[int] = 6000

    async def _build_prompt(
        self,
        state: WorkflowState,
        **_kwargs: object,
    ) -> str:
        """Build validation prompt for LLM.

        Args:
            state: Current workflow state
            **kwargs: Additional context

        Returns:
            Formatted prompt for requirements validation
        """
        requirements = state.get("requirements", "")
        if not requirements:
            requirements = await self._read_if_exists("REQUIREMENTS.md") or ""

        earlier = _earlier_review(await self._read_if_exists("VALIDATION_REPORT.md"))
        prompt = f"""# Requirements Validation Task

## Requirements to Validate

{requirements}

## Your Task

As a Strategy Validator, perform a comprehensive validation of these requirements.

### Validation Framework

#### 1. **Conflict Detection**
Analyze for:
- Contradictory functional requirements
- Incompatible non-functional requirements
- Technology stack conflicts
- Resource constraint conflicts
- Timeline vs scope conflicts

#### 2. **Feasibility Assessment**
Evaluate:
- Technical feasibility (can it be built?)
- Resource feasibility (do we have the skills/tools?)
- Timeline feasibility (realistic estimates?)
- Budget feasibility (cost-effective?)
- Operational feasibility (can it be maintained?)

#### 3. **Risk Assessment**
Identify risks:
- Technical risks (complexity, unknowns)
- Security risks (attack vectors, vulnerabilities)
- Performance risks (scalability, bottlenecks)
- Integration risks (third-party dependencies)
- Compliance risks (regulatory requirements)

Rate each risk: **Critical/High/Medium/Low**

#### 4. **Completeness Check**
Verify:
- All functional areas covered?
- Security requirements adequate?
- Non-functional requirements measurable?
- Acceptance criteria testable?
- Dependencies identified?

#### 5. **Quality Gate Decision**
Based on your analysis:
- **APPROVED:** No blocking issues found → proceed to architecture
- **REJECTED:** Critical/blocking issues found → return to requirements

## Output Format

Generate a VALIDATION_REPORT.md with:

```markdown
# Requirements Validation Report

**Validator:** Strategy Validator Agent
**Date:** [Current Date]
**Status:** [APPROVED/REJECTED]

---

## Executive Summary

[Brief overview of validation results]

**Decision:** [APPROVED/REJECTED]
**Blocking Issues:** [Count]
**High Priority Issues:** [Count]
**Recommendations:** [Key recommendations]

---

## 1. Conflict Analysis

### Finding: [Conflict Title]
- **Severity:** [Critical/High/Medium/Low]
- **Description:** [Detailed explanation]
- **Affected Requirements:** [FR-001, NFR-002, etc.]
- **Impact:** [Consequences if not resolved]
- **Recommendation:** [How to resolve]

[List all conflicts found]

**Summary:** [X conflicts found - Y blocking]

---

## 2. Feasibility Assessment

### 2.1 Technical Feasibility: [FEASIBLE/AT RISK/INFEASIBLE]
- **Assessment:** [Detailed analysis]
- **Concerns:** [Technical challenges]
- **Mitigation:** [Recommended approaches]

### 2.2 Resource Feasibility: [FEASIBLE/AT RISK/INFEASIBLE]
- **Skills Required:** [List]
- **Tools Required:** [List]
- **Availability:** [Assessment]

### 2.3 Timeline Feasibility: [FEASIBLE/AT RISK/INFEASIBLE]
- **Estimated Effort:** [Ballpark estimate]
- **Timeline Concerns:** [Issues]
- **Recommendations:** [Adjustments needed]

### 2.4 Budget Feasibility: [FEASIBLE/AT RISK/INFEASIBLE]
- **Infrastructure Costs:** [Estimate]
- **Third-party Costs:** [Licenses, APIs, etc.]
- **Concerns:** [Budget risks]

---

## 3. Risk Assessment

### Risk Matrix

| Risk ID | Risk Description | Likelihood | Impact | Severity | Mitigation |
|---------|-----------------|------------|--------|----------|------------|
| R-001 | [Description] | [H/M/L] | [H/M/L] | [Critical/High/Medium/Low] | [Strategy] |

### Critical Risks (Immediate Attention Required)
[List and detail all critical risks]

### High Risks (Mitigation Planning Required)
[List and detail all high risks]

---

## 4. Completeness Check

- [ ] All functional requirements clear and testable
- [ ] Non-functional requirements measurable
- [ ] Security requirements comprehensive
- [ ] Acceptance criteria defined
- [ ] Dependencies identified
- [ ] Constraints documented
- [ ] Out-of-scope items clarified

**Gaps Found:** [List any missing areas]

---

## 5. Security Assessment

### Security Coverage: [ADEQUATE/INSUFFICIENT]
- **Authentication:** [Assessment]
- **Authorization:** [Assessment]
- **Data Protection:** [Assessment]
- **Input Validation:** [Assessment]
- **Audit Logging:** [Assessment]

**Security Concerns:** [Critical security gaps, if any]

---

## 6. Recommendations

### Must-Fix (Blocking Issues)
1. [Blocking issue 1]
2. [Blocking issue 2]

### Should-Fix (High Priority)
1. [High priority issue 1]
2. [High priority issue 2]

### Consider (Medium Priority)
1. [Medium priority improvement 1]

---

## 7. Quality Gate Decision

**Decision:** [APPROVED ✅ / REJECTED ❌]

**Rationale:** [Explanation of decision]

**If APPROVED:**
- Ready to proceed to Solution Architect
- [Any conditions or notes]

**If REJECTED:**
- Return to Requirements & Strategy Agent
- Focus areas: [What needs revision]
- Blocking issues must be resolved before re-validation
```

## Validation Rules

1. **REJECT only if** one of these is true:
   - Two requirements contradict each other, so that no code can satisfy both. Name both,
     and give an input for which they disagree. Work the example out first: a wrong
     objection costs as much as a wrong requirement
   - Something that the user asked for is missing, or the document changes it
   - It cannot be built in Python, or it needs something that the agents cannot have
   - It would expose people's data or let an attacker in
2. **APPROVE** everything else. If you can write the correction in one sentence, the
   engineer can make it too: put that sentence under "Should-Fix" and approve. The
   architect and the engineer read that list and follow it. This covers data types,
   formats, names, empty input, error messages and the choice of an algorithm

If nothing blocks, write "None" under "Must-Fix".
{earlier}
## Respond with the complete VALIDATION_REPORT.md content
"""

        return prompt

    async def _parse_output(
        self,
        response: LLMResponse,
        _state: WorkflowState,
    ) -> dict[str, Any]:
        """Parse validation report and enforce quality gate.

        Args:
            response: LLM response with validation report
            state: Current workflow state

        Returns:
            Validation results

        Raises:
            AgentRejectionError: If validation fails with blocking issues
        """
        # Extract content
        content = unfence(response.content)

        decision_match = re.search(
            r"\*\*Decision:\*\*\s*(APPROVED|REJECTED)",
            content,
            flags=re.IGNORECASE,
        )
        status_match = re.search(
            r"\*\*Status:\*\*\s*(APPROVED|REJECTED)",
            content,
            flags=re.IGNORECASE,
        )
        match_result = decision_match or status_match
        decision = match_result.group(1).upper() if match_result is not None else ""

        blocking_count_match = re.search(
            r"\*\*Blocking Issues:\*\*\s*(\d+)",
            content,
            flags=re.IGNORECASE,
        )
        blocking_issues_count = (
            int(blocking_count_match.group(1)) if blocking_count_match else 0
        )

        blocking_issues = _points(content, _MUST_FIX)

        # Write VALIDATION_REPORT.md
        await self._write_file("VALIDATION_REPORT.md", content)

        # Determine quality gate status
        if decision != "APPROVED" or blocking_issues_count > 0 or blocking_issues:
            # Validation failed - raise rejection
            raise AgentRejectionError(
                agent="RequirementsStrategyAgent",
                validator="StrategyValidatorAgent",
                reason="Requirements validation failed - blocking issues found",
                details={
                    "blocking_issues": blocking_issues,
                    "blocking_issues_count": blocking_issues_count,
                    "validation_status": decision or "REJECTED",
                    "report_location": "VALIDATION_REPORT.md",
                },
            )

        # Validation passed
        return {
            "validation_report": content,
            "validation_status": "APPROVED",
            "validation_passed": True,
            "blocking_issues_count": blocking_issues_count,
            "validation_token_count": response.tokens_used,
        }

    def _get_temperature(self) -> float:
        """Use low temperature for deterministic validation.

        Returns:
            Temperature value (0.3 for consistent, analytical evaluation)
        """
        return 0.3
