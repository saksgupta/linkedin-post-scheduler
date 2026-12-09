from datetime import datetime, timedelta, timezone
import logging
import os
import secrets
import sqlite3
from urllib.parse import urlencode, urlsplit

import requests
from dotenv import dotenv_values
from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import JSONResponse, RedirectResponse

from database import list_linkedin_accounts, save_linkedin_account
from security import ENV_PATH, encrypt_access_token
from sessions import current_account, sign_out, start_session


router = APIRouter(prefix="/auth/linkedin")
logger = logging.getLogger(__name__)

AUTHORIZATION_URL = "https://www.linkedin.com/oauth/v2/authorization"
TOKEN_URL = "https://www.linkedin.com/oauth/v2/accessToken"
USERINFO_URL = "https://api.linkedin.com/v2/userinfo"
CALLBACK_PATH = "/auth/linkedin/callback"
STATE_COOKIE = "linkedin_oauth_state"


def get_oauth_settings():
    keys = ("LINKEDIN_CLIENT_ID", "LINKEDIN_CLIENT_SECRET", "LINKEDIN_REDIRECT_URI")
    file_settings = dotenv_values(ENV_PATH, interpolate=False)
    settings = {key: os.getenv(key) or file_settings.get(key) for key in keys}
    missing = [key for key in keys if not settings[key]]
    if missing:
        raise HTTPException(
            status_code=503, detail=f"Missing LinkedIn OAuth settings: {', '.join(missing)}."
        )

    client_id, client_secret, redirect_uri = (settings[key] for key in keys)
    try:
        redirect = urlsplit(redirect_uri)
    except ValueError:
        raise HTTPException(status_code=503, detail="Invalid LinkedIn OAuth redirect URI.") from None
    local_http = redirect.scheme == "http" and redirect.hostname in ("localhost", "127.0.0.1")
    if (
        not redirect.hostname
        or (redirect.scheme != "https" and not local_http)
        or redirect.path != CALLBACK_PATH
        or redirect.query
        or redirect.fragment
    ):
        raise HTTPException(status_code=503, detail="Invalid LinkedIn OAuth redirect URI.")

    return client_id, client_secret, redirect_uri


def exchange_code(code, client_id, client_secret, redirect_uri):
    response = requests.post(
        TOKEN_URL,
        data={
            "grant_type": "authorization_code",
            "code": code,
            "client_id": client_id,
            "client_secret": client_secret,
            "redirect_uri": redirect_uri,
        },
        timeout=10,
        allow_redirects=False,
    )
    if response.status_code != 200:
        raise ValueError("LinkedIn rejected the token request.")

    token_data = response.json()
    access_token = token_data.get("access_token") if isinstance(token_data, dict) else None
    if not isinstance(access_token, str) or not access_token:
        raise ValueError("LinkedIn returned an invalid access token.")
    expires_in = token_data.get("expires_in")
    if type(expires_in) is not int or expires_in <= 0:
        raise ValueError("LinkedIn returned an invalid token lifetime.")
    expires_at = datetime.now(timezone.utc) + timedelta(seconds=expires_in)
    return access_token, expires_at


def fetch_member(access_token):
    response = requests.get(
        USERINFO_URL,
        headers={"Authorization": f"Bearer {access_token}"},
        timeout=10,
        allow_redirects=False,
    )
    if response.status_code != 200:
        raise ValueError("LinkedIn rejected the member request.")

    profile = response.json()
    member_id = profile.get("sub") if isinstance(profile, dict) else None
    if not isinstance(member_id, str) or not member_id.strip():
        raise ValueError("LinkedIn returned an invalid member ID.")
    return {"linkedin_member_id": member_id}


@router.get("/accounts")
def get_linkedin_accounts(account_id: int = Depends(current_account)):
    return list_linkedin_accounts(account_id)


router.post("/logout")(sign_out)


@router.get("/login")
def linkedin_login(dashboard: bool = False):
    try:
        client_id, _, redirect_uri = get_oauth_settings()
    except HTTPException:
        if dashboard:
            return RedirectResponse("/dashboard?linkedin=setup", status_code=303)
        raise
    state = secrets.token_urlsafe(32)
    if dashboard:
        state += ".dashboard"
    query = urlencode({
        "response_type": "code",
        "client_id": client_id,
        "redirect_uri": redirect_uri,
        "scope": "openid profile w_member_social",
        "state": state,
    })

    response = RedirectResponse(f"{AUTHORIZATION_URL}?{query}", status_code=302)
    response.headers["Cache-Control"] = "no-store"
    response.set_cookie(
        STATE_COOKIE,
        state,
        max_age=600,
        path=CALLBACK_PATH,
        httponly=True,
        secure=redirect_uri.startswith("https://"),
        samesite="lax",
    )
    return response


@router.get("/callback")
def linkedin_callback(request: Request, state: str = "", code: str = "", error: str = ""):
    expected_state = request.cookies.get(STATE_COOKIE, "")
    if (
        not state
        or not expected_state
        or not secrets.compare_digest(state.encode(), expected_state.encode())
    ):
        return JSONResponse(
            {"detail": "Invalid or expired LinkedIn OAuth state. Start again from the login route."},
            status_code=401,
            headers={"Cache-Control": "no-store", "Referrer-Policy": "no-referrer"},
        )

    status_code = 200
    account_id = None
    if error or not code:
        result = {"detail": "LinkedIn authorization was declined or incomplete."}
        status_code = 400
    else:
        try:
            client_id, client_secret, redirect_uri = get_oauth_settings()
            access_token, expires_at = exchange_code(code, client_id, client_secret, redirect_uri)
            result = fetch_member(access_token)
            encrypted_token = encrypt_access_token(access_token)
            account_id = save_linkedin_account(result["linkedin_member_id"], encrypted_token, expires_at)
        except HTTPException as exc:
            result = {"detail": exc.detail}
            status_code = exc.status_code
        except (requests.RequestException, ValueError, OverflowError):
            logger.warning("LinkedIn OAuth token or member request failed.")
            result = {"detail": "Could not complete LinkedIn authorization. Start again from the login route."}
            status_code = 502
        except (RuntimeError, sqlite3.Error):
            logger.error("Could not store the LinkedIn account credentials.")
            result = {"detail": "Could not save the LinkedIn account."}
            status_code = 500

    headers = {"Cache-Control": "no-store", "Referrer-Policy": "no-referrer"}
    if state.endswith(".dashboard"):
        connection_status = "connected" if status_code == 200 else "failed"
        response = RedirectResponse(
            f"/dashboard?linkedin={connection_status}", status_code=303, headers=headers
        )
    else:
        response = JSONResponse(result, status_code=status_code, headers=headers)
    if account_id is not None:
        start_session(request, response, account_id)
    response.delete_cookie(STATE_COOKIE, path=CALLBACK_PATH)
    return response
