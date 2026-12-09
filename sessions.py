from contextlib import closing
from datetime import datetime, timedelta, timezone
import hashlib
import secrets

from fastapi import HTTPException, Request, Response

from database import connect, to_utc_text


COOKIE = "scheduler_session"


def token_hash(token):
    return hashlib.sha256(token.encode()).hexdigest()


def start_session(request, response, account_id):
    token = secrets.token_urlsafe(32)
    now = datetime.now(timezone.utc)
    with closing(connect()) as db, db:
        db.execute("DELETE FROM sessions WHERE expires_at <= ? OR token_hash = ?",
                   (to_utc_text(now), token_hash(request.cookies.get(COOKIE, ""))))
        db.execute("INSERT INTO sessions VALUES (?, ?, ?)",
                   (token_hash(token), account_id, to_utc_text(now + timedelta(days=7))))
    response.set_cookie(COOKIE, token, max_age=604800, httponly=True,
                        secure=request.url.scheme == "https", samesite="lax")


def current_account(request: Request):
    token = request.cookies.get(COOKIE)
    if token:
        with closing(connect()) as db:
            row = db.execute("SELECT account_id FROM sessions WHERE token_hash = ? AND expires_at > ?",
                             (token_hash(token), to_utc_text(datetime.now(timezone.utc)))).fetchone()
        if row:
            return row["account_id"]
    raise HTTPException(401, "Connect LinkedIn to continue.")


def check_write(request: Request):
    if request.headers.get("X-Scheduler-Request") != "1":
        raise HTTPException(403, "Missing scheduler request header.")


def sign_out(request: Request, response: Response):
    check_write(request)
    with closing(connect()) as db, db:
        db.execute("DELETE FROM sessions WHERE token_hash = ?", (token_hash(request.cookies.get(COOKIE, "")),))
    response.delete_cookie(COOKIE)
    return {"signed_out": True}
