from contextlib import closing
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
import logging
import sqlite3

from apscheduler.schedulers.background import BackgroundScheduler
from cryptography.fernet import InvalidToken

from database import connect, to_utc_text
from linkedin_api import publish_post
from linkedin_media import prepare_media
from security import decrypt_access_token


logger = logging.getLogger(__name__)
RETRY_DELAYS = (30, 60, 120)
RETRYABLE_OUTCOMES = ("rate_limited", "connect_timeout", "media_pending")


def claim_due_post(now: datetime):
    due_by = to_utc_text(now)
    with closing(connect()) as connection, connection:
        with closing(connection.execute(
            """
            UPDATE posts
            SET status = 'processing'
            WHERE id = (
                SELECT id FROM posts
                WHERE status = 'scheduled'
                  AND scheduled_at <= ?
                  AND (next_retry_at IS NULL OR next_retry_at <= ?)
                ORDER BY scheduled_at, id
                LIMIT 1
            )
              AND status = 'scheduled'
            RETURNING id, linkedin_account_id, content, retry_count
            """,
            (due_by, due_by),
        )) as cursor:
            return cursor.fetchone()


def publish_claimed_post(post):
    with closing(connect()) as connection:
        account = connection.execute(
            """
            SELECT linkedin_member_id, encrypted_access_token, token_expires_at
            FROM linkedin_accounts
            WHERE id = ?
            """,
            (post["linkedin_account_id"],),
        ).fetchone()

    if account is None:
        return {"outcome": "account_missing", "error_message": "LinkedIn account not found."}

    try:
        expires_at = datetime.fromisoformat(account["token_expires_at"])
        if expires_at.utcoffset() is None:
            raise ValueError("Missing token expiry timezone.")
        if expires_at <= datetime.now(timezone.utc):
            return {"outcome": "token_expired", "error_message": "LinkedIn access token expired. Reconnect the account."}
        access_token = decrypt_access_token(account["encrypted_access_token"])
    except (InvalidToken, RuntimeError, ValueError):
        return {"outcome": "credentials_unavailable", "error_message": "LinkedIn credentials could not be read."}

    member_id = account["linkedin_member_id"]
    media, error = prepare_media(post["id"], access_token, member_id)
    if error:
        return error
    logger.info("Sending post %s to LinkedIn.", post["id"])
    if media:
        return publish_post(access_token, member_id, post["content"], media)
    return publish_post(access_token, member_id, post["content"])


def get_retry_time(now: datetime, delay_seconds: int, retry_after: str | None) -> datetime:
    next_retry = now + timedelta(seconds=delay_seconds)
    if not retry_after:
        return next_retry

    retry_after = retry_after.strip()
    try:
        if retry_after.isascii() and retry_after.isdigit():
            requested_time = now + timedelta(seconds=int(retry_after))
        else:
            requested_time = parsedate_to_datetime(retry_after)
            if requested_time.tzinfo is None:
                requested_time = requested_time.replace(tzinfo=timezone.utc)
            requested_time = requested_time.astimezone(timezone.utc)
    except (ValueError, TypeError):
        return next_retry
    except OverflowError:
        return datetime.max.replace(tzinfo=timezone.utc)

    return max(next_retry, requested_time)


def finish_post(post, result):
    post_id = post["id"]
    retry_count = post["retry_count"]
    linkedin_post_id = None
    error_message = result.get("error_message")
    next_retry_at = None
    outcome = result["outcome"]
    status_code = result.get("status_code")
    needs_manual_verification = (
        outcome in ("network_error", "server_error")
        or status_code == 408
        or (outcome == "unexpected_response" and status_code is not None and 200 <= status_code < 300)
    )

    if outcome == "published":
        status = "published"
        linkedin_post_id = result.get("linkedin_post_id")
        if not linkedin_post_id:
            linkedin_post_id = None
            needs_manual_verification = True
            logger.warning("LinkedIn confirmed post %s without returning a post ID.", post_id)
    elif outcome in RETRYABLE_OUTCOMES and retry_count < len(RETRY_DELAYS):
        status = "scheduled"
        next_retry = get_retry_time(
            datetime.now(timezone.utc), RETRY_DELAYS[retry_count], result.get("retry_after")
        )
        next_retry_at = to_utc_text(next_retry)
        retry_count += 1
    else:
        status = "failed"

    with closing(connect()) as connection, connection:
        cursor = connection.execute(
            """
            UPDATE posts
            SET status = ?, linkedin_post_id = ?, error_message = ?,
                retry_count = ?, next_retry_at = ?, needs_manual_verification = ?, updated_at = ?
            WHERE id = ? AND status = 'processing'
            """,
            (
                status, linkedin_post_id, error_message, retry_count,
                next_retry_at, needs_manual_verification,
                to_utc_text(datetime.now(timezone.utc)), post_id,
            ),
        )
        updated = cursor.rowcount == 1

    if not updated:
        logger.warning("Post %s was no longer processing when the result arrived.", post_id)
    elif next_retry_at is not None:
        logger.info("Post %s retry %s scheduled for %s.", post_id, retry_count, next_retry_at)
    elif status == "published":
        logger.info("Published post %s.", post_id)
    else:
        logger.warning(
            "Post %s failed (outcome=%s, HTTP status=%s, manual verification=%s).",
            post_id, outcome, status_code, needs_manual_verification,
        )


def process_due_posts():
    now = datetime.now(timezone.utc)
    while True:
        try:
            post = claim_due_post(now)
        except sqlite3.Error:
            logger.error("Could not claim due posts because of a database error.")
            return

        if post is None:
            return

        post_id = post["id"]
        logger.info("Processing post %s (attempt %s).", post_id, post["retry_count"] + 1)
        try:
            result = publish_claimed_post(post)
        except sqlite3.Error:
            # The account query failed before any request was sent to LinkedIn.
            logger.error("Could not load credentials for post %s because of a database error.", post_id)
            try:
                with closing(connect()) as connection, connection:
                    connection.execute(
                        "UPDATE posts SET status = 'scheduled' WHERE id = ? AND status = 'processing'",
                        (post_id,),
                    )
            except sqlite3.Error:
                logger.error("Could not release post %s. It may remain processing.", post_id)
            return

        try:
            finish_post(post, result)
        except sqlite3.Error:
            logger.error(
                "Could not save the result for post %s (outcome=%s). Review the post before resubmitting.",
                post_id, result["outcome"],
            )
            return


def start_scheduler():
    scheduler = BackgroundScheduler(timezone=timezone.utc)
    scheduler.add_job(
        process_due_posts,
        "interval",
        seconds=10,
        id="process_due_posts",
        max_instances=1,
        coalesce=True,
    )
    scheduler.start()
    return scheduler
