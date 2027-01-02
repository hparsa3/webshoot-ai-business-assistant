import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.database import Base, get_db
from app.main import app
from app.portal_models import PortalUser, PortalProject
from app.portal_security import hash_password
from app.portal_models import MessageEmailJob
from app.message_notifications import deliver_one
from datetime import date


class MessageControlsTests(unittest.TestCase):
    def setUp(self):
        self.engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
        Base.metadata.create_all(self.engine)
        self.sessions = sessionmaker(bind=self.engine)
        with self.sessions() as db:
            for uid in ("a", "b"):
                db.add(PortalUser(id=uid, name=uid, email=uid + "@example.com", password_hash=hash_password("test-password-123")))
            db.flush()
            for uid in ("a", "b"):
                db.add(PortalProject(id="p" + uid, user_id=uid, name=uid, service="photography",
                                     status="Planning", target=date(2027, 1, 1), milestone="Brief"))
            db.commit()

        def db_override():
            with self.sessions() as db:
                yield db
        app.dependency_overrides[get_db] = db_override
        self.client = TestClient(app)
        self.headers = {"X-Portal-Request": "1"}
        self.admin = {"X-Admin-Key": "test-admin-key-for-tests"}

    def tearDown(self):
        self.client.close()
        app.dependency_overrides.pop(get_db, None)
        self.engine.dispose()

    def test_edit_pin_and_clear_scoped_conversation(self):
        self.client.post("/portal-api/login", headers=self.headers, json={"email": "a@example.com", "password": "test-password-123"})
        message = self.client.post("/portal-api/projects/pa/messages", headers=self.headers, json={"text": "Original"}).json()
        mid = message["id"]
        with patch.dict("os.environ", {"ADMIN_API_KEY": self.admin["X-Admin-Key"]}):
            self.assertEqual(self.client.patch("/portal-admin/messages/" + mid, headers=self.admin, json={"text": "Wrong author"}).status_code, 403)
            self.assertEqual(self.client.patch("/portal-api/messages/" + mid, headers=self.headers, json={"text": "Edited"}).status_code, 200)
            self.assertEqual(self.client.patch("/portal-api/messages/" + mid + "/pin", headers=self.headers, json={"pinned": True}).status_code, 200)
            updated = self.client.get("/portal-api/workspace").json()["messages"][0]
            self.assertEqual(updated["text"], "Edited")
            self.assertTrue(updated["pinned"])
            self.assertTrue(updated["editedAt"])
            self.assertEqual(self.client.delete("/portal-api/projects/pb/messages", headers=self.headers).status_code, 404)
            self.assertEqual(self.client.delete("/portal-api/projects/pa/messages", headers=self.headers).status_code, 200)
            self.assertEqual(self.client.get("/portal-admin/workspace", headers=self.admin).json()["messages"], [])

    def test_opt_in_message_email_jobs_and_delivery(self):
        self.client.post("/portal-api/login", headers=self.headers, json={"email": "a@example.com", "password": "test-password-123"})
        with patch.dict("os.environ", {"MESSAGE_EMAIL_NOTIFICATIONS": "true", "TEAM_NOTIFICATION_EMAIL": "team@example.com",
                                        "ADMIN_API_KEY": self.admin["X-Admin-Key"],
                                        "PUBLIC_PORTAL_URL": "https://portal.example.com/portal"}), \
             patch("app.message_notifications.send_mail", return_value=True) as send:
            self.client.post("/portal-api/projects/pa/messages", headers=self.headers, json={"text": "Private text"})
            self.client.post("/portal-admin/projects/pa/messages", headers=self.admin, json={"text": "Reply"})
            with self.sessions() as db:
                jobs = db.query(MessageEmailJob).all()
                self.assertEqual({j.recipient for j in jobs}, {"team@example.com", "a@example.com"})
            self.assertTrue(deliver_one(self.sessions))
            self.assertTrue(deliver_one(self.sessions))
            self.assertFalse(deliver_one(self.sessions))
            self.assertEqual(send.call_count, 2)
            self.assertNotIn("Private text", str(send.call_args_list))
            with self.sessions() as db:
                self.assertEqual({j.state for j in db.query(MessageEmailJob).all()}, {"sent"})

    def test_disabled_notifications_do_not_queue(self):
        with patch.dict("os.environ", {"MESSAGE_EMAIL_NOTIFICATIONS": "false"}):
            self.client.post("/portal-api/login", headers=self.headers, json={"email": "a@example.com", "password": "test-password-123"})
            self.client.post("/portal-api/projects/pa/messages", headers=self.headers, json={"text": "Hello"})
            with self.sessions() as db:
                self.assertEqual(db.query(MessageEmailJob).count(), 0)

    def test_batch_read_is_scoped_and_empty_does_not_mark_all(self):
        self.client.post("/portal-api/login", headers=self.headers, json={"email": "a@example.com", "password": "test-password-123"})
        with patch.dict("os.environ", {"ADMIN_API_KEY": self.admin["X-Admin-Key"]}):
            self.client.post("/portal-admin/projects/pa/messages", headers=self.admin, json={"text": "First"})
            self.client.post("/portal-admin/projects/pa/messages", headers=self.admin, json={"text": "Second"})
            self.client.post("/portal-admin/projects/pb/messages", headers=self.admin, json={"text": "Private"})
            ids = {m["text"]: m["id"] for m in self.client.get("/portal-admin/workspace", headers=self.admin).json()["messages"]}
            first, second, other = ids["First"], ids["Second"], ids["Private"]
            route = "/portal-api/notifications/read"
            self.assertEqual(self.client.post(route, headers=self.headers, json={"message_ids": []}).json()["readMessageIds"], [])
            self.assertEqual(self.client.post(route, headers=self.headers, json={"message_ids": [first, other]}).status_code, 404)
            result = self.client.post(route, headers=self.headers, json={"message_ids": [first]}).json()
            self.assertEqual(set(result["readMessageIds"]), {first})
            self.assertNotIn(second, result["readMessageIds"])

    def test_delete_message_permissions(self):
        self.client.post("/portal-api/login", headers=self.headers, json={"email": "a@example.com", "password": "test-password-123"})
        own = self.client.post("/portal-api/projects/pa/messages", headers=self.headers, json={"text": "Mine"}).json()["id"]
        with patch.dict("os.environ", {"ADMIN_API_KEY": self.admin["X-Admin-Key"]}):
            self.client.post("/portal-admin/projects/pa/messages", headers=self.admin, json={"text": "Team reply"})
            messages = self.client.get("/portal-api/workspace").json()["messages"]
            team = next(m["id"] for m in messages if m["author"] == "Webshoot Inc.")
            self.assertEqual(self.client.delete("/portal-api/messages/" + team, headers=self.headers).status_code, 403)
            self.assertEqual(self.client.delete("/portal-api/messages/" + own).status_code, 403)
            self.assertEqual(self.client.delete("/portal-api/messages/" + own, headers=self.headers).status_code, 200)
            self.client.post("/portal-api/logout", headers=self.headers)
            self.client.post("/portal-api/login", headers=self.headers, json={"email": "b@example.com", "password": "test-password-123"})
            self.assertEqual(self.client.delete("/portal-api/messages/" + team, headers=self.headers).status_code, 404)
            self.assertEqual(self.client.delete("/portal-admin/messages/" + team, headers=self.admin).status_code, 200)
