from contextlib import closing
from datetime import datetime, timezone
import json
import logging
import sqlite3
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel, Field, StringConstraints

from database import connect, create_post, get_post_by_request_id, list_posts, to_utc_text


from sessions import check_write, current_account


router = APIRouter(prefix="/posts", tags=["posts"])
logger = logging.getLogger(__name__)


class PostSubmission(BaseModel):
    linkedin_account_id: int = Field(gt=0, le=9_223_372_036_854_775_807, strict=True)
    content: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=3000)]
    scheduled_at: str
    request_id: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=128)]


def parse_scheduled_time(value: str) -> datetime:
    try:
        scheduled_at = datetime.fromisoformat(value)
        if scheduled_at.utcoffset() is None:
            raise ValueError("Missing timezone.")
        return scheduled_at.astimezone(timezone.utc)
    except (ValueError, OverflowError):
        logger.warning("Rejected post submission with an invalid scheduled time.")
        raise HTTPException(
            status_code=422,
            detail="scheduled_at must be an ISO 8601 date and time with a timezone.",
        ) from None


def reuse_existing_post(existing_post, submission: PostSubmission, scheduled_at: datetime):
    if (
        existing_post["linkedin_account_id"] != submission.linkedin_account_id
        or existing_post["content"] != submission.content
        or existing_post["scheduled_at"] != to_utc_text(scheduled_at)
    ):
        logger.warning("Rejected post submission conflicting with post %s.", existing_post["id"])
        raise HTTPException(status_code=409, detail="This request ID is already used by a different submission.")
    logger.info("Reused existing post %s for a duplicate submission.", existing_post["id"])
    return existing_post


def schedule_post(submission: PostSubmission, response: Response):
    scheduled_at = parse_scheduled_time(submission.scheduled_at)
    existing_post = get_post_by_request_id(submission.request_id)
    if existing_post is not None:
        response.status_code = 200
        return reuse_existing_post(existing_post, submission, scheduled_at)

    if scheduled_at <= datetime.now(timezone.utc):
        logger.warning("Rejected post submission with a scheduled time in the past.")
        raise HTTPException(status_code=422, detail="scheduled_at must be in the future.")

    try:
        post_id = create_post(
            submission.linkedin_account_id,
            submission.content,
            scheduled_at,
            submission.request_id,
        )
    except sqlite3.IntegrityError as exc:
        if exc.sqlite_errorcode == sqlite3.SQLITE_CONSTRAINT_FOREIGNKEY:
            logger.warning("Rejected post submission for a missing LinkedIn account.")
            raise HTTPException(status_code=404, detail="LinkedIn account not found.") from None
        if exc.sqlite_errorcode != sqlite3.SQLITE_CONSTRAINT_UNIQUE:
            raise
        # A concurrent submission may have inserted this request ID first.
        existing_post = get_post_by_request_id(submission.request_id)
        if existing_post is None:
            raise
        response.status_code = 200
        return reuse_existing_post(existing_post, submission, scheduled_at)

    logger.info("Scheduled post %s for %s.", post_id, to_utc_text(scheduled_at))
    return get_post_by_request_id(submission.request_id)


def get_posts():
    return list_posts()

@router.post("", status_code=201, dependencies=[Depends(check_write)])
def submit_post(submission: PostSubmission, response: Response, account: int = Depends(current_account)):
    if submission.linkedin_account_id != account:
        raise HTTPException(403, "You can only schedule posts for your connected account.")
    return schedule_post(submission, response)


@router.get("")
def list_account_posts(response: Response, account: int = Depends(current_account)):
    with closing(connect()) as db:
        rows = db.execute("SELECT * FROM posts WHERE linkedin_account_id = ? ORDER BY id DESC",
                          (account,)).fetchall()
        files = db.execute("""
            SELECT a.id, a.post_id, a.name, a.media_type, a.size
            FROM attachments a JOIN posts p ON p.id = a.post_id
            WHERE p.linkedin_account_id = ? ORDER BY a.id
        """, (account,)).fetchall()
    attachments = {}
    for file in files:
        attachments.setdefault(file["post_id"], []).append(dict(file))
    response.headers["Cache-Control"] = "no-store"
    return [
        {**dict(row), "details": json.loads(row["details"]), "attachments": attachments.get(row["id"], [])}
        for row in rows
    ]
