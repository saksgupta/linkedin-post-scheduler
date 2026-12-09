import os

import requests


POSTS_URL = "https://api.linkedin.com/rest/posts"


def publish_post(access_token: str, linkedin_member_id: str, content: str, media: dict | None = None) -> dict:
    headers = {
        "Authorization": f"Bearer {access_token}",
        "LinkedIn-Version": os.getenv("LINKEDIN_API_VERSION", "202609"),
        "X-Restli-Protocol-Version": "2.0.0",
    }
    payload = {
        "author": f"urn:li:person:{linkedin_member_id}",
        "commentary": content,
        "visibility": "PUBLIC",
        "distribution": {
            "feedDistribution": "MAIN_FEED",
            "targetEntities": [],
            "thirdPartyDistributionChannels": [],
        },
        "lifecycleState": "PUBLISHED",
        "isReshareDisabledByAuthor": False,
    }

    if media:
        payload["content"] = media

    result = {
        "outcome": None,
        "status_code": None,
        "linkedin_post_id": None,
        "retry_after": None,
        "error_message": None,
    }

    try:
        response = requests.post(
            POSTS_URL, headers=headers, json=payload, timeout=10, allow_redirects=False
        )
    except requests.exceptions.ConnectTimeout:
        result["outcome"] = "connect_timeout"
        result["error_message"] = "Could not establish a connection to LinkedIn in time."
        return result
    except requests.RequestException:
        result["outcome"] = "network_error"
        result["error_message"] = "The LinkedIn request did not return a usable response. Publishing is unconfirmed."
        return result

    status_code = response.status_code
    result["status_code"] = status_code

    if status_code == 201:
        result["outcome"] = "published"
        result["linkedin_post_id"] = response.headers.get("x-restli-id")
    elif status_code == 429:
        result["outcome"] = "rate_limited"
        result["retry_after"] = response.headers.get("Retry-After")
        result["error_message"] = "LinkedIn rate limit reached."
    elif status_code == 401:
        result["outcome"] = "authentication_failed"
        result["error_message"] = "LinkedIn did not accept the access token."
    elif status_code == 403:
        result["outcome"] = "permission_denied"
        result["error_message"] = "LinkedIn denied permission to publish for this member."
    elif 500 <= status_code < 600:
        result["outcome"] = "server_error"
        result["error_message"] = "LinkedIn returned a server error. Publishing is unconfirmed."
    else:
        result["outcome"] = "unexpected_response"
        result["error_message"] = f"LinkedIn returned unexpected HTTP status {status_code}."

    return result
