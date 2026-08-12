"""
Graph orchestration for the Multi-Agent Research Crew.

Wires the Planner -> Researcher -> Writer nodes into a linear LangGraph
StateGraph. Linear here is a deliberate choice (each stage depends fully
on the previous one's output) — see README for notes on extending this
to a parallel / conditional topology (e.g. fan-out research per section,
or a critique-and-revise loop on the Writer's draft).
"""

from __future__ import annotations

from langgraph.graph import END, StateGraph

from src.agents import planner_node, researcher_node, writer_node
from src.config import LANGSMITH_PROJECT_NAME, configure_langsmith, get_logger
from src.state import GraphState, ResearchState

logger = get_logger("research_crew.graph")


def build_graph():
    """Construct and compile the LangGraph StateGraph for the research crew."""
    configure_langsmith()

    graph = StateGraph(GraphState)

    graph.add_node("planner", planner_node)
    graph.add_node("researcher", researcher_node)
    graph.add_node("writer", writer_node)

    graph.set_entry_point("planner")
    graph.add_edge("planner", "researcher")
    graph.add_edge("researcher", "writer")
    graph.add_edge("writer", END)

    compiled = graph.compile()
    logger.info(
        "Graph compiled successfully (nodes: planner -> researcher -> writer) "
        "| LangSmith project: %s", LANGSMITH_PROJECT_NAME
    )
    return compiled


def run_research(topic: str) -> ResearchState:
    """
    Entry point for running the full crew on a topic.
    Validates input via the Pydantic ResearchState, runs the compiled
    graph, and returns the final state parsed back into ResearchState.
    """
    logger.info("=== Starting research run for topic: %r ===", topic)

    initial_state = ResearchState(topic=topic).to_graph_state()
    app = build_graph()

    config = {
        "run_name": f"research-crew::{topic[:60]}",
        "tags": ["research-crew", "gemini"],
    }
    final_state: GraphState = app.invoke(initial_state, config=config)

    logger.info("=== Research run complete for topic: %r ===", topic)
    return ResearchState(**final_state)
