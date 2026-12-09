from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from email.utils import format_datetime
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Barrier
from unittest import TestCase
from unittest.mock import Mock, patch

import requests
from cryptography.fernet import Fernet
from fastapi import HTTPException, Response
from requests.structures import CaseInsensitiveDict

import database
import posts
import scheduler
import security


class TestScheduler(TestCase):
    def setUp(self):
        directory = Path(self.enterContext(TemporaryDirectory()))
        self.enterContext(patch.object(database, "DATABASE_PATH", directory / "test.db"))
        self.enterContext(patch.object(security, "ENV_PATH", directory / ".env"))
        security.ENV_PATH.write_bytes(b"TOKEN_ENCRYPTION_KEY=" + Fernet.generate_key())
        self.linkedin_request = self.enterContext(patch("linkedin_api.requests.post"))
        self.now = datetime(2030, 1, 1, 12, tzinfo=timezone.utc)
        self.clock = self.enterContext(patch("scheduler.datetime", wraps=datetime))
        self.clock.now.side_effect = lambda _timezone: self.now
        self.enterContext(patch.object(posts, "datetime", self.clock))

        database.initialize_database()
        self.account_id = database.save_linkedin_account(
            "test-member", security.encrypt_access_token("fake-token"), self.now + timedelta(days=1)
        )

    def create_due_post(self, request_id="due"):
        return database.create_post(self.account_id, "A test post", self.now, request_id)

    def linkedin_response(self, status_code, headers=None):
        self.linkedin_request.return_value = Mock(
            status_code=status_code, headers=CaseInsensitiveDict(headers or {})
        )

    def submission(self, scheduled_at=None):
        if scheduled_at is None:
            scheduled_at = (self.now + timedelta(minutes=5)).isoformat()
        return posts.PostSubmission(
            linkedin_account_id=self.account_id,
            content="A scheduled post",
            scheduled_at=scheduled_at,
            request_id="submission-1",
        )

    def test_successful_publish_stores_linkedin_post_id(self):
        self.create_due_post()
        self.linkedin_response(201, {"x-restli-id": "urn:li:share:123"})

        scheduler.process_due_posts()
        scheduler.process_due_posts()

        post = database.get_post_by_request_id("due")
        self.assertEqual(post["status"], "published")
        self.assertEqual(post["linkedin_post_id"], "urn:li:share:123")
        self.assertEqual(post["needs_manual_verification"], 0)
        self.linkedin_request.assert_called_once()
        request_options = self.linkedin_request.call_args.kwargs
        self.assertEqual(request_options["timeout"], 10)
        self.assertEqual(request_options["json"]["author"], "urn:li:person:test-member")

    def test_rate_limit_respects_retry_after_then_publishes(self):
        for request_id, header in (
            ("seconds", "90"),
            ("http-date", format_datetime(self.now + timedelta(seconds=90), usegmt=True)),
        ):
            with self.subTest(retry_after=header):
                self.now = datetime(2030, 1, 1, 12, tzinfo=timezone.utc)
                self.create_due_post(request_id)
                self.linkedin_request.reset_mock()
                self.linkedin_response(429, {"Retry-After": header})
                scheduler.process_due_posts()

                post = database.get_post_by_request_id(request_id)
                due = self.now + timedelta(seconds=90)
                self.assertEqual(post["status"], "scheduled")
                self.assertEqual(post["retry_count"], 1)
                self.assertEqual(post["next_retry_at"], database.to_utc_text(due))
                self.assertTrue(post["error_message"])

                self.now = due - timedelta(seconds=1)
                scheduler.process_due_posts()
                self.linkedin_request.assert_called_once()

                self.now = due
                self.linkedin_response(201, {"x-restli-id": "urn:li:share:456"})
                scheduler.process_due_posts()
                post = database.get_post_by_request_id(request_id)
                self.assertEqual(post["status"], "published")
                self.assertEqual(post["retry_count"], 1)
                self.assertIsNone(post["next_retry_at"])
                self.assertIsNone(post["error_message"])

    def test_retries_end_after_three_increasing_delays(self):
        self.create_due_post()
        self.linkedin_request.side_effect = requests.exceptions.ConnectTimeout

        for count, delay in enumerate((30, 60, 120), start=1):
            scheduler.process_due_posts()
            post = database.get_post_by_request_id("due")
            self.now += timedelta(seconds=delay)
            self.assertEqual(post["status"], "scheduled")
            self.assertEqual(post["retry_count"], count)
            self.assertEqual(post["next_retry_at"], database.to_utc_text(self.now))

        scheduler.process_due_posts()
        scheduler.process_due_posts()
        post = database.get_post_by_request_id("due")
        self.assertEqual(self.linkedin_request.call_count, 4)
        self.assertEqual(post["status"], "failed")
        self.assertEqual(post["retry_count"], 3)
        self.assertIsNone(post["next_retry_at"])
        self.assertEqual(post["needs_manual_verification"], 0)

    def test_duplicate_request_reuses_the_post_and_rejects_changed_content(self):
        submission = self.submission()
        created_response = Response(status_code=201)
        created = posts.schedule_post(submission, created_response)
        replay_response = Response(status_code=201)
        replay = posts.schedule_post(submission, replay_response)

        self.assertEqual(created_response.status_code, 201)
        self.assertEqual(replay_response.status_code, 200)
        self.assertEqual(created["id"], replay["id"])
        self.assertEqual(len(database.list_posts()), 1)

        with self.assertRaises(HTTPException) as error:
            posts.schedule_post(submission.model_copy(update={"content": "Changed"}), Response())
        self.assertEqual(error.exception.status_code, 409)

    def test_two_workers_cannot_claim_the_same_post(self):
        post_id = self.create_due_post()
        barrier = Barrier(2, timeout=5)

        def claim():
            barrier.wait()
            return scheduler.claim_due_post(self.now)

        with ThreadPoolExecutor(max_workers=2) as executor:
            first = executor.submit(claim)
            second = executor.submit(claim)
            claims = [first.result(), second.result()]

        self.assertEqual([claim["id"] for claim in claims if claim is not None], [post_id])
        self.assertEqual(database.get_post_by_request_id("due")["status"], "processing")

    def test_invalid_dates_are_rejected_before_insert(self):
        dates = ("tomorrow", "2030-01-01T13:00:00", "2000-01-01T12:00:00+00:00")
        for value in dates:
            with self.subTest(scheduled_at=value):
                with self.assertRaises(HTTPException) as error:
                    posts.schedule_post(self.submission(value), Response())
                self.assertEqual(error.exception.status_code, 422)
        self.assertEqual(database.list_posts(), [])

    def test_uncertain_responses_require_manual_verification(self):
        for status_code in (None, 408, 503, 202):
            with self.subTest(status_code=status_code):
                request_id = f"uncertain-{status_code}"
                self.create_due_post(request_id)
                self.linkedin_request.reset_mock()
                if status_code is None:
                    self.linkedin_request.side_effect = requests.exceptions.ReadTimeout
                else:
                    self.linkedin_request.side_effect = None
                    self.linkedin_response(status_code)

                scheduler.process_due_posts()
                scheduler.process_due_posts()

                post = database.get_post_by_request_id(request_id)
                self.assertEqual(post["status"], "failed")
                self.assertEqual(post["needs_manual_verification"], 1)
                self.assertEqual(post["retry_count"], 0)
                self.assertIsNone(post["next_retry_at"])
                self.linkedin_request.assert_called_once()

    def test_confirmed_publish_without_post_id_requires_verification(self):
        self.create_due_post()
        self.linkedin_response(201)

        scheduler.process_due_posts()

        post = database.get_post_by_request_id("due")
        self.assertEqual(post["status"], "published")
        self.assertIsNone(post["linkedin_post_id"])
        self.assertEqual(post["needs_manual_verification"], 1)
