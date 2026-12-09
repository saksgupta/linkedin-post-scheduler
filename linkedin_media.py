from contextlib import closing
import os
from urllib.parse import quote, urlsplit

import requests

from database import connect
from uploads import UPLOAD_DIR


API = "https://api.linkedin.com/rest"


def upload_bytes(url, data, auth=None):
    address = urlsplit(url)
    if address.scheme != "https" or address.hostname not in ("www.linkedin.com", "api.linkedin.com"):
        raise ValueError("Unexpected LinkedIn upload host.")
    headers = {"Content-Type": "application/octet-stream"}
    if auth:
        headers["Authorization"] = auth
    response = requests.put(url, data=data, headers=headers, timeout=45, allow_redirects=False)
    return checked_response(response)


def checked_response(response):
    if 200 <= response.status_code < 300:
        return response
    raise requests.HTTPError("LinkedIn media request failed.", response=response)


def upload_asset(file, kind, owner, headers):
    settings = {"owner": owner}
    if kind == "video":
        settings.update(fileSizeBytes=file["size"], uploadCaptions=False, uploadThumbnail=False)
    url = f"{API}/{kind}s"
    response = checked_response(requests.post(
        url, params={"action": "initializeUpload"}, headers=headers, timeout=15,
        json={"initializeUploadRequest": settings}, allow_redirects=False,
    ))
    info = response.json()["value"]
    urn = info[kind]
    if not urn.startswith(f"urn:li:{kind}:"):
        raise ValueError("Unexpected LinkedIn asset ID.")
    with (UPLOAD_DIR / file["path"]).open("rb") as data:
        if kind == "video":
            parts = []
            for part in info["uploadInstructions"]:
                data.seek(part["firstByte"])
                size = min(part["lastByte"] + 1, file["size"]) - part["firstByte"]
                if size <= 0:
                    raise ValueError("Invalid video upload instruction.")
                reply = upload_bytes(part["uploadUrl"], data.read(size))
                parts.append(reply.headers["ETag"])
            if not parts:
                raise ValueError("Missing video upload instructions.")
            checked_response(requests.post(
                url, params={"action": "finalizeUpload"}, headers=headers, timeout=15, allow_redirects=False,
                json={"finalizeUploadRequest": {"video": urn, "uploadToken": info["uploadToken"],
                                               "uploadedPartIds": parts}},
            ))
        else:
            upload_bytes(info["uploadUrl"], data, headers["Authorization"])
    return urn


def prepare_media(post_id, token, member_id):
    with closing(connect()) as db:
        files = db.execute("SELECT * FROM attachments WHERE post_id = ? ORDER BY id", (post_id,)).fetchall()
    if not files:
        return None, None

    headers = {"Authorization": f"Bearer {token}", "X-Restli-Protocol-Version": "2.0.0",
               "LinkedIn-Version": os.getenv("LINKEDIN_API_VERSION", "202609")}
    media = []
    try:
        for file in files:
            kind = "document"
            if file["media_type"].startswith("image/"):
                kind = "image"
            elif file["media_type"].startswith("video/"):
                kind = "video"
            urn = file["asset_urn"]
            if not urn:
                urn = upload_asset(file, kind, f"urn:li:person:{member_id}", headers)
                with closing(connect()) as db, db:
                    db.execute("UPDATE attachments SET asset_urn = ? WHERE id = ?", (urn, file["id"]))
            if kind != "image":
                address = f"{API}/{kind}s/{quote(urn, safe='')}"
                reply = requests.get(address, headers=headers, timeout=15, allow_redirects=False)
                # Some member grants allow uploads but deny reading asset status.
                if reply.status_code != 403:
                    status = checked_response(reply).json().get("status")
                    if status in ("PROCESSING", "WAITING_UPLOAD"):
                        return None, {"outcome": "media_pending", "error_message": "LinkedIn is processing the attachment."}
                    if status != "AVAILABLE":
                        return None, {"outcome": "media_failed", "error_message": "LinkedIn could not process the attachment."}
            item = {"id": urn}
            if kind == "document":
                item["title"] = file["name"]
            media.append(item)
    except requests.RequestException as error:
        reply = error.response
        if reply is not None and reply.status_code == 429:
            return None, {"outcome": "rate_limited", "retry_after": reply.headers.get("Retry-After"),
                          "error_message": "LinkedIn media upload rate limit reached."}
        if reply is not None and reply.status_code in (401, 403):
            return None, {"outcome": "media_failed",
                          "error_message": "LinkedIn denied media upload. Check permissions or reconnect."}
        if reply is None or reply.status_code >= 500:
            return None, {"outcome": "media_pending", "error_message": "Temporary LinkedIn media upload failure."}
        return None, {"outcome": "media_failed",
                      "error_message": f"LinkedIn media upload failed (HTTP {reply.status_code})."}
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return None, {"outcome": "media_failed", "error_message": "Could not read or upload the attachment."}
    if len(media) == 1:
        return {"media": media[0]}, None
    return {"multiImage": {"images": media}}, None
