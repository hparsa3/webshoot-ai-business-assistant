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
