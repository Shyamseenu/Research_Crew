"""
Agent (node) definitions for the Multi-Agent Research Crew.

Each function is a LangGraph node: it accepts the current GraphState and
returns a partial dict of updates to merge into it. Every node:
  1. Logs entry state relevant to its job
  2. Calls its Gemini model (with a role-appropriate temperature/model size)
  3. Logs the resulting state transition before returning

Models:
  - Planner  -> gemini-1.5-pro   (structured outline reasoning)
  - Researcher -> gemini-1.5-flash (per-section summarization, tool-augmented)
  - Writer   -> gemini-1.5-pro   (final long-form synthesis)
"""

from __future__ import annotations

from typing import List

from langchain_core.messages import HumanMessage, SystemMessage
from pydantic import BaseModel, Field

from src.config import get_logger, get_planner_llm, get_researcher_llm, get_writer_llm
from src.state import GraphState
from src.tools import web_search

logger = get_logger("research_crew.agents")


def _extract_text(content) -> str:
    """
    Normalize an AIMessage's `.content` into plain text.

    Some Gemini model generations (notably reasoning-capable 3.x models)
    return `.content` as a list of content blocks — e.g.
    [{"type": "text", "text": "..."}, {"type": "thinking", ...}] — rather
    than a plain string. Older models return a plain string. This handles
    both so callers don't have to care which model is configured.
    """
    if isinstance(content, str):
        return content

    if isinstance(content, list):
        parts = []
        for block in content:
            if isinstance(block, str):
                parts.append(block)
            elif isinstance(block, dict):
                # Only surface actual text blocks — skip thinking/signature/
                # other non-text block types.
                if block.get("type", "text") == "text" and "text" in block:
                    parts.append(block["text"])
        return "".join(parts)

    return str(content)


# --------------------------------------------------------------------------
# Structured output schemas
# --------------------------------------------------------------------------
class Outline(BaseModel):
    sections: List[str] = Field(
        description="3 to 6 concise section titles that together form a "
        "logical research outline for the topic."
    )


class SectionSummary(BaseModel):
    findings: str = Field(description="A dense, well-organized summary of the "
                           "researched findings for this section, 150-300 words.")


# --------------------------------------------------------------------------
# Planner node
# --------------------------------------------------------------------------
def planner_node(state: GraphState) -> dict:
    topic = state["topic"]
    logger.info("[PLANNER] Received topic: %r", topic)

    llm = get_planner_llm().with_structured_output(Outline)
    system = SystemMessage(
        content=(
            "You are a senior research strategist. Break down the given "
            "topic into a clear, non-redundant research outline of 3-6 "
            "sections that a research team could investigate in parallel. "
            "Each section title should be specific and actionable, not vague."
        )
    )
    human = HumanMessage(content=f"Topic: {topic}")

    result: Outline = llm.invoke([system, human])
    logger.info("[PLANNER] Produced outline with %d sections: %s",
                len(result.sections), result.sections)

    return {"outline": result.sections}


# --------------------------------------------------------------------------
# Researcher node
# --------------------------------------------------------------------------
def researcher_node(state: GraphState) -> dict:
    topic = state["topic"]
    outline = state.get("outline", [])
    logger.info("[RESEARCHER] Starting research across %d sections", len(outline))

    summarizer = get_researcher_llm().with_structured_output(SectionSummary)
    notes: List[dict] = []

    for i, section in enumerate(outline, start=1):
        query = f"{topic} — {section}"
        logger.info("[RESEARCHER] (%d/%d) Searching: %r", i, len(outline), query)

        try:
            search_result = web_search(query, max_results=5)
        except Exception as exc:  # noqa: BLE001
            logger.error("[RESEARCHER] Search failed for %r: %s", query, exc)
            notes.append({
                "section": section,
                "query_used": query,
                "findings": f"Research failed for this section: {exc}",
                "sources": [],
            })
            continue

        raw_context = "\n\n".join(
            f"Source: {r['title']} ({r['url']})\n{r['content']}"
            for r in search_result["results"]
        )
        sources = [r["url"] for r in search_result["results"]]

        system = SystemMessage(
            content=(
                "You are a research analyst. Given raw search results for a "
                "specific report section, distill them into a dense, "
                "factual, well-organized summary suitable for a report. "
                "Do not editorialize; stick to what the sources support."
            )
        )
        human = HumanMessage(
            content=(
                f"Report section: {section}\n"
                f"Topic context: {topic}\n\n"
                f"Raw search results:\n{raw_context or 'No results found.'}\n\n"
                f"Tavily answer summary: {search_result['answer']}"
            )
        )
        summary: SectionSummary = summarizer.invoke([system, human])

        logger.info("[RESEARCHER] (%d/%d) Section %r summarized (%d chars, %d sources)",
                    i, len(outline), section, len(summary.findings), len(sources))

        notes.append({
            "section": section,
            "query_used": query,
            "findings": summary.findings,
            "sources": sources,
        })

    logger.info("[RESEARCHER] Completed research for all %d sections", len(notes))
    return {"notes": notes}


# --------------------------------------------------------------------------
# Writer node
# --------------------------------------------------------------------------
def writer_node(state: GraphState) -> dict:
    topic = state["topic"]
    notes = state.get("notes", [])
    logger.info("[WRITER] Synthesizing final report from %d researched sections", len(notes))

    notes_block = "\n\n".join(
        f"### {n['section']}\n"
        f"Findings: {n['findings']}\n"
        f"Sources: {', '.join(n['sources']) if n['sources'] else 'None'}"
        for n in notes
    )

    system = SystemMessage(
        content=(
            "You are a senior technical writer producing a polished, "
            "professional research report in Markdown. Requirements:\n"
            "- Start with a level-1 '# ' title and a 2-3 sentence executive summary.\n"
            "- One level-2 '## ' heading per section, using the section titles provided.\n"
            "- Write in clear, objective prose grounded strictly in the provided findings.\n"
            "- End with a '## Sources' section listing all unique source URLs.\n"
            "- Do not fabricate information beyond what's given."
        )
    )
    human = HumanMessage(
        content=f"Topic: {topic}\n\nResearched sections:\n\n{notes_block}"
    )

    llm = get_writer_llm()
    response = llm.invoke([system, human])
    draft = _extract_text(response.content)

    logger.info("[WRITER] Final report generated (%d characters)", len(draft))
    return {"draft": draft}
