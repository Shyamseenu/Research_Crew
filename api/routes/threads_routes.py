"""
Thread (chat history) endpoints.

A "thread" is a saved research conversation. Each thread holds an ordered
list of messages (user requests + assistant reports), so users can leave
and come back to see their past research.
"""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from api.database import get_db
from api.deps import get_current_user
from api.models import Message, Thread, User
from api.schemas import MessageOut, ThreadCreate, ThreadOut, ThreadUpdate
from src.config import get_logger

logger = get_logger("research_crew.api.threads_routes")
router = APIRouter(prefix="/api/threads", tags=["threads"])


def _get_owned_thread(thread_id: str, user: User, db: Session) -> Thread:
    thread = db.get(Thread, thread_id)
    if thread is None or thread.user_id != user.id:
        raise HTTPException(status_code=404, detail="Thread not found")
    return thread


@router.get("", response_model=list[ThreadOut])
def list_threads(
    user: User = Depends(get_current_user), db: Session = Depends(get_db)
):
    threads = (
        db.query(Thread)
        .filter(Thread.user_id == user.id)
        .order_by(Thread.updated_at.desc())
        .all()
    )
    return threads


@router.post("", response_model=ThreadOut, status_code=201)
def create_thread(
    payload: ThreadCreate,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    thread = Thread(user_id=user.id, title=payload.title or "New research")
    db.add(thread)
    db.commit()
    db.refresh(thread)
    logger.info("[THREADS] User %s created thread %s", user.username, thread.id)
    return thread


@router.delete("/{thread_id}", status_code=204)
def delete_thread(
    thread_id: str,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    thread = _get_owned_thread(thread_id, user, db)
    db.delete(thread)
    db.commit()
    logger.info("[THREADS] User %s deleted thread %s", user.username, thread_id)


@router.patch("/{thread_id}", response_model=ThreadOut)
def rename_thread(
    thread_id: str,
    payload: ThreadUpdate,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    thread = _get_owned_thread(thread_id, user, db)
    thread.title = payload.title.strip() or thread.title
    db.add(thread)
    db.commit()
    db.refresh(thread)
    logger.info("[THREADS] User %s renamed thread %s to %r", user.username, thread_id, thread.title)
    return thread


@router.get("/{thread_id}/messages", response_model=list[MessageOut])
def get_messages(
    thread_id: str,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    thread = _get_owned_thread(thread_id, user, db)
    return (
        db.query(Message)
        .filter(Message.thread_id == thread.id)
        .order_by(Message.created_at.asc())
        .all()
    )
