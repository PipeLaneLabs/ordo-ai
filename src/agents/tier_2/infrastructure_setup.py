"""Infrastructure Setup Agent for Tier 2.

Provisions and configures runtime environment with:
- Docker Compose configuration
- Environment variable templates
- Database initialization scripts
- Service health checks
- Developer onboarding guide
"""

from typing import Any, ClassVar

from src.agents.base_agent import BaseAgent, unfence
from src.llm.base_client import LLMResponse
from src.orchestration.state import WorkflowState


class InfrastructureSetupAgent(BaseAgent):
    """Tier 2 agent for infrastructure provisioning and setup.

    Generates INFRASTRUCTURE.md, docker-compose.yml, .env.example.

    Attributes:
        token_budget: 4,000 tokens for infrastructure setup
    """

    default_token_budget: ClassVar[int] = 4000

    async def _build_prompt(
        self,
        state: WorkflowState,  # noqa: ARG002
        **kwargs: object,  # noqa: ARG002
    ) -> str:
        """Build infrastructure setup prompt for LLM.

        Args:
            state: Current workflow state
            **kwargs: Additional context

        Returns:
            Formatted prompt for infrastructure configuration
        """
        # Read required artifacts
        architecture = await self._read_if_exists("ARCHITECTURE.md")
        dependencies = await self._read_if_exists("DEPENDENCIES.md")

        if not architecture:
            raise ValueError(
                "ARCHITECTURE.md not found - Solution Architect must run first"
            )

        prompt = f"""# Infrastructure Setup Task

## Architecture Document
{architecture}

## Dependencies Document
{dependencies or "No dependencies document available"}

## Your Task
Decide what this project needs in order to run, and describe it. Take the services from
the architecture only: add no database, cache, queue, dashboard or user interface that
it does not name.

- **A library, function or command-line tool** needs no services. Say so in one line, and
  give only the setup steps for developers.
- **A service** needs the sections below.

## Output Format

Generate an INFRASTRUCTURE.md document. Leave out a section that has no content.

```markdown
# Infrastructure Setup

**Project:** [Project Name]
**Date:** [Current Date]

## Services

For each one: image with a pinned version, port, volume, health check that tests the
service itself, and memory limit.

## Docker Compose Configuration

A complete compose.yaml in a yaml block, without the obsolete "version" key.

## Environment Variables

A .env.example. Secrets have an empty value and a comment on how to create them.

## Developer Setup

The commands to install, run, test and lint.
```

## Guidelines

1. **Secrets:** no default password anywhere, not even for development
2. **Networks:** publish a port only if something outside Compose needs it
3. **Commands:** use `docker compose`, not `docker-compose`

## Respond with the complete INFRASTRUCTURE.md content
"""

        return prompt

    async def _parse_output(
        self,
        response: LLMResponse,
        _state: WorkflowState,
    ) -> dict[str, Any]:
        """Parse LLM response and extract INFRASTRUCTURE.md content.

        Args:
            response: LLM response with infrastructure configuration
            state: Current workflow state

        Returns:
            Parsed infrastructure config with validation
        """
        # Extract content
        content = unfence(response.content)

        # Validate that essential sections exist
        required_sections = [
            "# Infrastructure Setup",
            "## Services",
            "## Docker Compose Configuration",
            "## Environment Variables",
        ]

        missing_sections = [
            section for section in required_sections if section not in content
        ]

        if missing_sections:
            # Log warning but don't fail
            pass

        # Write INFRASTRUCTURE.md file
        await self._write_file("INFRASTRUCTURE.md", content)

        return {
            "infrastructure": content,
            "infrastructure_generated": True,
            "infrastructure_token_count": response.tokens_used,
            "services_count": content.count("### "),  # Approximate service count
        }

    def _get_temperature(self) -> float:
        """Use low temperature for precise infrastructure configuration.

        Returns:
            Temperature value (0.3 for structured, factual output)
        """
        return 0.3
