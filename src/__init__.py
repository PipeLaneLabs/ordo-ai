"""
Multi-Tier Agent Ecosystem

A LangGraph pipeline of agents in tiers 0 to 5 that plans, writes, checks and
documents code. Status: alpha.
"""

import os


# --- FIX: Read version from Docker build arg/env if available ---
# If running locally without Docker, it defaults to "0.0.0"
__version__ = os.getenv("POETRY_DYNAMIC_VERSIONING_BYPASS", "0.0.0")

__author__ = "Harman"
