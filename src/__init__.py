"""Ordo AI: a LangGraph pipeline that plans, writes, checks and documents code."""

import os

# The build of the Docker image sets it
__version__ = os.getenv("POETRY_DYNAMIC_VERSIONING_BYPASS", "0.0.0")
