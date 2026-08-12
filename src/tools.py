"""
Tool integration for the Research Crew.

Uses the Tavily Search API, exposed both as a raw callable (for direct
use inside the Researcher node) and as a LangChain-compatible tool
(in case you want to bind it to a tool-calling agent instead of the
manual ReAct-style loop used in agents.py).
"""

from __future__ import annotations

import os

from langchain_core.tools import tool
from tavily import TavilyClient

from src.config import get_logger

logger = get_logger("research_crew.tools")

_client: TavilyClient | None = None


def _get_client() -> TavilyClient:
    global _client
    if _client is None:
        api_key = os.getenv("TAVILY_API_KEY")
        if not api_key:
            raise RuntimeError(
                "TAVILY_API_KEY is not set. Add it to your .env file."
            )
        _client = TavilyClient(api_key=api_key)
    return _client


def web_search(query: str, max_results: int = 5) -> dict:
    """
    Run a Tavily web search and return a compact result dict:
    {"answer": str, "results": [{"title", "url", "content"}, ...]}
    """
    logger.info("Tavily search | query=%r max_results=%d", query, max_results)
    client = _get_client()
    response = client.search(
        query=query,
        max_results=max_results,
        include_answer=True,
        search_depth="advanced",
    )
    results = [
        {
            "title": r.get("title", ""),
            "url": r.get("url", ""),
            "content": r.get("content", ""),
        }
        for r in response.get("results", [])
    ]
    logger.info("Tavily search returned %d results", len(results))
    return {"answer": response.get("answer", ""), "results": results}


@tool("web_search", return_direct=False)
def web_search_tool(query: str) -> str:
    """
    Search the live web for a given query and return a synthesized
    answer plus the top sources. Use this to gather up-to-date facts,
    statistics, or context for a research section.
    """
    result = web_search(query)
    sources_block = "\n".join(
        f"- {r['title']}: {r['url']}" for r in result["results"]
    )
    return f"Answer summary: {result['answer']}\n\nSources:\n{sources_block}"
