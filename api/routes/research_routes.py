"""
Research endpoint.

Running the full Planner -> Researcher -> Writer graph can easily take
30-90+ seconds (multiple Gemini calls + several Tavily searches). Blocking
an HTTP request for that long is fragile (proxy/browser timeouts, no
progress feedback), so this endpoint is job-based:

1. POST /api/threads/{id}/research immediately:
   - saves the user's topic as a "user" message
   - creates a placeholder "assistant" message with status=pending
   - schedules the actual crew run as a FastAPI background task
   - returns both messages right away

2. The frontend polls GET /api/threads/{id}/messages (see threads_routes.py)
   until the assistant message's status flips to "completed" or "failed".

For heavier production workloads, swap `BackgroundTasks` for a real queue
(Celery/RQ/arq) or LangGraph Platform's managed run API — the DB-status
polling contract on the frontend stays the same either way.
"""

from __future__ import annotations

from fastapi import APIRouter, BackgroundTasks, Depends
from sqlalchemy.orm import Session

from api.database import SessionLocal, get_db
from api.deps import get_current_user
from api.models import Message, MessageRole, MessageStatus, Thread, User
from api.routes.threads_routes import _get_owned_thread
from api.schemas import MessageOut, ResearchRequest
from src.config import get_logger
from src.graph import run_research

logger = get_logger("research_crew.api.research_routes")
router = APIRouter(prefix="/api/threads", tags=["research"])


def _run_research_job(thread_id: str, assistant_message_id: str, topic: str) -> None:
    """
    Executed in FastAPI's background threadpool. Opens its own DB session
    since the request-scoped one from the endpoint is already closed by
    the time this runs.
    """
    db = SessionLocal()
    try:
        logger.info("[JOB] Starting research job | thread=%s topic=%r", thread_id, topic)
        result = run_research(topic)

        message = db.get(Message, assistant_message_id)
        if message is None:
            logger.error("[JOB] Assistant message %s vanished before completion", assistant_message_id)
            return

        if result.error:
            message.status = MessageStatus.failed
            message.error = result.error
            logger.error("[JOB] Research job failed | thread=%s error=%s", thread_id, result.error)
        else:
            message.status = MessageStatus.completed
            message.content = result.draft
            logger.info("[JOB] Research job completed | thread=%s (%d chars)",
                        thread_id, len(result.draft))

        db.add(message)
        db.commit()
    except Exception as exc:  # noqa: BLE001
        logger.exception("[JOB] Unhandled error in research job for thread %s", thread_id)
        message = db.get(Message, assistant_message_id)
        if message is not None:
            message.status = MessageStatus.failed
            message.error = str(exc)
            db.add(message)
            db.commit()
    finally:
        db.close()


@router.post("/{thread_id}/research", response_model=list[MessageOut], status_code=202)
def start_research(
    thread_id: str,
    payload: ResearchRequest,
    background_tasks: BackgroundTasks,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    thread = _get_owned_thread(thread_id, user, db)

    user_message = Message(
        thread_id=thread.id,
        role=MessageRole.user,
        status=MessageStatus.completed,
        content=payload.topic,
    )
    assistant_message = Message(
        thread_id=thread.id,
        role=MessageRole.assistant,
        status=MessageStatus.pending,
        content="",
    )
    db.add_all([user_message, assistant_message])

    # Auto-title fresh threads from the first topic asked.
    if thread.title == "New research":
        thread.title = payload.topic[:80]
        db.add(thread)

    db.commit()
    db.refresh(user_message)
    db.refresh(assistant_message)

    logger.info("[RESEARCH] Queued job | thread=%s topic=%r", thread.id, payload.topic)
    background_tasks.add_task(
        _run_research_job, thread.id, assistant_message.id, payload.topic
    )

    return [user_message, assistant_message]
