import asyncio
from contextlib import closing
from datetime import datetime, timedelta, timezone
from io import BytesIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import Mock, patch
from zipfile import ZipFile

from fastapi import HTTPException, UploadFile

import database
import linkedin_media
from main import app
import manage_posts
import scheduler
import security
from sessions import COOKIE, token_hash
import uploads
from cryptography.fernet import Fernet


class TestUpgrade(TestCase):
    def setUp(self):
        folder = Path(self.enterContext(TemporaryDirectory()))
        self.enterContext(patch.object(database, "DATABASE_PATH", folder / "test.db"))
        self.enterContext(patch.object(uploads, "UPLOAD_DIR", folder / "uploads"))
        self.enterContext(patch.object(linkedin_media, "UPLOAD_DIR", folder / "uploads"))
        self.enterContext(patch.object(security, "ENV_PATH", folder / ".env"))
        security.ENV_PATH.write_bytes(b"TOKEN_ENCRYPTION_KEY=" + Fernet.generate_key())
        database.initialize_database()
        self.expiry = datetime.now(timezone.utc) + timedelta(days=1)
        encrypted = security.encrypt_access_token("fake")
        self.owner = database.save_linkedin_account("owner", encrypted, self.expiry)
        self.other = database.save_linkedin_account("other", encrypted, self.expiry)
        with closing(database.connect()) as db, db:
            for token, account in (("owner-cookie", self.owner), ("other-cookie", self.other)):
                db.execute("INSERT INTO sessions VALUES (?, ?, ?)",
                           (token_hash(token), account, database.to_utc_text(self.expiry)))

    def call(self, path, method="GET", data=None, token="owner-cookie", write=True):
        async def request():
            content = json.dumps(data).encode()
            headers = [(b"content-type", b"application/json")]
            if token:
                headers.append((b"cookie", f"{COOKIE}={token}".encode()))
            if write:
                headers.append((b"x-scheduler-request", b"1"))
            sent = []
            first = True

            async def receive():
                nonlocal first
                if first:
                    first = False
                    return {"type": "http.request", "body": content, "more_body": False}
                await asyncio.Event().wait()

            async def send(message):
                sent.append(message)

            await app({"type": "http", "asgi": {"spec_version": "2.4"}, "method": method,
                       "path": path, "root_path": "", "scheme": "http", "query_string": b"",
                       "headers": headers}, receive, send)
            body = b"".join(message.get("body", b"") for message in sent)
            return sent[0]["status"], body

        return asyncio.run(asyncio.wait_for(request(), timeout=5))

    def test_dashboard_and_owner_only_posts(self):
        status, body = self.call("/dashboard", token=None)
        self.assertEqual(status, 200)
        self.assertIn(b"Manage posts", body)
        self.assertEqual(self.call("/posts", token=None)[0], 401)
        key = {"request_id": "draft-1"}
        self.assertEqual(self.call("/posts/drafts", "POST", key, write=False)[0], 403)
        status, body = self.call("/posts/drafts", "POST", key)
        self.assertEqual(status, 201)
        post_id = json.loads(body)["id"]
        self.assertEqual(json.loads(self.call("/posts/drafts", "POST", key)[1])["id"], post_id)
        self.assertEqual(json.loads(self.call("/posts", token="other-cookie")[1]), [])
        self.assertEqual(self.call(f"/posts/{post_id}", "PATCH", {"content": "Changed"}, token="other-cookie")[0], 404)
        payload = {"content": "Announcement", "post_type": "event", "action": "schedule",
                   "details": {"Event link": "https://example.com/event"}, "scheduled_at": self.expiry.isoformat()}
        self.assertEqual(self.call(f"/posts/{post_id}", "PATCH", payload)[0], 200)
        saved = json.loads(self.call("/posts")[1])[0]
        self.assertEqual(saved["details"], payload["details"])
        self.assertEqual(self.call(f"/posts/{post_id}/cancel", "POST")[0], 200)
        self.assertIsNone(scheduler.claim_due_post(self.expiry + timedelta(hours=1)))

    def test_attachment_is_private_and_worker_stores_asset_and_post_ids(self):
        post = manage_posts.create_draft(manage_posts.DraftKey(request_id="media"), self.owner)
        with self.assertRaises(HTTPException) as error:
            uploads.upload_file(post["id"], UploadFile(BytesIO(b"fake"), filename="bad.png"), self.owner)
        self.assertEqual(error.exception.status_code, 415)
        file = uploads.upload_file(
            post["id"], UploadFile(BytesIO(bytes.fromhex("89504e470d0a1a0a") + b"fixture"), filename="image.png"),
            self.owner,
        )
        self.assertEqual(self.call(f"/attachments/{file['id']}", token="other-cookie")[0], 404)
        self.assertEqual(self.call(f"/attachments/{file['id']}")[0], 200)
        edit = manage_posts.PostEdit(content="With media", post_type="media", action="now")
        manage_posts.save_post(post["id"], edit, self.owner)
        manage_posts.save_post(post["id"], edit, self.owner)
        init = Mock(status_code=200)
        init.json.return_value = {"value": {"image": "urn:li:image:123",
                                            "uploadUrl": "https://www.linkedin.com/dms-uploads/test"}}
        published = Mock(status_code=201, headers={"x-restli-id": "urn:li:share:456"})
        with patch("linkedin_media.requests.post", side_effect=[init, published]) as send, \
             patch("linkedin_media.requests.put", return_value=Mock(status_code=201)):
            scheduler.process_due_posts()
            scheduler.process_due_posts()
        self.assertEqual(send.call_count, 2)
        self.assertEqual(send.call_args.kwargs["json"]["content"], {"media": {"id": "urn:li:image:123"}})
        with closing(database.connect()) as db:
            row = db.execute("SELECT asset_urn FROM attachments WHERE id = ?", (file["id"],)).fetchone()
        self.assertEqual(row["asset_urn"], "urn:li:image:123")
        self.assertEqual(database.get_post_by_request_id("media")["linkedin_post_id"], "urn:li:share:456")


    def test_video_upload_finalizes_parts_and_waits_for_asset(self):
        post = manage_posts.create_draft(manage_posts.DraftKey(request_id="video"), self.owner)
        data = b"0000ftypvideo"
        uploads.upload_file(post["id"], UploadFile(BytesIO(data), filename="clip.mp4"), self.owner)
        manage_posts.save_post(post["id"], manage_posts.PostEdit(content="Video", post_type="media", action="now"), self.owner)
        init = Mock(status_code=200)
        init.json.return_value = {"value": {
            "video": "urn:li:video:123", "uploadToken": "test",
            "uploadInstructions": [
                {"firstByte": 0, "lastByte": 4, "uploadUrl": "https://www.linkedin.com/dms-uploads/1"},
                {"firstByte": 5, "lastByte": len(data) - 1, "uploadUrl": "https://www.linkedin.com/dms-uploads/2"},
            ],
        }}
        status = Mock(status_code=200)
        status.json.return_value = {"status": "PROCESSING"}
        with patch("linkedin_media.requests.post", side_effect=[init, Mock(status_code=200)]) as send, \
             patch("linkedin_media.requests.put", side_effect=[
                 Mock(status_code=200, headers={"ETag": "part-1"}),
                 Mock(status_code=200, headers={"ETag": "part-2"}),
             ]) as put, patch("linkedin_media.requests.get", return_value=status):
            scheduler.process_due_posts()
        self.assertEqual(send.call_count, 2)
        self.assertEqual(send.call_args.kwargs["json"]["finalizeUploadRequest"]["uploadedPartIds"], ["part-1", "part-2"])
        self.assertEqual(b"".join(call.kwargs["data"] for call in put.call_args_list), data)
        row = database.get_post_by_request_id("video")
        self.assertEqual(row["status"], "scheduled")
        self.assertEqual(row["retry_count"], 1)
        self.assertIsNone(row["linkedin_post_id"])

    def test_document_is_attached_by_urn(self):
        post = manage_posts.create_draft(manage_posts.DraftKey(request_id="pdf"), self.owner)
        uploads.upload_file(post["id"], UploadFile(BytesIO(b"%PDF-1.7 fixture"), filename="guide.pdf"), self.owner)
        manage_posts.save_post(post["id"], manage_posts.PostEdit(content="Guide", post_type="document", action="now"), self.owner)
        init = Mock(status_code=200)
        init.json.return_value = {"value": {"document": "urn:li:document:123",
                                            "uploadUrl": "https://www.linkedin.com/dms-uploads/doc"}}
        status = Mock(status_code=200)
        status.json.return_value = {"status": "AVAILABLE"}
        published = Mock(status_code=201, headers={"x-restli-id": "urn:li:share:321"})
        with patch("linkedin_media.requests.post", side_effect=[init, published]) as send, \
             patch("linkedin_media.requests.put", return_value=Mock(status_code=201)), \
             patch("linkedin_media.requests.get", return_value=status):
            scheduler.process_due_posts()
        self.assertEqual(send.call_args.kwargs["json"]["content"],
                         {"media": {"id": "urn:li:document:123", "title": "guide.pdf"}})
        self.assertEqual(database.get_post_by_request_id("pdf")["status"], "published")


    def test_office_preview_checks_ownership(self):
        post = manage_posts.create_draft(manage_posts.DraftKey(request_id="office"), self.owner)
        data = BytesIO()
        with ZipFile(data, "w") as archive:
            archive.writestr("[Content_Types].xml", "<Types/>")
            archive.writestr("word/document.xml", '<w:document xmlns:w="test"><w:t>Preview text</w:t></w:document>')
        data.seek(0)
        file = uploads.upload_file(post["id"], UploadFile(data, filename="test.docx"), self.owner)
        path = f"/attachments/{file['id']}/preview"
        self.assertEqual(self.call(path, token="other-cookie")[0], 404)
        status, body = self.call(path)
        self.assertEqual(status, 200)
        self.assertEqual(json.loads(body), {"text": "Preview text"})

    def test_migration_preserves_legacy_pending_post(self):
        with closing(database.connect()) as db, db:
            db.execute("DROP TABLE attachments")
            db.execute("DROP TABLE posts")
            db.execute("""
                CREATE TABLE posts (
                    id INTEGER PRIMARY KEY, linkedin_account_id INTEGER NOT NULL REFERENCES linkedin_accounts(id),
                    content TEXT NOT NULL, scheduled_at TEXT NOT NULL,
                    status TEXT CHECK (status IN ('scheduled', 'processing', 'published', 'failed')),
                    retry_count INTEGER DEFAULT 0, next_retry_at TEXT, error_message TEXT, request_id TEXT UNIQUE,
                    linkedin_post_id TEXT, needs_manual_verification INTEGER DEFAULT 0
                )
            """)
            db.execute("INSERT INTO posts (id, linkedin_account_id, content, scheduled_at, status, request_id) VALUES (9, ?, 'old', ?, 'scheduled', 'old')",
                       (self.owner, database.to_utc_text(self.expiry)))
        database.initialize_database()
        database.initialize_database()
        row = database.get_post_by_request_id("old")
        self.assertEqual((row["id"], row["status"], row["post_type"]), (9, "scheduled", "text"))
        self.assertEqual(scheduler.claim_due_post(self.expiry)["id"], 9)
