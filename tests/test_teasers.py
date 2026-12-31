import os
from contextlib import nullcontext
from collections import OrderedDict
import tempfile
import unittest
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.database import Base, get_db
from app.main import app
from app.portal_models import PortalProject, PortalUser, PortalMessage, PortalUpdate, PortalAttachment, ProjectBooking, PortalSession
from app.account_models import AccountToken
from app.portal_security import hash_password
from app.teaser_models import TeaserChunk, TeaserDriveSource, TeaserReview
from app.media_chunks import CHUNK_SIZE, add_chunk


class TeaserTests(unittest.TestCase):
    def setUp(self):
        self.attempts = patch("app.portal_api._attempts", OrderedDict())
        self.attempts.start()
        self.engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
        Base.metadata.create_all(self.engine)
        self.sessions = sessionmaker(bind=self.engine)
        with self.sessions() as db:
            db.add_all([PortalUser(id="a", name="A", email="a@example.com", password_hash=hash_password("password-123456")),
                        PortalUser(id="b", name="B", email="b@example.com", password_hash=hash_password("password-123456"))])
            db.flush()
            db.add_all([PortalProject(id="pa", user_id="a", name="Film", service="videography", status="Planning",
                                      target=date(2027, 1, 1), milestone="Brief"),
                        PortalProject(id="pb", user_id="b", name="Other", service="videography", status="Planning",
                                      target=date(2027, 1, 1), milestone="Brief")])
            db.commit()
        def db_override():
            with self.sessions() as db:
                yield db
        app.dependency_overrides[get_db] = db_override
        self.env = patch.dict(os.environ, {"ADMIN_API_KEY": "test-admin-key", "PUBLIC_PORTAL_URL": "https://example.com/portal",
                                           "SMTP_HOST": "", "SMTP_FROM": ""})
        self.env.start()
        self.client = TestClient(app)
        self.admin = {"X-Admin-Key": "test-admin-key"}
        self.guard = {"X-Portal-Request": "1"}

    def tearDown(self):
        self.client.close()
        app.dependency_overrides.pop(get_db, None)
        self.env.stop()
        self.attempts.stop()
        self.engine.dispose()

    def login(self, email):
        return self.client.post("/portal-api/login", headers=self.guard,
                                json={"email": email, "password": "password-123456"})

    def seed(self):
        with self.sessions() as db:
            db.add(TeaserReview(id="r", project_id="pa", title="Trailer", filename="teaser.mp4",
                                amount=Decimal("125.50"), currency="USD", status="review",
                                original=b"original", original_size=8, preview=b"preview", preview_size=7))
            db.commit()

    def test_review_payment_and_private_delivery(self):
        self.seed()
        self.assertEqual(self.client.get("/portal-api/teasers").status_code, 401)
        self.login("b@example.com")
        self.assertEqual(self.client.get("/portal-api/teasers").json(), [])
        self.assertEqual(self.client.get("/portal-api/teasers/r/preview").status_code, 404)
        self.login("a@example.com")
        self.assertIsNone(self.client.get("/portal-api/teasers").json()[0]["amount"])
        part = self.client.get("/portal-api/teasers/r/preview", headers={"Range": "bytes=1-3"})
        self.assertEqual((part.status_code, part.content), (206, b"rev"))
        self.assertEqual(self.client.get("/portal-api/teasers/r/preview", headers={"Range": "bytes=99-"}).status_code, 416)
        self.assertEqual(self.client.get("/portal-api/teasers/r/download").status_code, 403)
        self.assertEqual(self.client.post("/portal-admin/teasers/r/confirm-payment").status_code, 401)
        self.assertEqual(self.client.post("/portal-admin/teasers/r/confirm-payment", headers=self.admin).status_code, 409)
        self.assertEqual(self.client.post("/portal-api/teasers/r/approve").status_code, 403)
        approved = self.client.post("/portal-api/teasers/r/approve", headers=self.guard)
        self.assertEqual(approved.json()["amount"], "125.50")
        self.assertEqual(approved.json()["transferEmail"], "webshootco@gmail.com")
        self.assertEqual(self.client.get("/portal-api/teasers/r/download").status_code, 403)
        paid = self.client.post("/portal-admin/teasers/r/confirm-payment", headers=self.admin).json()
        workspace = self.client.get("/portal-api/workspace").json()
        project = next(p for p in workspace["projects"] if p["id"] == "pa")
        self.assertEqual(project["status"], "Completed")
        self.assertEqual(project["price"], {"amount": "125.50", "currency": "USD"})
        self.assertFalse(paid["emailSent"])
        token = paid["deliveryUrl"].split("/")[-1]
        delivery = self.client.post("/portal-api/teaser-delivery", headers=self.guard, json={"token": token})
        self.assertEqual((delivery.status_code, delivery.content), (200, b"original"))
        self.assertEqual(self.client.get("/portal-api/teasers/r/download").content, b"original")
        new = self.client.post("/portal-admin/teasers/r/send-link", headers=self.admin).json()
        self.assertNotEqual(new["deliveryUrl"], paid["deliveryUrl"])
        self.assertEqual(self.client.post("/portal-api/teaser-delivery", headers=self.guard, json={"token": token}).status_code, 404)
        token = new["deliveryUrl"].split("/")[-1]
        with self.sessions() as db:
            db.get(TeaserReview, "r").delivery_expires = datetime.now(timezone.utc) - timedelta(seconds=1)
            db.commit()
        self.assertEqual(self.client.post("/portal-api/teaser-delivery", headers=self.guard, json={"token": token}).status_code, 404)

    def test_feedback_and_upload_validation(self):
        self.seed()
        self.login("a@example.com")
        result = self.client.post("/portal-api/teasers/r/feedback", headers=self.guard, json={"text": "Please shorten the intro."})
        self.assertEqual(result.json()["status"], "changes_requested")
        self.assertEqual(self.client.get("/portal-api/workspace").json()["projects"][0]["status"], "In progress")
        self.assertEqual(self.client.post("/portal-api/teasers/r/approve", headers=self.guard).status_code, 409)
        with self.sessions() as db:
            self.assertIn("Please shorten", db.query(PortalMessage).one().text)
        path = "/portal-admin/projects/pa/teasers?title=New&amount=25&currency=USD"
        self.assertEqual(self.client.post(path, headers=self.admin, content=b"invalid video").status_code, 415)
        with patch("app.teaser_api.wake_previews") as process:
            response = self.client.post(path, headers=self.admin, content=b"0000ftypisomtest")
            self.assertEqual(response.status_code, 200)
            process.assert_called_once()
        self.assertEqual(response.json()["status"], "processing")

    def test_chunked_upload_preview_and_download(self):
        video = b"0000ftypisom" + b"x" * (CHUNK_SIZE + 100)
        path = "/portal-admin/projects/pa/teasers?title=Large&amount=25&currency=USD"
        with patch("app.teaser_api.wake_previews"):
            result = self.client.post(path, headers=self.admin, content=video)
        self.assertEqual(result.status_code, 200)
        review_id = result.json()["id"]
        with self.sessions() as db:
            review = db.get(TeaserReview, review_id)
            self.assertEqual(review.original_size, len(video))
            self.assertEqual(review.original, b"")
            add_chunk(db, review_id, "preview", 0, b"p" * CHUNK_SIZE)
            add_chunk(db, review_id, "preview", 1, b"tail")
            review.preview_size, review.status = CHUNK_SIZE + 4, "paid"
            db.commit()
        self.login("a@example.com")
        preview = self.client.get(f"/portal-api/teasers/{review_id}/preview", headers={"Range": f"bytes={CHUNK_SIZE-2}-"})
        self.assertEqual((preview.status_code, preview.content), (206, b"pptail"))
        self.assertEqual(self.client.get(f"/portal-api/teasers/{review_id}/download").content, video)

    def test_retry_queues_without_processing_in_request(self):
        self.seed()
        with self.sessions() as db:
            db.get(TeaserReview, "r").status = "failed"
            db.commit()
        with patch("app.teaser_api.wake_previews") as wake:
            response = self.client.post("/portal-admin/teasers/r/retry", headers=self.admin)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["status"], "processing")
        wake.assert_called_once_with("r")

    def test_staff_can_delete_teaser_and_invalidate_delivery(self):
        self.seed()
        with self.sessions() as db:
            review = db.get(TeaserReview, "r")
            review.status = "paid"
            from app.teaser_api import digest
            review.delivery_hash = digest("x" * 32)
            review.delivery_expires = datetime.now(timezone.utc) + timedelta(days=1)
            db.add(TeaserDriveSource(review_id="r", file_id="abcdefghijk123"))
            add_chunk(db, "r", "original", 0, b"original")
            add_chunk(db, "r", "preview", 0, b"preview")
            db.commit()
        path = "/portal-admin/teasers/r"
        self.assertEqual(self.client.delete(path).status_code, 401)
        with patch("app.teaser_api.preview_lock", return_value=nullcontext(False)):
            self.assertEqual(self.client.delete(path, headers=self.admin).status_code, 409)
        with patch("app.teaser_api.preview_lock", return_value=nullcontext(True)):
            self.assertEqual(self.client.delete(path, headers=self.admin).status_code, 204)
            self.assertEqual(self.client.delete(path, headers=self.admin).status_code, 404)
        with self.sessions() as db:
            self.assertIsNone(db.get(TeaserReview, "r"))
            self.assertIsNone(db.get(TeaserDriveSource, "r"))
            self.assertEqual(db.query(TeaserChunk).count(), 0)
        self.assertEqual(self.client.post("/portal-api/teaser-delivery", headers=self.guard,
                                          json={"token": "x" * 32}).status_code, 404)

    def test_delete_project_removes_related_data_only(self):
        self.seed()
        with self.sessions() as db:
            db.add_all([
                TeaserDriveSource(review_id="r", file_id="abcdefghijk123"),
                PortalMessage(project_id="pa", author="You", text="Hello"),
                PortalUpdate(project_id="pa", title="Update", detail="Details"),
                PortalAttachment(project_id="pa", name="file.pdf", media_type="application/pdf",
                                 size_bytes=5, source="staff", content=b"%PDF-"),
                ProjectBooking(project_id="pa", starts_at=datetime.now(timezone.utc), timezone_name="UTC"),
            ])
            add_chunk(db, "r", "original", 0, b"original")
            db.commit()
        path = "/portal-admin/projects/pa"
        self.assertEqual(self.client.delete(path).status_code, 401)
        with patch("app.teaser_api.preview_lock", return_value=nullcontext(False)):
            self.assertEqual(self.client.delete(path, headers=self.admin).status_code, 409)
        with patch("app.teaser_api.preview_lock", return_value=nullcontext(True)):
            self.assertEqual(self.client.delete(path, headers=self.admin).status_code, 204)
        with self.sessions() as db:
            self.assertIsNone(db.get(PortalProject, "pa"))
            self.assertIsNotNone(db.get(PortalProject, "pb"))
            self.assertIsNotNone(db.get(PortalUser, "a"))
            for model in (TeaserReview, TeaserChunk, TeaserDriveSource, PortalMessage, PortalUpdate,
                          PortalAttachment, ProjectBooking):
                self.assertEqual(db.query(model).count(), 0)

    def test_ai_feedback_summary_is_staff_only_and_project_scoped(self):
        from app.project_assistant import FeedbackSummary
        self.seed()
        with self.sessions() as db:
            db.add_all([PortalMessage(project_id="pa", author="You", text="Shorten the intro."),
                        PortalMessage(project_id="pb", author="You", text="Other private project.")])
            db.get(TeaserReview, "r").feedback = "Adjust the color."
            db.commit()
        path = "/portal-admin/projects/pa/assistant/feedback-summary"
        self.assertEqual(self.client.post(path).status_code, 401)
        with patch.dict(os.environ, {"OPENAI_API_KEY": ""}):
            self.assertEqual(self.client.post(path, headers=self.admin).status_code, 503)
        summary = FeedbackSummary(summary="Shorten intro and adjust color.", action_items=["Shorten intro"],
                                  questions=[], draft_reply="We received your feedback.")
        with patch.dict(os.environ, {"OPENAI_API_KEY": "test-key"}), patch("openai.OpenAI") as provider:
            provider.return_value.responses.parse.return_value = SimpleNamespace(output_parsed=summary)
            response = self.client.post(path, headers=self.admin)
            self.assertEqual(response.status_code, 200)
            self.assertEqual(response.json()["summary"], summary.summary)
            args = provider.return_value.responses.parse.call_args.kwargs
            self.assertFalse(args["store"])
            payload = str(args["input"])
            self.assertIn("Shorten the intro.", payload)
            self.assertIn("Adjust the color.", payload)
            self.assertNotIn("Other private project.", payload)
        with patch.dict(os.environ, {"OPENAI_API_KEY": "test-key"}), patch("openai.OpenAI") as provider:
            provider.return_value.responses.parse.return_value = SimpleNamespace(output_parsed=None)
            self.assertEqual(self.client.post(path, headers=self.admin).status_code, 502)

    def test_edit_client_and_project(self):
        with self.sessions() as db:
            db.add(PortalSession(token_hash="session", user_id="a", expires_at=datetime.now(timezone.utc) + timedelta(days=1)))
            db.add(AccountToken(token_hash="token", user_id="a", purpose="reset", expires_at=datetime.now(timezone.utc) + timedelta(days=1)))
            db.commit()
        path = "/portal-admin/users/a"
        self.assertEqual(self.client.patch(path, json={"name": "New", "email": "new@example.com"}).status_code, 401)
        duplicate = self.client.patch(path, headers=self.admin, json={"name": "New", "email": "b@example.com"})
        self.assertEqual(duplicate.status_code, 409)
        result = self.client.patch(path, headers=self.admin, json={"name": "New", "email": "NEW@example.com"})
        self.assertEqual(result.json()["email"], "new@example.com")
        with self.sessions() as db:
            self.assertIsNone(db.get(PortalSession, "session"))
            self.assertIsNone(db.get(AccountToken, "token"))
        result = self.client.patch("/portal-admin/projects/pa", headers=self.admin, json={
            "name": "Corrected", "service": "photography", "status": "Planning",
            "target": "2027-01-01", "milestone": "Brief"})
        self.assertEqual(result.json()["name"], "Corrected")
        self.assertEqual(result.json()["service"], "photography")

    def test_delete_client_removes_only_own_projects(self):
        self.seed()
        with self.sessions() as db:
            db.add(PortalSession(token_hash="session", user_id="a", expires_at=datetime.now(timezone.utc) + timedelta(days=1)))
            db.add(AccountToken(token_hash="token", user_id="a", purpose="reset", expires_at=datetime.now(timezone.utc) + timedelta(days=1)))
            add_chunk(db, "r", "original", 0, b"original")
            db.commit()
        path = "/portal-admin/users/a"
        self.assertEqual(self.client.delete(path).status_code, 401)
        with patch("app.teaser_api.preview_lock", return_value=nullcontext(False)):
            self.assertEqual(self.client.delete(path, headers=self.admin).status_code, 409)
        with patch("app.teaser_api.preview_lock", return_value=nullcontext(True)):
            self.assertEqual(self.client.delete(path, headers=self.admin).status_code, 204)
        with self.sessions() as db:
            self.assertIsNone(db.get(PortalUser, "a"))
            self.assertIsNone(db.get(PortalProject, "pa"))
            self.assertIsNotNone(db.get(PortalProject, "pb"))
            self.assertIsNone(db.get(TeaserReview, "r"))
            self.assertEqual(db.query(TeaserChunk).count(), 0)
            self.assertIsNone(db.get(PortalSession, "session"))
            self.assertIsNone(db.get(AccountToken, "token"))


if __name__ == "__main__":
    unittest.main()
