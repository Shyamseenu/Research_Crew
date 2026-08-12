"""
Shared graph state for the Multi-Agent Research Crew.

LangGraph passes this object (as a dict, per LangGraph's reducer model)
between every node. We define it as a Pydantic model for validation and
IDE/type-checker support, and use `Graph[...]` with a TypedDict mirror
so LangGraph can apply its built-in state-merging behavior.
"""

from __future__ import annotations

from typing import List, Optional, TypedDict

from pydantic import BaseModel, Field


class ResearchNote(BaseModel):
    """A single researched section: the outline point plus gathered notes."""

    section: str
    query_used: str = ""
    findings: str = ""
    sources: List[str] = Field(default_factory=list)


class ResearchState(BaseModel):
    """
    Pydantic model documenting the shape of state carried through the graph.

    Use this for validation at the entry point (see graph.py:run_research)
    and for type hints elsewhere. LangGraph itself operates on the
    `GraphState` TypedDict below, since StateGraph requires a
    dict-like / TypedDict schema for its reducer mechanics.
    """

    topic: str
    outline: List[str] = Field(default_factory=list)
    notes: List[ResearchNote] = Field(default_factory=list)
    draft: str = ""
    error: Optional[str] = None

    def to_graph_state(self) -> "GraphState":
        return GraphState(
            topic=self.topic,
            outline=self.outline,
            notes=[n.model_dump() for n in self.notes],
            draft=self.draft,
            error=self.error,
        )


class GraphState(TypedDict, total=False):
    """TypedDict mirror of ResearchState, used as LangGraph's schema."""

    topic: str
    outline: List[str]
    notes: List[dict]
    draft: str
    error: Optional[str]
