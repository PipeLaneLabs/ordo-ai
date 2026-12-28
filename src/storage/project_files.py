"""Project files that every generated product shares.

The app writes these itself, because they follow from the code: a model that writes
them again each time gets details wrong, such as a workflow that installs a file that
does not exist.
"""

from __future__ import annotations

import json
import re
import tomllib
from importlib.metadata import version
from pathlib import Path
from typing import Any

from packaging.requirements import InvalidRequirement, Requirement

GITIGNORE = """\
__pycache__/
*.egg-info/
.coverage
.mypy_cache/
.pytest_cache/
.ruff_cache/
.venv/
coverage.json
dist/
.env
"""

CI_WORKFLOW = """\
name: CI

on:
  push:
  pull_request:

permissions:
  contents: read

jobs:
  check:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v7
      - uses: actions/setup-python@v7
        with:
          python-version: "3.12"
      - run: python -m pip install -e ".[dev]"
      - run: black --check .
      - run: ruff check src/
      - run: mypy src/
      - run: pytest --cov=src
      - run: pip-audit --skip-editable
"""

# The same versions check the code here and in the product's own CI.
_DEV_TOOLS = ("black", "ruff", "mypy", "pytest", "pytest-asyncio", "pytest-cov")
_NAME = re.compile(r"[A-Za-z0-9](?:[A-Za-z0-9._-]*[A-Za-z0-9])?")


def packages(root: Path) -> list[str]:
    """Return the names of the import packages under ``src/``."""
    return sorted(path.parent.name for path in (root / "src").glob("*/__init__.py"))


def pyproject(root: Path, proposed: str = "") -> str:
    """Return the project's configuration.

    Args:
        root: The project directory.
        proposed: A pyproject.toml by the engineer. Only its name, description,
            dependencies and commands are used, so it cannot weaken the checks.
    """
    project = _project_table(proposed)
    found = packages(root)
    name = str(project.get("name", ""))
    if not _NAME.fullmatch(name):
        name = found[0].replace("_", "-") if found else "generated-project"
    dev = [f"{tool}=={version(tool)}" for tool in _DEV_TOOLS] + ["pip-audit"]
    lines = [
        "[project]",
        f"name = {_toml(name)}",
        'version = "0.1.0"',
        f"description = {_toml(str(project.get('description', '')))}",
        'requires-python = ">=3.12"',
        f"dependencies = {_toml(_dependencies(project))}",
        "",
        "[project.optional-dependencies]",
        f"dev = {_toml(dev)}",
        "",
        *_commands(project),
        *_build(found),
        *_tools(found),
    ]
    return "\n".join(lines)


def _project_table(proposed: str) -> dict[str, Any]:
    try:
        project = tomllib.loads(proposed).get("project")
    except tomllib.TOMLDecodeError:
        return {}
    return project if isinstance(project, dict) else {}


def _commands(project: dict[str, Any]) -> list[str]:
    scripts = project.get("scripts")
    if not isinstance(scripts, dict) or not scripts:
        return []
    return [
        "[project.scripts]",
        *(f"{_toml(k)} = {_toml(str(v))}" for k, v in scripts.items()),
        "",
    ]


def _build(found: list[str]) -> list[str]:
    if not found:
        return []
    return [
        "[build-system]",
        'requires = ["hatchling"]',
        'build-backend = "hatchling.build"',
        "",
        "[tool.hatch.build.targets.wheel]",
        f"packages = {_toml([f'src/{package}' for package in found])}",
        "",
    ]


def _tools(found: list[str]) -> list[str]:
    return [
        "[tool.black]",
        "line-length = 88",
        "",
        "[tool.ruff]",
        "line-length = 88",
        "",
        "[tool.mypy]",
        'python_version = "3.12"',
        "disallow_untyped_defs = true",
        "explicit_package_bases = true",
        "ignore_missing_imports = true",
        *(['mypy_path = "src"'] if found else []),
        "",
        "[tool.pytest.ini_options]",
        'addopts = "--import-mode=importlib"',
        f"pythonpath = {_toml(['src', '.'] if found else ['.'])}",
        'testpaths = ["tests"]',
        "",
    ]


def _dependencies(project: dict[str, Any]) -> list[str]:
    listed = project.get("dependencies")
    valid = []
    for item in listed if isinstance(listed, list) else []:
        try:
            valid.append(str(Requirement(str(item))))
        except InvalidRequirement:
            continue
    return valid


def _toml(value: str | list[str]) -> str:
    """Write a text, or a list of them, as TOML does.

    That is JSON, except that TOML has no surrogate pairs, which JSON needs to escape
    an emoji, and does not allow a bare delete character.
    """
    return json.dumps(value, ensure_ascii=False).replace("\x7f", "\\u007f")
