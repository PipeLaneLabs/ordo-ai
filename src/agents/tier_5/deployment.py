"""Deployment Agent (Tier 5).

Finalizes deployment configuration including production Dockerfile,
docker-compose.yml, and CI/CD pipeline configurations.
"""

from __future__ import annotations

import re
from typing import Any, ClassVar

from src.agents.base_agent import BaseAgent
from src.llm.base_client import LLMResponse
from src.orchestration.state import WorkflowState


class DeploymentAgent(BaseAgent):
    """Deployment Agent (Tier 5).

    Responsibilities:
    - Generate production-ready Dockerfile with multi-stage builds
    - Finalize docker-compose.yml with all services
    - Generate GitHub Actions workflows for CI/CD
    - Create deployment scripts and configurations

    Primary Outputs:
    - docker/Dockerfile
    - docker/docker-compose.yml
    - .github/workflows/lint-and-test.yml
    - .github/workflows/dependency-scan.yml

    Token Budget: 4,000 per invocation
    Temperature: 0.1 (deterministic for infrastructure config)
    """

    default_token_budget: ClassVar[int] = 4000

    async def _build_prompt(
        self,
        state: WorkflowState,  # noqa: ARG002
        **_kwargs: object,
    ) -> str:
        """Build prompt for deployment configuration generation.

        Reads project context from INFRASTRUCTURE.md, ARCHITECTURE.md,
        and DEPENDENCIES.md to generate production-ready deployment configs.

        Args:
            state: Current workflow state
            **kwargs: Additional parameters

        Returns:
            Formatted prompt string for LLM
        """
        # Read project context files
        infrastructure = (
            await self._read_if_exists("INFRASTRUCTURE.md") or "Not available"
        )
        architecture = await self._read_if_exists("ARCHITECTURE.md") or "Not available"
        dependencies = await self._read_if_exists("DEPENDENCIES.md") or "Not available"
        requirements = await self._read_if_exists("REQUIREMENTS.md") or "Not available"
        project_config = await self._read_if_exists("pyproject.toml") or "Not available"
        root = self.workspace.root
        files = "\n".join(
            str(path.relative_to(root))
            for path in sorted(root.rglob("*"))
            if path.is_file()
            and "cache" not in str(path.relative_to(root))
            and path.suffix != ".pyc"
        )

        prompt = f"""# Deployment Configuration Task

You are a DevOps engineer creating production-ready deployment configurations.

## Project Context

### Infrastructure Requirements
{infrastructure}

### Architecture
{architecture}

### Dependencies
{dependencies}

### Requirements
{requirements}

### pyproject.toml
{project_config}

### Files in the project
{files}

## Your Task

Write the files that this project needs in order to be tested and released.

- **Always:** `.github/workflows/ci.yml`. On push and pull request, on Python 3.12: install
  the project, then run Black, Ruff, mypy and pytest with coverage. Add a pip-audit step.
- **Only for a service:** `Dockerfile`, multi-stage, on a slim Python 3.12 image, with a
  non-root user and a health check that calls the service.
- **Only if the infrastructure names other services:** `compose.yaml` with exactly those
  services.

A library, function or command-line tool gets no Dockerfile and no Compose file.

## Output Format

Use XML-like tags to separate the files:

<FILE name=".github/workflows/ci.yml">
[Complete GitHub Actions workflow content]
</FILE>

## Guidelines

1. **Real paths only:** refer to no file that is not in the list above or in your answer
2. **Install what you run:** the workflow installs every tool that it uses
3. **Current versions:** actions/checkout@v7, actions/setup-python@v7. No "version" key in
   a Compose file
4. **Least access:** set `permissions: contents: read` in the workflow
5. **No secrets:** no password or key in any file, not even an example one
6. **No empty checks:** a health check that always succeeds is worse than none

Generate the files now.
"""

        return prompt

    async def _parse_output(
        self,
        response: LLMResponse,
        _state: WorkflowState,
    ) -> dict[str, Any]:
        """Parse LLM response and save deployment files.

        Extracts deployment configuration content from XML-like tags
        and writes files to appropriate locations.

        Args:
            response: LLM response containing deployment configuration
            state: Current workflow state

        Returns:
            Dictionary with deployment_files list

        Raises:
            ValueError: If no valid deployment files could be parsed
        """
        content = response.content
        files_created = []

        # XML-like parsing with case-insensitive matching
        pattern = r'<FILE\s+name="(.*?)"\s*>\s*(.*?)\s*</FILE>'
        matches = re.finditer(pattern, content, re.DOTALL | re.IGNORECASE)

        for match in matches:
            filename = match.group(1).strip()
            file_content = match.group(2).strip()
            if file_content:  # Only write non-empty content
                await self._write_file(filename, file_content)
                files_created.append(filename)

        if not files_created:
            raise ValueError(
                "No valid deployment files could be parsed from LLM response. "
                "Expected <FILE name='...'>...</FILE> tags."
            )

        return {
            "deployment_files": files_created,
            "deployment_configured": True,
            "deployment_token_count": response.tokens_used,
        }

    def _get_temperature(self) -> float:
        """Use very low temperature for deterministic deployment config.

        Returns:
            Temperature value (0.1 for maximum consistency)
        """
        return 0.1
