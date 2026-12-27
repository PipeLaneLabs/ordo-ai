"""Documentation Agent (Tier 5).

Generates end-user and developer documentation including README.md,
API_REFERENCE.md, and TROUBLESHOOTING.md based on project artifacts.
"""

from __future__ import annotations

import re
from typing import Any, ClassVar

from src.agents.base_agent import BaseAgent
from src.llm.base_client import LLMResponse
from src.orchestration.state import WorkflowState


class DocumentationAgent(BaseAgent):
    """Documentation Agent (Tier 5).

    Responsibilities:
    - Generate README.md with project overview and quickstart guide
    - Generate API_REFERENCE.md with endpoint documentation
    - Generate TROUBLESHOOTING.md with common issues and solutions
    - Extract information from ARCHITECTURE.md, TASKS.md, and code files

    Primary Outputs:
    - README.md
    - docs/API_REFERENCE.md
    - docs/TROUBLESHOOTING.md

    Token Budget: 8,000 per invocation
    Temperature: 0.3 (balanced creativity for documentation)
    """

    default_token_budget: ClassVar[int] = 8000

    async def _build_prompt(
        self,
        state: WorkflowState,  # noqa: ARG002
        **_kwargs: object,
    ) -> str:
        """Build prompt for documentation generation.

        Reads project context from REQUIREMENTS.md, ARCHITECTURE.md, TASKS.md,
        and analyzes code structure to generate comprehensive documentation.

        Args:
            state: Current workflow state
            **kwargs: Additional parameters

        Returns:
            Formatted prompt string for LLM
        """
        # Read project context files
        requirements = await self._read_if_exists("REQUIREMENTS.md") or "Not available"
        architecture = await self._read_if_exists("ARCHITECTURE.md") or "Not available"
        tasks = await self._read_if_exists("TASKS.md") or "Not available"
        dependencies = await self._read_if_exists("DEPENDENCIES.md") or "Not available"
        infrastructure = (
            await self._read_if_exists("INFRASTRUCTURE.md") or "Not available"
        )

        # Collect code structure information
        code_structure = self._analyze_code_structure()
        source = await self._python_files("src")

        prompt = f"""# Documentation Generation Task

You are a technical writer creating comprehensive documentation for a software project.

## Project Context

### Requirements
{requirements}

### Architecture
{architecture}

### Tasks
{tasks}

### Dependencies
{dependencies}

### Infrastructure
{infrastructure}

### Code Structure
{code_structure}

### Source Code
{source}

## Your Task

Write the documentation that this project needs. The source code above is the truth:
where another document disagrees with it, follow the code.

### 1. README.md (always)
What it does, how to install it, a usage example that works, and how to run the tests.

### 2. docs/API_REFERENCE.md (only for an HTTP API, or a library with several functions)
Each endpoint or public function: parameters, result, errors and an example.

### 3. docs/TROUBLESHOOTING.md (only for something that people deploy and operate)
Problems that can really happen with this code, and their solutions.

## Output Format

Use XML-like tags to separate the files:

<FILE name="README.md">
[Complete README content in markdown format]
</FILE>

<FILE name="docs/API_REFERENCE.md">
[Complete API reference content in markdown format]
</FILE>

<FILE name="docs/TROUBLESHOOTING.md">
[Complete troubleshooting guide content in markdown format]
</FILE>

Leave out a file that the project does not need.

## Guidelines

1. **Be accurate:** describe only what the code does. Claim no speed, coverage or
   security that the documents above did not measure
2. **Be short:** a small project needs a short README
3. **Be plain:** simple language, with examples that run as they are
4. **Invent nothing:** no licence, support address or repository URL that is not above

Generate the documentation now.
"""

        return prompt

    async def _parse_output(
        self,
        response: LLMResponse,
        _state: WorkflowState,
    ) -> dict[str, Any]:
        """Parse LLM response and save documentation files.

        Extracts documentation content from XML-like tags and writes files.
        Falls back to markdown header detection if no XML tags found.

        Args:
            response: LLM response containing documentation content
            state: Current workflow state

        Returns:
            Dictionary with documentation_files list

        Raises:
            ValueError: If no valid documentation files could be parsed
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

        # Fallback: if no XML matches found, try to extract markdown content
        if not files_created and "# " in content and content.startswith("# "):
            # Look for markdown headers and try to save as README.md
            await self._write_file("README.md", content)
            files_created.append("README.md")

        if not files_created:
            raise ValueError(
                "No valid documentation files could be parsed from LLM response. "
                "Expected <FILE name='...'>...</FILE> tags or markdown content."
            )

        return {
            "documentation_files": files_created,
            "documentation_generated": True,
            "documentation_token_count": response.tokens_used,
        }

    def _get_temperature(self) -> float:
        """Use moderate temperature for documentation generation.

        Returns:
            Temperature value (0.3 for balanced creativity and accuracy)
        """
        return 0.3

    def _analyze_code_structure(self) -> str:
        """Analyze project code structure for documentation.

        Returns:
            Formatted string describing project structure
        """
        src_path = self.workspace.root / "src"
        if not src_path.exists():
            return "Code structure not available"

        structure_lines = ["Project Structure:", "```"]

        # Collect directories and key files
        for item in sorted(src_path.rglob("*")):
            if item.is_file() and item.suffix == ".py":
                relative_path = item.relative_to(self.workspace.root)
                structure_lines.append(f"  {relative_path}")

        structure_lines.append("```")
        return "\n".join(structure_lines)
