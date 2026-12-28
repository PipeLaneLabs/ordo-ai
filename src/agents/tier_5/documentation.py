"""Documentation Agent (Tier 5).

Generates end-user and developer documentation including README.md,
API_REFERENCE.md, and TROUBLESHOOTING.md based on project artifacts.
"""

from __future__ import annotations

import ast
import re
import sys
from typing import Any, ClassVar

from src.agents.base_agent import BaseAgent
from src.llm.base_client import LLMResponse
from src.orchestration.state import WorkflowState

_EXAMPLE = re.compile(r"^```python\s*\n(.*?)^```\s*$", re.DOTALL | re.MULTILINE)
_EXAMPLE_SECONDS = 20
# How often the agent may correct its own documents before the stage is rejected.
_MAX_REPAIRS = 2
_DOCUMENTS = ("README.md", "docs/API_REFERENCE.md", "docs/TROUBLESHOOTING.md")
_INSTALLED_FILE = re.compile(r"pip install (?:\S+ )*?-r (\S+)")


_DEFINITION = re.compile(r"\s*(?:@[^\n]*\n\s*)*(?:async )?(def|class) (\w+)")


def _lists_definition(block: str, source: str) -> bool:
    """Tell whether a code block shows part of the product, and is no example."""
    match = _DEFINITION.match(block)
    return bool(match and re.search(rf"\b{match[1]} {match[2]}\b", source))


def _explaining(code: str) -> str:
    """Make each failing ``assert`` name the value that the code really returned."""
    try:
        tree = ast.parse(code)
    except SyntaxError:
        return code  # Fails when it runs, with Python's own message
    for node in ast.walk(tree):
        if (
            isinstance(node, ast.Assert)
            and node.msg is None
            and isinstance(node.test, ast.Compare)
        ):
            claim = ast.Constant(
                f"{ast.unparse(node.test)} is wrong. The left side is "
            )
            value = ast.Call(ast.Name("repr", ast.Load()), [node.test.left], [])
            node.msg = ast.BinOp(claim, ast.Add(), value)
    return ast.unparse(tree)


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

    async def execute(self, state: WorkflowState, **kwargs: object) -> WorkflowState:
        """Write the documents, and correct them while their examples fail.

        A wrong example is this agent's own fault. A rejection would pay for an
        analysis of the cause, and ask a person to approve the same code once more.
        """
        updated = await super().execute(state, **kwargs)
        for _ in range(_MAX_REPAIRS):
            problems = updated["partial_artifacts"].get("example_problems")
            if not problems:
                break
            failed = updated.copy()
            failed["blocking_issues"] = list(problems)
            failed["routing_decision"] = {}
            updated = await super().execute(failed, **kwargs)
        return updated

    async def _previous_work(self, _state: WorkflowState) -> str:
        """Return the documents as this agent wrote them, in its own format."""
        texts = {name: await self._read_if_exists(name) for name in _DOCUMENTS}
        return "\n\n".join(
            f'<FILE name="{name}">\n{text}\n</FILE>'
            for name, text in texts.items()
            if text
        )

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
For a command, show a small input file and the command to run on it. State the limits
that the code and its docstrings name.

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
   security that the documents above did not measure. Call a result the best, fewest
   or optimal only if the code guarantees it, and state its limits
2. **Be short:** a small project needs a short README
3. **Runnable examples:** the app runs all ```python blocks of a file together, in order,
   and rejects the document if one fails. Import by the package name, and show
   results with `assert`, which the app checks, not in a comment, which nothing checks.
   Where the order of a result does not matter, compare it with `sorted` or as a set.
   If an example failed, the app names the real value: correct the example and its text
   Put signatures in the text, not in a block. Install with `pip install .`, test with
   `pip install -e ".[dev]"` and `pytest`
4. **Be plain:** simple language, with examples that run as they are
5. **Invent nothing:** no licence, support address or repository URL that is not above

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
            "example_problems": await self._failed_examples(files_created),
            "documentation_files": files_created,
            "documentation_generated": True,
            "documentation_token_count": response.tokens_used,
        }

    async def _failed_examples(self, files: list[str]) -> list[str]:
        """Run the Python examples of each document, as a reader would.

        The usual documents are always checked: an earlier reply may have written one
        that this reply left out.
        """
        problems = []
        source = await self._python_files("src")
        for name in dict.fromkeys([*files, *_DOCUMENTS]):
            text = await self._read_if_exists(name) or ""
            problems += [
                f"{name} installs {path}, which does not exist"
                for path in _INSTALLED_FILE.findall(text)
                if not self.workspace.resolve(path).exists()
            ]
            # Later examples in a document may build on earlier ones.
            code = "\n\n".join(
                block
                for block in _EXAMPLE.findall(text)
                if not _lists_definition(block, source)
            )
            if not code:
                continue
            result = await self.workspace.run(
                [sys.executable, "-c", _explaining(code)],
                timeout_seconds=_EXAMPLE_SECONDS,
                import_src=True,
            )
            # -1 is an example that keeps running, such as a server.
            if result["return_code"] > 0:
                error = result["stderr"].strip()[-1500:]
                problems.append(f"The Python examples in {name} fail:\n{error}")
        return problems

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
