from contextlib import closing
from datetime import datetime, timezone
import json
from typing import Annotated, Literal
from urllib.parse import urlsplit

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field, StringConstraints

from database import connect, to_utc_text
from posts import parse_scheduled_time
from sessions import check_write, current_account
from uploads import remove_file


router = APIRouter(prefix="/posts", tags=["post management"], dependencies=[Depends(check_write)])


class PostEdit(BaseModel):
    content: str = Field(max_length=3000)
    post_type: Literal["text", "media", "document", "event", "celebration", "job"] = "text"
    action: Literal["draft", "schedule", "now"] = "draft"
    scheduled_at: str | None = None
    details: dict[Annotated[str, StringConstraints(max_length=60)],
                  Annotated[str, StringConstraints(max_length=500)]] = Field(default_factory=dict, max_length=5)


class DraftKey(BaseModel):
    request_id: str = Field(min_length=1, max_length=128)


@router.post("/drafts", status_code=201)
def create_draft(draft: DraftKey, account: int = Depends(current_account)):
    now = to_utc_text(datetime.now(timezone.utc))
    with closing(connect()) as db, db:
        row = db.execute("""
            INSERT INTO posts (linkedin_account_id, content, status, request_id, created_at, updated_at)
            VALUES (?, '', 'draft', ?, ?, ?) ON CONFLICT(request_id) DO NOTHING
        """, (account, draft.request_id, now, now))
        if row.rowcount:
            return {"id": row.lastrowid}
        post = db.execute("SELECT id FROM posts WHERE request_id = ? AND linkedin_account_id = ?",
                          (draft.request_id, account)).fetchone()
        if not post:
            raise HTTPException(409, "That request ID is already in use.")
        return {"id": post["id"]}


def check_files(post_type, files):
    types = [file["media_type"] for file in files]
    images = bool(types) and all(value.startswith("image/") for value in types)
    if post_type == "media" and (images or types == ["video/mp4"]):
        return
    if post_type == "document" and len(types) == 1 and types[0].startswith("application/"):
        return
    if post_type == "text" and not types:
        return
    if post_type in ("event", "celebration", "job") and (not types or images):
        return
    raise HTTPException(422, "Choose images or one video for Media, one document for Document, or optional images for an announcement.")


@router.patch("/{post_id}")
def save_post(post_id: int, edit: PostEdit, account: int = Depends(current_account)):
    content = edit.content.strip()
    for key, value in edit.details.items():
        if key.endswith("link") and value:
            try:
                url = urlsplit(value)
                if url.scheme not in ("https", "http") or not url.hostname:
                    raise ValueError
            except ValueError:
                raise HTTPException(422, "Enter a valid http:// or https:// link.") from None
    details = json.dumps(edit.details)
    now = datetime.now(timezone.utc)
    now_text = to_utc_text(now)
    status = "scheduled"
    when = now_text
    if edit.action == "draft":
        status, when = "draft", None
    elif not content:
        raise HTTPException(422, "Enter some post content.")
    elif edit.action == "schedule":
        date = parse_scheduled_time(edit.scheduled_at or "")
        if date <= now:
            raise HTTPException(422, "Choose a scheduled time in the future.")
        when = to_utc_text(date)

    with closing(connect()) as db, db:
        db.execute("BEGIN IMMEDIATE")
        post = db.execute("SELECT * FROM posts WHERE id = ? AND linkedin_account_id = ?",
                          (post_id, account)).fetchone()
        if not post:
            raise HTTPException(404, "Post not found.")
        if edit.action == "now" and post["status"] in ("scheduled", "processing", "published"):
            if post["scheduled_at"] and post["scheduled_at"] <= (post["updated_at"] or "") and post["content"] == content and post["post_type"] == edit.post_type:
                return {"id": post_id, "status": post["status"]}
        if post["status"] not in ("draft", "scheduled") or post["retry_count"]:
            raise HTTPException(409, "This post is no longer editable.")
        if post["status"] == "scheduled" and status == "draft":
            raise HTTPException(409, "Cancel this schedule to prevent it from publishing.")
        if status == "scheduled":
            files = db.execute("SELECT media_type FROM attachments WHERE post_id = ?", (post_id,)).fetchall()
            check_files(edit.post_type, files)
        db.execute("""
            UPDATE posts SET content = ?, post_type = ?, status = ?, scheduled_at = ?, updated_at = ?, details = ?
            WHERE id = ? AND linkedin_account_id = ?
        """, (content, edit.post_type, status, when, now_text, details, post_id, account))
    return {"id": post_id, "status": status}


@router.post("/{post_id}/cancel")
def cancel_post(post_id: int, account: int = Depends(current_account)):
    with closing(connect()) as db, db:
        row = db.execute("""
            UPDATE posts SET status = 'cancelled', next_retry_at = NULL, updated_at = ?
            WHERE id = ? AND linkedin_account_id = ? AND status = 'scheduled'
        """, (to_utc_text(datetime.now(timezone.utc)), post_id, account))
        if not row.rowcount:
            raise HTTPException(409, "Only a scheduled post can be cancelled.")
    return {"status": "cancelled"}


@router.post("/{post_id}/retry")
def retry_post(post_id: int, account: int = Depends(current_account)):
    now = to_utc_text(datetime.now(timezone.utc))
    with closing(connect()) as db, db:
        row = db.execute("""
            UPDATE posts SET status = 'scheduled', scheduled_at = ?, updated_at = ?,
                retry_count = 0, next_retry_at = NULL, error_message = NULL
            WHERE id = ? AND linkedin_account_id = ? AND status = 'failed'
              AND needs_manual_verification = 0
        """, (now, now, post_id, account))
        if not row.rowcount:
            raise HTTPException(409, "Only a failed post with a confirmed outcome can be retried.")
    return {"status": "scheduled"}


@router.delete("/{post_id}")
def delete_draft(post_id: int, account: int = Depends(current_account)):
    with closing(connect()) as db, db:
        db.execute("BEGIN IMMEDIATE")
        files = db.execute("SELECT path FROM attachments WHERE post_id = ?", (post_id,)).fetchall()
        row = db.execute("DELETE FROM posts WHERE id = ? AND linkedin_account_id = ? AND status = 'draft'",
                         (post_id, account))
        if not row.rowcount:
            raise HTTPException(409, "Only a draft can be deleted.")
    for file in files:
        remove_file(file["path"])
    return {"deleted": True}
