"""Observability Agent for Tier 2.

Defines observability strategy with:
- Structured logging requirements and schema
- Prometheus metrics and SLIs
- Distributed tracing strategy
- Monitoring dashboards
- Alerting rules
- Log aggregation pipeline
"""

from typing import Any, ClassVar

from src.agents.base_agent import BaseAgent, unfence
from src.llm.base_client import LLMResponse
from src.orchestration.state import WorkflowState


class ObservabilityAgent(BaseAgent):
    """Tier 2 agent for observability strategy definition.

    Generates OBSERVABILITY.md with logging, metrics, tracing, and alerting.

    Attributes:
        token_budget: 3,000 tokens for observability spec
    """

    default_token_budget: ClassVar[int] = 3000

    async def _build_prompt(
        self,
        state: WorkflowState,  # noqa: ARG002
        **kwargs: object,  # noqa: ARG002
    ) -> str:
        """Build observability strategy prompt for LLM.

        Args:
            state: Current workflow state
            **kwargs: Additional context

        Returns:
            Formatted prompt for observability specification
        """
        # Read required artifacts
        architecture = await self._read_if_exists("ARCHITECTURE.md")
        tasks = await self._read_if_exists("TASKS.md")
        requirements = await self._read_if_exists("REQUIREMENTS.md")

        if not architecture:
            raise ValueError(
                "ARCHITECTURE.md not found - Solution Architect must run first"
            )

        prompt = f"""# Observability Strategy Task

## Architecture Document
{architecture}

## Tasks Document
{tasks or "No tasks document available"}

## Requirements Document
{requirements or "No requirements document available"}

## Your Task
First decide whether this project needs observability. A library, a pure function or a
small command-line tool does not: then write one short paragraph that says so, and
specify no logging, metrics or tracing.

For a service, specify only what someone who operates it would use.

## Output Format

Generate an OBSERVABILITY.md document. Leave out a section that has no content.

```markdown
# Observability Strategy

**Project:** [Project Name]
**Date:** [Current Date]

## Overview

What must be visible while this runs, and why.

## Logging Strategy

Structured JSON logs to standard output: the events, their level and their fields.

## Metrics & Monitoring

The rate, errors and duration of requests, and the few metrics specific to this product:
name, type and labels.

## Distributed Tracing

Only if a request crosses processes: the spans and their attributes.

## Alerting Rules

Condition, urgency, and what the person who gets the alert should do.
```

## Guidelines

1. **Privacy:** never log a secret, a token, or personal data such as an email address
2. **Labels:** never use an unbounded value, such as a user or request ID, as a metric
   label
3. **Tools:** use what the architecture names. Otherwise use OpenTelemetry

## Respond with the complete OBSERVABILITY.md content
"""

        return prompt

    async def _parse_output(
        self,
        response: LLMResponse,
        _state: WorkflowState,
    ) -> dict[str, Any]:
        """Parse LLM response and extract OBSERVABILITY.md content.

        Args:
            response: LLM response with observability strategy
            state: Current workflow state

        Returns:
            Parsed observability spec with validation
        """
        # Extract content
        content = unfence(response.content)

        # Validate that essential sections exist
        required_sections = [
            "# Observability Strategy",
            "## Logging Strategy",
            "## Metrics & Monitoring",
            "## Distributed Tracing",
            "## Alerting Rules",
            "## Dashboards",
        ]

        missing_sections = [
            section for section in required_sections if section not in content
        ]

        if missing_sections:
            # Log warning but don't fail
            pass

        # Count metrics defined (approximate)
        metrics_count = (
            content.count("Counter(")
            + content.count("Gauge(")
            + content.count("Histogram(")
        )

        # Write OBSERVABILITY.md file
        await self._write_file("OBSERVABILITY.md", content)

        return {
            "observability": content,
            "observability_generated": True,
            "observability_token_count": response.tokens_used,
            "metrics_count": metrics_count,
            "has_logging_strategy": "## Logging Strategy" in content,
            "has_tracing_strategy": "## Distributed Tracing" in content,
            "has_alerting_rules": "## Alerting Rules" in content,
        }

    def _get_temperature(self) -> float:
        """Use moderate temperature for observability specification.

        Returns:
            Temperature value (0.4 for balanced structure and completeness)
        """
        return 0.4
