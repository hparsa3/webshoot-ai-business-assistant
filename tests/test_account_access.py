import os
import unittest
from collections import OrderedDict
from datetime import datetime, timedelta, timezone
from unittest.mock import patch

from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.account_models import AccountToken
from app.database import Base, get_db
from app.main import app


class AccountAccessTests(unittest.TestCase):
    def setUp(self):
        self.engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
        Base.metadata.create_all(self.engine)
        self.sessions = sessionmaker(bind=self.engine)
        def db_override():
            with self.sessions() as db:
                yield db
        app.dependency_overrides[get_db] = db_override
        self.env = patch.dict(os.environ, {"ADMIN_API_KEY": "test-admin-key", "PUBLIC_PORTAL_URL": "https://example.com/portal"})
        self.env.start()
        self.limits = patch("app.account_api._attempts", OrderedDict())
        self.limits.start()
        self.login_limits = patch("app.portal_api._attempts", OrderedDict())
        self.login_limits.start()
        self.client = TestClient(app)
        self.admin = {"X-Admin-Key": "test-admin-key"}
        self.guard = {"X-Portal-Request": "1"}

    def tearDown(self):
        self.client.close()
        app.dependency_overrides.pop(get_db, None)
        self.login_limits.stop()
        self.limits.stop()
        self.env.stop()
        self.engine.dispose()

    def test_invitation_activation_reset_and_revocation(self):
        identity = {"name": "Client", "email": "client@example.com"}
        self.assertEqual(self.client.post("/portal-admin/invitations", json=identity).status_code, 401)
        with patch("app.account_api.deliver", return_value=False):
            result = self.client.post("/portal-admin/invitations", headers=self.admin, json=identity)
        self.assertEqual(result.status_code, 201)
        self.assertFalse(result.json()["emailSent"])
        self.assertTrue(result.json()["client"]["invitationPending"])
        token = result.json()["inviteUrl"].split("/")[-1]
        login = {"email": identity["email"], "password": "initial-password-123"}
        self.assertEqual(self.client.post("/portal-api/login", headers=self.guard, json=login).status_code, 401)
        body = {"token": token, "password": login["password"]}
        self.assertEqual(self.client.post("/portal-api/activate", headers=self.guard, json=body).status_code, 200)
        self.assertEqual(self.client.post("/portal-api/activate", headers=self.guard, json=body).status_code, 400)
        self.assertEqual(self.client.post("/portal-api/login", headers=self.guard, json=login).status_code, 200)
        old_cookie = self.client.cookies.get("webshoot_portal_session")
        links = []
        with patch("app.account_api.deliver", side_effect=lambda email, purpose, link: links.append(link) or True):
            found = self.client.post("/portal-api/forgot-password", headers=self.guard, json={"email": identity["email"]})
            missing = self.client.post("/portal-api/forgot-password", headers=self.guard, json={"email": "missing@example.com"})
        self.assertEqual(found.json(), missing.json())
        self.assertEqual(len(links), 1)
        reset = {"token": links[0].split("/")[-1], "password": "replacement-password-123"}
        self.assertEqual(self.client.post("/portal-api/reset-password", headers=self.guard, json=reset).status_code, 200)
        self.assertEqual(self.client.post("/portal-api/reset-password", headers=self.guard, json=reset).status_code, 400)
        self.assertEqual(self.client.get("/portal-api/workspace", headers={
            "Cookie": "webshoot_portal_session=" + old_cookie}).status_code, 401)
        self.assertEqual(self.client.post("/portal-api/login", headers=self.guard, json=login).status_code, 401)
        login["password"] = reset["password"]
        self.assertEqual(self.client.post("/portal-api/login", headers=self.guard, json=login).status_code, 200)

    def test_expiry_and_reissue(self):
        with patch("app.account_api.deliver", return_value=False):
            result = self.client.post("/portal-admin/invitations", headers=self.admin,
                                      json={"name": "Client", "email": "client@example.com"}).json()
            user_id = result["client"]["id"]
            new = self.client.post("/portal-admin/users/" + user_id + "/invite", headers=self.admin).json()
        old_token = result["inviteUrl"].split("/")[-1]
        new_token = new["inviteUrl"].split("/")[-1]
        self.assertNotEqual(old_token, new_token)
        with self.sessions() as db:
            db.scalar(select(AccountToken)).expires_at = datetime.now(timezone.utc) - timedelta(seconds=1)
            db.commit()
        for token in (old_token, new_token):
            self.assertEqual(self.client.post("/portal-api/activate", headers=self.guard, json={
                "token": token, "password": "valid-password-123"}).status_code, 400)


if __name__ == "__main__":
    unittest.main()
