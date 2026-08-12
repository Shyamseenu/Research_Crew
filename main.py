"""
Entry point for the Multi-Agent Research Crew.

Usage:
    python main.py "The impact of quantum computing on modern cryptography"

If no topic is provided as a CLI argument, a default demo topic is used.
"""

from __future__ import annotations

import sys
from pathlib import Path

from src.config import get_logger
from src.graph import run_research

logger = get_logger("research_crew.main")

DEFAULT_TOPIC = "The current state and near-term future of solid-state EV batteries"


def main() -> None:
    topic = " ".join(sys.argv[1:]).strip() or DEFAULT_TOPIC
    logger.info("Launching Research Crew for topic: %r", topic)

    result = run_research(topic)

    if result.error:
        logger.error("Run finished with an error: %s", result.error)

    print("\n" + "=" * 80)
    print("FINAL MARKDOWN REPORT")
    print("=" * 80 + "\n")
    print(result.draft)

    output_path = Path("output_report.md")
    output_path.write_text(result.draft, encoding="utf-8")
    logger.info("Report saved to %s", output_path.resolve())


if __name__ == "__main__":
    main()
