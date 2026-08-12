"""
Central configuration for the Multi-Agent Research Crew.

Responsibilities:
- Load environment variables (.env)
- Configure LangSmith tracing
- Provide singleton-style factory functions for the Gemini models used
  by each agent role
- Configure a shared logger used across all nodes
"""

from __future__ import annotations

import logging
import os
import sys

from dotenv import load_dotenv
from langchain_google_genai import ChatGoogleGenerativeAI

# --------------------------------------------------------------------------
# 1. Load environment variables
# --------------------------------------------------------------------------
load_dotenv()

REQUIRED_VARS = ["GOOGLE_API_KEY", "TAVILY_API_KEY"]
_missing = [v for v in REQUIRED_VARS if not os.getenv(v)]


# --------------------------------------------------------------------------
# 2. Logging setup — every node logs its state transitions through this
# --------------------------------------------------------------------------
def get_logger(name: str) -> logging.Logger:
    logger = logging.getLogger(name)
    if not logger.handlers:
        handler = logging.StreamHandler(sys.stdout)
        formatter = logging.Formatter(
            fmt="%(asctime)s | %(levelname)-8s | %(name)-22s | %(message)s",
            datefmt="%H:%M:%S",
        )
        handler.setFormatter(formatter)
        logger.addHandler(handler)
        logger.setLevel(logging.INFO)
        logger.propagate = False
    return logger


logger = get_logger("research_crew.config")

if _missing:
    logger.warning(
        "Missing required environment variables: %s. "
        "Copy .env.example to .env and fill in your keys before running.",
        ", ".join(_missing),
    )


# --------------------------------------------------------------------------
# 3. LangSmith tracing configuration
# --------------------------------------------------------------------------
def configure_langsmith() -> None:
    """
    Wire up LangSmith tracing via environment variables. LangChain/LangGraph
    automatically pick these up at runtime — no explicit client code needed,
    but we validate + normalize them here so misconfiguration fails loudly
    instead of silently producing untraced runs.
    """
    tracing_enabled = os.getenv("LANGSMITH_TRACING", "false").lower() == "true"

    if not tracing_enabled:
        logger.info("LangSmith tracing is disabled (LANGSMITH_TRACING != true).")
        return

    api_key = os.getenv("LANGSMITH_API_KEY")
    project = os.getenv("LANGSMITH_PROJECT", "gemini-multi-agent-research")

    if not api_key:
        logger.warning(
            "LANGSMITH_TRACING is true but LANGSMITH_API_KEY is not set. "
            "Tracing will be skipped."
        )
        os.environ["LANGSMITH_TRACING"] = "false"
        return

    # These are the exact env vars LangChain's tracer looks for at runtime.
    os.environ["LANGSMITH_TRACING"] = "true"
    os.environ["LANGSMITH_API_KEY"] = api_key
    os.environ["LANGSMITH_PROJECT"] = project

    # Legacy aliases some LangChain versions still read.
    os.environ["LANGCHAIN_TRACING_V2"] = "true"
    os.environ["LANGCHAIN_API_KEY"] = api_key
    os.environ["LANGCHAIN_PROJECT"] = project

    logger.info("LangSmith tracing ENABLED — project: '%s'", project)


# --------------------------------------------------------------------------
# 4. Gemini model factories
# --------------------------------------------------------------------------
# gemini-3.1-pro-preview: used where deep reasoning / synthesis quality
# matters (Planner, Writer). temperature=0 keeps outline/report structure
# consistent and deterministic across runs.
#
# gemini-3.6-flash: used for the Researcher, which fires many tool-augmented
# calls (one per outline section) where latency/cost matter more than
# maximal reasoning depth.
#
# NOTE: Google's Gemini model lineup moves fast — the 1.5 generation this
# project originally targeted was fully shut down (404s on all requests).
# If you hit a 404 NOT_FOUND on these model strings too, check
# https://ai.google.dev/gemini-api/docs/models for current model IDs and
# https://ai.google.dev/gemini-api/docs/deprecations for shutdown dates,
# then update the strings below — nothing else in the codebase needs to
# change.
# --------------------------------------------------------------------------

def get_planner_llm() -> ChatGoogleGenerativeAI:
    return ChatGoogleGenerativeAI(
        model="gemini-3.1-flash-lite",
        temperature=0,
        max_retries=2,
        timeout=60,
    )


def get_writer_llm() -> ChatGoogleGenerativeAI:
    return ChatGoogleGenerativeAI(
        model="gemini-3.1-flash-lite",
        temperature=0,
        max_retries=2,
        timeout=120,
    )


def get_researcher_llm() -> ChatGoogleGenerativeAI:
    return ChatGoogleGenerativeAI(
        model="gemini-3.1-flash-lite",
        temperature=0,
        max_retries=2,
        timeout=60,
    )


LANGSMITH_PROJECT_NAME = os.getenv("LANGSMITH_PROJECT", "gemini-multi-agent-research")
