import unittest
import asyncio
import base64
from collections import OrderedDict
from datetime import date, datetime, timedelta, timezone
from unittest.mock import AsyncMock, patch

from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.database import Base, get_db
from app.main import app, ensure_portal_login_column, ensure_portal_project_date_column, ensure_portal_inquiry_link
from app.models import InquiryRecord
from app.portal_models import MessageImage, PortalMessage, PortalProject, PortalSession, PortalUser
from app.portal_security import hash_password, token_hash
from app.portal_events import event_stream, snapshot


class PortalTests(unittest.TestCase):
    def test_existing_clients_survive_login_column_migration(self):
        engine = create_engine("sqlite://")
        try:
            with engine.begin() as connection:
                connection.execute(text("CREATE TABLE portal_users (id TEXT PRIMARY KEY, name TEXT)"))
                connection.execute(text("INSERT INTO portal_users VALUES ('existing', 'Existing client')"))
                ensure_portal_login_column(connection)
                ensure_portal_login_column(connection)
                row = connection.execute(text("SELECT name, last_login_at FROM portal_users WHERE id = 'existing'" )).one()
                self.assertEqual(tuple(row), ("Existing client", None))
        finally:
            engine.dispose()

    def test_existing_projects_survive_date_column_migration(self):
        engine = create_engine("sqlite://")
        try:
            with engine.begin() as connection:
                connection.execute(text("CREATE TABLE portal_projects (id TEXT PRIMARY KEY)"))
                connection.execute(text("INSERT INTO portal_projects VALUES ('old')"))
                ensure_portal_project_date_column(connection)
                ensure_portal_project_date_column(connection)
                self.assertEqual(tuple(connection.execute(text("SELECT id, created_at FROM portal_projects")).one()), ("old", None))
        finally:
            engine.dispose()

    def test_existing_projects_survive_inquiry_link_migration(self):
        engine = create_engine("sqlite://")
        try:
            with engine.begin() as connection:
                connection.execute(text("CREATE TABLE inquiries (id VARCHAR(36) PRIMARY KEY)"))
                connection.execute(text("CREATE TABLE portal_projects (id VARCHAR(36) PRIMARY KEY)"))
                connection.execute(text("INSERT INTO portal_projects VALUES ('old')"))
                ensure_portal_inquiry_link(connection)
                ensure_portal_inquiry_link(connection)
                self.assertEqual(tuple(connection.execute(text("SELECT id, inquiry_id FROM portal_projects")).one()), ("old", None))
        finally:
            engine.dispose()

    def setUp(self):
        self.attempts = patch("app.portal_api._attempts", OrderedDict())
        self.attempts.start()
        self.engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
        Base.metadata.create_all(self.engine)
        self.sessions = sessionmaker(bind=self.engine)
        with self.sessions() as db:
            db.add_all([
                PortalUser(id="a", name="Client A", email="a@example.com", password_hash=hash_password("test-password-123")),
                PortalUser(id="b", name="Client B", email="b@example.com", password_hash=hash_password("test-password-456")),
            ])
            db.flush()
            db.add_all([
                PortalProject(id="pa", user_id="a", name="Website", service="website_design",
                              status="Planning", target=date(2027, 1, 1), milestone="Brief"),
                PortalProject(id="pb", user_id="b", name="Music", service="music_production",
                              status="Planning", target=date(2027, 2, 1), milestone="Recording"),
            ])
            db.commit()

        def test_db():
            with self.sessions() as db:
                yield db

        app.dependency_overrides[get_db] = test_db
        self.client = TestClient(app)
        self.headers = {"X-Portal-Request": "1"}

    def tearDown(self):
        self.client.close()
        app.dependency_overrides.pop(get_db, None)
        self.attempts.stop()
        self.engine.dispose()

    def test_notification_read_receipts_are_scoped_and_persistent(self):
        with self.sessions() as db:
            db.add_all([
                PortalMessage(id="ma", project_id="pa", author="Webshoot Inc.", text="A update"),
                PortalMessage(id="mb", project_id="pb", author="Webshoot Inc.", text="B update"),
            ])
            db.commit()
        self.client.post("/portal-api/login", headers=self.headers, json={
            "email": "a@example.com", "password": "test-password-123"
        })
        self.assertEqual(self.client.post("/portal-api/notifications/read", json={}).status_code, 403)
        self.assertEqual(self.client.post("/portal-api/notifications/read", headers=self.headers,
                                          json={"message_id": "mb"}).status_code, 404)
        result = self.client.post("/portal-api/notifications/read", headers=self.headers, json={})
        self.assertEqual(result.json()["readMessageIds"], ["ma"])
        self.assertEqual(self.client.get("/portal-api/workspace").json()["readMessageIds"], ["ma"])
        self.assertEqual(self.client.post("/portal-api/notifications/read", headers=self.headers,
                                          json={"message_id": "ma"}).status_code, 200)
        with self.sessions() as db:
            self.assertEqual(db.execute(text("SELECT count(*) FROM portal_message_reads")).scalar(), 1)

    def test_login_and_project_isolation(self):
        self.assertEqual(self.client.get("/portal-api/workspace").status_code, 401)
        self.assertEqual(self.client.post("/portal-api/login", json={
            "email": "a@example.com", "password": "test-password-123"
        }).status_code, 403)
        login = self.client.post("/portal-api/login", headers=self.headers, json={
            "email": "a@example.com", "password": "test-password-123"
        })
        self.assertEqual(login.status_code, 200)
        self.assertIn("HttpOnly", login.headers["set-cookie"])
        workspace = self.client.get("/portal-api/workspace").json()
        self.assertEqual([p["id"] for p in workspace["projects"]], ["pa"])
        self.assertEqual(self.client.post("/portal-api/projects/pb/messages", headers=self.headers,
                                          json={"text": "Hello"}).status_code, 404)
        self.assertEqual(self.client.post("/portal-api/projects/pa/messages", headers=self.headers,
                                          json={"text": "Hello"}).status_code, 201)
        self.assertEqual(len(self.client.get("/portal-api/workspace").json()["messages"]), 1)
        self.assertEqual(self.client.post("/portal-api/logout", headers=self.headers).status_code, 200)
        self.assertEqual(self.client.get("/portal-api/workspace").status_code, 401)

    def test_client_project_edit_and_delete_are_scoped(self):
        self.client.post("/portal-api/login", headers=self.headers, json={
            "email": "a@example.com", "password": "test-password-123"
        })
        body = {"name": "Updated", "target": "2027-03-01"}
        self.assertEqual(self.client.patch("/portal-api/projects/pa", json=body).status_code, 403)
        self.assertEqual(self.client.patch("/portal-api/projects/pb", headers=self.headers, json=body).status_code, 404)
        self.assertEqual(self.client.delete("/portal-api/projects/pb", headers=self.headers).status_code, 404)
        self.assertEqual(self.client.patch("/portal-api/projects/pa", headers=self.headers, json=body).json()["name"], "Updated")
        self.assertEqual(self.client.delete("/portal-api/projects/pa", headers=self.headers).status_code, 204)
        self.assertEqual(self.client.get("/portal-api/workspace").json()["projects"], [])
        with self.sessions() as db:
            self.assertIsNotNone(db.get(PortalProject, "pb"))

    def test_message_image_is_private_and_deleted_with_project(self):
        self.client.post("/portal-api/login", headers=self.headers, json={
            "email": "a@example.com", "password": "test-password-123"
        })
        png = b"\x89PNG\r\n\x1a\n" + b"test"
        encoded = base64.b64encode(png).decode()
        response = self.client.post("/portal-api/projects/pa/messages", headers=self.headers,
                                    json={"text": "Reference photo", "image": encoded})
        self.assertEqual(response.status_code, 201)
        message = response.json()
        self.assertTrue(message["hasImage"])
        image_path = "/portal-api/messages/" + message["id"] + "/image"
        self.assertEqual(self.client.get(image_path).content, png)
        self.assertTrue(self.client.get("/portal-api/workspace").json()["messages"][0]["hasImage"])
        invalid = self.client.post("/portal-api/projects/pa/messages", headers=self.headers,
                                   json={"text": "Bad", "image": base64.b64encode(b"<svg/>").decode()})
        self.assertEqual(invalid.status_code, 422)
        self.client.post("/portal-api/logout", headers=self.headers)
        self.client.post("/portal-api/login", headers=self.headers, json={
            "email": "b@example.com", "password": "test-password-456"
        })
        self.assertEqual(self.client.get(image_path).status_code, 404)
        self.assertEqual(self.client.get("/portal-admin/messages/" + message["id"] + "/image").status_code, 401)
        with patch.dict("os.environ", {"ADMIN_API_KEY": "test-admin-key-for-tests"}):
            result = self.client.get("/portal-admin/messages/" + message["id"] + "/image",
                                     headers={"X-Admin-Key": "test-admin-key-for-tests"})
            self.assertEqual(result.content, png)
            self.assertEqual(self.client.delete("/portal-admin/projects/pa",
                                                headers={"X-Admin-Key": "test-admin-key-for-tests"}).status_code, 204)
        with self.sessions() as db:
            self.assertIsNone(db.get(MessageImage, message["id"]))

    def test_team_inbox_read_and_delete(self):
        self.client.post("/portal-api/login", headers=self.headers, json={
            "email": "a@example.com", "password": "test-password-123",
        })
        message = self.client.post("/portal-api/projects/pa/messages", headers=self.headers, json={
            "text": "Please review", "image": base64.b64encode(b"\x89PNG\r\n\x1a\nimage").decode(),
        }).json()
        path = "/portal-admin/messages/" + message["id"]
        admin = {"X-Admin-Key": "test-admin-key-for-tests"}
        self.assertEqual(self.client.post(path + "/read").status_code, 401)
        with patch.dict("os.environ", {"ADMIN_API_KEY": admin["X-Admin-Key"]}):
            self.assertEqual(self.client.post(path + "/read", headers=admin).status_code, 200)
            self.assertEqual(self.client.post(path + "/read", headers=admin).status_code, 200)
            workspace = self.client.get("/portal-admin/workspace", headers=admin).json()
            self.assertIn(message["id"], workspace["teamReadMessageIds"])
            self.assertEqual(self.client.delete(path, headers=admin).status_code, 200)
            self.assertEqual(self.client.delete(path, headers=admin).status_code, 404)
        self.assertEqual(self.client.get("/portal-api/messages/" + message["id"] + "/image").status_code, 404)

    def test_portal_entry_is_not_cached(self):
        response = self.client.get("/portal/")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.headers.get("cache-control"), "no-store")

    def test_jpg_message_attachment(self):
        self.client.post("/portal-api/login", headers=self.headers, json={
            "email": "a@example.com", "password": "test-password-123",
        })
        jpg = b"\xff\xd8\xff" + b"test jpeg"
        response = self.client.post("/portal-api/projects/pa/messages", headers=self.headers,
                                    json={"text": "JPG photo", "image": base64.b64encode(jpg).decode()})
        self.assertEqual(response.status_code, 201)
        image = self.client.get("/portal-api/messages/" + response.json()["id"] + "/image")
        self.assertEqual(image.headers["content-type"], "image/jpeg")
        self.assertEqual(image.content, jpg)

    def test_staff_can_send_private_image_with_text(self):
        png = b"\x89PNG\r\n\x1a\n" + b"test image"
        payload = {"text": "Team reference", "image": base64.b64encode(png).decode()}
        admin = {"X-Admin-Key": "test-admin-key-for-tests"}
        with patch.dict("os.environ", {"ADMIN_API_KEY": admin["X-Admin-Key"]}):
            self.assertEqual(self.client.post("/portal-admin/projects/pa/messages", json=payload).status_code, 401)
            self.assertEqual(self.client.post("/portal-admin/projects/pa/messages", headers=admin, json=payload).status_code, 201)
            detail = self.client.get("/portal-admin/clients/a", headers=admin).json()
            message = detail["messages"][-1]
            self.assertEqual(message["text"], "Team reference")
            self.assertTrue(message["hasImage"])
        self.client.post("/portal-api/login", headers=self.headers, json={
            "email": "a@example.com", "password": "test-password-123",
        })
        image_path = "/portal-api/messages/" + message["id"] + "/image"
        self.assertEqual(self.client.get(image_path).content, png)
        self.client.post("/portal-api/logout", headers=self.headers)
        self.client.post("/portal-api/login", headers=self.headers, json={
            "email": "b@example.com", "password": "test-password-456",
        })
        self.assertEqual(self.client.get(image_path).status_code, 404)

    def test_logout_revokes_session_and_clears_cookie(self):
        login = self.client.post("/portal-api/login", headers=self.headers, json={
            "email": "a@example.com", "password": "test-password-123"
        })
        self.assertEqual(login.status_code, 200)
        token = self.client.cookies.get("webshoot_portal_session")
        self.assertTrue(token)
        self.assertEqual(self.client.post("/portal-api/logout").status_code, 403)
        logout = self.client.post("/portal-api/logout", headers=self.headers)
        self.assertEqual(logout.status_code, 200)
        cookie = logout.headers["set-cookie"]
        self.assertIn("Max-Age=0", cookie)
        self.assertIn("Path=/portal-api", cookie)
        self.assertEqual(self.client.get("/portal-api/workspace").status_code, 401)
        replay = self.client.get("/portal-api/workspace", headers={
            "Cookie": "webshoot_portal_session=" + token
        })
        self.assertEqual(replay.status_code, 401)
        self.assertEqual(self.client.post("/portal-api/logout", headers=self.headers).status_code, 200)

    def test_invalid_password_and_staff_protection(self):
        self.assertEqual(self.client.post("/portal-api/login", headers=self.headers, json={
            "email": "a@example.com", "password": "wrong"
        }).status_code, 401)
        self.assertIn(self.client.post("/portal-admin/users", json={
            "email": "c@example.com", "name": "Client C", "password": "test-password-789"
        }).status_code, (401, 503))

    def test_staff_last_login_only_records_successful_signins(self):
        with patch.dict("os.environ", {"ADMIN_API_KEY": "test-admin-key-for-tests"}):
            headers = {"X-Admin-Key": "test-admin-key-for-tests"}
            def users():
                return {u["id"]: u for u in self.client.get("/portal-admin/workspace", headers=headers).json()["users"]}
            self.assertIsNone(users()["a"]["lastLoginAt"])
            self.client.post("/portal-api/login", headers=self.headers, json={"email": "a@example.com", "password": "wrong"})
            self.assertIsNone(users()["a"]["lastLoginAt"])
            response = self.client.post("/portal-api/login", headers=self.headers, json={
                "email": "a@example.com", "password": "test-password-123"
            })
            self.assertEqual(response.status_code, 200)
            self.assertIsNotNone(datetime.fromisoformat(users()["a"]["lastLoginAt"]).tzinfo)
            self.assertIsNone(users()["b"]["lastLoginAt"])
            self.assertNotIn("lastLoginAt", response.json())

    def test_staff_client_profile_is_protected_and_scoped(self):
        with self.sessions() as db:
            db.add_all([
                InquiryRecord(client_name="A", email=" A@EXAMPLE.COM ", service_type="website_design", message="A request"),
                InquiryRecord(client_name="B", email="b@example.com", service_type="photography", message="B request"),
            ])
            db.commit()
        self.assertIn(self.client.get("/portal-admin/clients/a").status_code, (401, 503))
        with patch.dict("os.environ", {"ADMIN_API_KEY": "test-admin-key-for-tests"}):
            headers = {"X-Admin-Key": "test-admin-key-for-tests"}
            response = self.client.get("/portal-admin/clients/a", headers=headers)
            self.assertEqual(response.status_code, 200)
            data = response.json()
            self.assertEqual(data["client"]["id"], "a")
            self.assertEqual([p["id"] for p in data["projects"]], ["pa"])
            self.assertIsNotNone(data["projects"][0]["createdAt"])
            self.assertEqual([i["message"] for i in data["inquiries"]], ["A request"])
            self.assertIsNotNone(data["inquiries"][0]["createdAt"])
            self.assertNotIn("password_hash", response.text)
            self.assertEqual(self.client.get("/portal-admin/clients/missing", headers=headers).status_code, 404)

    def test_convert_inquiry_once_for_matching_client(self):
        with self.sessions() as db:
            inquiry = InquiryRecord(client_name="A", email="A@example.com", service_type="website_design", message="New website request")
            db.add(inquiry)
            db.commit()
            inquiry_id = inquiry.id
        path = f"/portal-admin/clients/a/inquiries/{inquiry_id}/project"
        data = {"name": "New website", "status": "Planning", "target": "2027-06-01", "milestone": "Brief"}
        self.assertIn(self.client.post(path, json=data).status_code, (401, 503))
        with patch.dict("os.environ", {"ADMIN_API_KEY": "test-admin-key-for-tests"}):
            headers = {"X-Admin-Key": "test-admin-key-for-tests"}
            self.assertEqual(self.client.post(path.replace("/clients/a/", "/clients/b/"), headers=headers, json=data).status_code, 404)
            created = self.client.post(path, headers=headers, json=data)
            self.assertEqual(created.status_code, 201)
            self.assertEqual(created.json()["service"], "website_design")
            self.assertEqual(self.client.post(path, headers=headers, json=data).status_code, 409)
            profile = self.client.get("/portal-admin/clients/a", headers=headers).json()
            self.assertEqual(profile["inquiries"][0]["projectId"], created.json()["id"])

    def test_create_project_reserves_calendar_slot_atomically(self):
        with patch.dict("os.environ", {"ADMIN_API_KEY": "test-admin-key-for-tests", "BOOKING_TIMEZONE": "America/Toronto"}):
            headers = {"X-Admin-Key": "test-admin-key-for-tests"}
            payload = {"user_id": "a", "name": "New shoot", "service": "photography", "status": "Confirmed",
                       "target": "2027-06-01", "milestone": "Shoot",
                       "booking": {"date": "2027-06-01", "time": "10:30"}}
            response = self.client.post("/portal-admin/projects", headers=headers, json=payload)
            self.assertEqual(response.status_code, 201, response.text)
            self.assertEqual(response.json()["status"], "Confirmed")
            self.assertEqual(response.json()["booking"], {"date": "2027-06-01", "time": "10:30", "timeZone": "America/Toronto"})
            conflict = self.client.post("/portal-admin/projects", headers=headers, json={**payload, "name": "Duplicate"})
            self.assertEqual(conflict.status_code, 409)
            with self.sessions() as db:
                self.assertEqual(db.query(PortalProject).filter(PortalProject.name == "Duplicate").count(), 0)
            workspace = self.client.get("/portal-admin/workspace", headers=headers)
            self.assertEqual(workspace.status_code, 200)
            self.assertTrue(any(p.get("booking", {}).get("date") == "2027-06-01"
                                for p in workspace.json()["projects"] if p.get("booking")))
            planned = self.client.post("/portal-admin/projects", headers=headers,
                                       json={**payload, "name": "Planning only", "status": "Planning", "booking": None})
            self.assertEqual(planned.status_code, 201)
            self.assertIsNone(planned.json()["booking"])

    def test_confirmed_booking_blocks_exact_slot_and_can_be_released(self):
        inquiry = {"client_name": "Client A", "email": "a@example.com", "service_type": "photography",
                   "message": "A photography request", "booking_date": "2027-06-01", "booking_time": "10:30"}
        with patch.dict("os.environ", {"ADMIN_API_KEY": "test-admin-key-for-tests", "BOOKING_TIMEZONE": "UTC"}):
            headers = {"X-Admin-Key": "test-admin-key-for-tests"}
            self.assertEqual(self.client.post("/inquiries", json=inquiry).status_code, 201)
            self.assertEqual(self.client.post("/inquiries", json={**inquiry, "booking_time": None}).status_code, 422)
            booking = {"date": "2027-06-01", "time": "10:30"}
            self.assertIn(self.client.post("/portal-admin/projects/pa/booking", json=booking).status_code, (401, 503))
            confirmed = self.client.post("/portal-admin/projects/pa/booking", headers=headers, json=booking)
            self.assertEqual(confirmed.status_code, 200)
            self.assertEqual(confirmed.json()["status"], "Confirmed")
            self.assertEqual(confirmed.json()["booking"]["time"], "10:30")
            self.assertEqual(self.client.post("/inquiries", json=inquiry).status_code, 409)
            self.assertEqual(self.client.post("/inquiries", json={**inquiry, "booking_time": "11:30"}).status_code, 201)
            self.assertEqual(self.client.post("/portal-admin/projects/pb/booking", headers=headers, json=booking).status_code, 409)
            self.assertEqual(self.client.delete("/portal-admin/projects/pa/booking", headers=headers).status_code, 200)
            self.assertEqual(self.client.post("/inquiries", json=inquiry).status_code, 201)
            self.assertEqual(self.client.post("/portal-admin/projects/pb/booking", headers=headers, json=booking).status_code, 200)

    def test_status_change_is_staff_only_and_visible_to_client(self):
        with patch.dict("os.environ", {"ADMIN_API_KEY": "test-admin-key-for-tests"}), patch("app.portal_api._attempts", OrderedDict()):
            admin = {"X-Admin-Key": "test-admin-key-for-tests"}
            path = "/portal-admin/projects/pa/status"
            self.assertEqual(self.client.patch(path, json={"status": "In progress"}).status_code, 401)
            self.assertEqual(self.client.patch(path, headers=admin, json={"status": "Confirmed"}).status_code, 422)
            response = self.client.patch(path, headers=admin, json={"status": "In progress"})
            self.assertEqual(response.status_code, 200)
            self.assertEqual(response.json()["updates"][0]["title"], "Project status changed")
            login = self.client.post("/portal-api/login", headers=self.headers, json={
                "email": "a@example.com", "password": "test-password-123"
            })
            self.assertEqual(login.status_code, 200)
            project = self.client.get("/portal-api/workspace").json()["projects"][0]
            self.assertEqual(project["status"], "In progress")
            self.assertIsNotNone(project["statusChangedAt"])
            self.assertEqual(project["updates"][0]["detail"], "Planning → In progress")
            self.client.patch(path, headers=admin, json={"status": "In progress"})
            self.assertEqual(len(self.client.get("/portal-api/workspace").json()["projects"][0]["updates"]), 1)

    def test_staff_provisioning_and_updates(self):
        with patch.dict("os.environ", {"ADMIN_API_KEY": "test-admin-key-for-tests"}):
            headers = {"X-Admin-Key": "test-admin-key-for-tests"}
            self.assertEqual(self.client.get("/portal-admin/workspace").status_code, 401)
            self.assertEqual(self.client.get("/portal-admin/workspace", headers=headers).status_code, 200)
            invalid = self.client.post("/portal-admin/users", headers=headers, json={
                "email": "c@example.com", "name": "Client C", "password": "abc123"
            })
            self.assertEqual(invalid.status_code, 422)
            self.assertNotIn("abc123", invalid.text)
            user = self.client.post("/portal-admin/users", headers=headers, json={
                "email": "c@example.com", "name": "Client C", "password": "test-password-789"
            })
            self.assertEqual(user.status_code, 201)
            project = self.client.post("/portal-admin/projects", headers=headers, json={
                "user_id": user.json()["id"], "name": "New site", "service": "website_design",
                "status": "Planning", "target": "2027-03-01", "milestone": "Discovery"
            })
            self.assertEqual(project.status_code, 201)
            project_id = project.json()["id"]
            staff_data = self.client.get("/portal-admin/workspace", headers=headers).json()
            self.assertTrue(any(p["id"] == project_id and p["userId"] == user.json()["id"]
                                for p in staff_data["projects"]))
            self.assertNotIn("password_hash", str(staff_data))
            update = self.client.post(f"/portal-admin/projects/{project_id}/updates", headers=headers,
                                      json={"title": "Started", "detail": "Discovery is underway."})
            self.assertEqual(update.status_code, 201)
            self.assertEqual(len(update.json()["updates"]), 1)
            self.assertEqual(self.client.post("/portal-api/login", headers=self.headers, json={
                "email": "c@example.com", "password": "test-password-789"
            }).status_code, 200)
            workspace = self.client.get("/portal-api/workspace").json()
            self.assertEqual(workspace["projects"][0]["updates"][0]["title"], "Started")

    def test_private_file_upload_and_download(self):
        self.client.post("/portal-api/login", headers=self.headers, json={
            "email": "a@example.com", "password": "test-password-123"
        })
        pdf = b"%PDF-1.4\nTest document"
        upload = self.client.post("/portal-api/projects/pa/files?name=brief.pdf",
                                  headers=self.headers, content=pdf)
        self.assertEqual(upload.status_code, 201)
        file_id = upload.json()["id"]
        download = self.client.get(f"/portal-api/files/{file_id}/download")
        self.assertEqual(download.content, pdf)
        self.assertIn("attachment", download.headers["content-disposition"])
        self.assertEqual(len(self.client.get("/portal-api/workspace").json()["files"]), 1)
        self.assertEqual(self.client.post("/portal-api/projects/pb/files?name=brief.pdf",
                                          headers=self.headers, content=pdf).status_code, 404)
        self.assertEqual(self.client.post("/portal-api/projects/pa/files?name=bad.pdf",
                                          headers=self.headers, content=b"<html>").status_code, 415)
        self.assertEqual(self.client.post("/portal-api/projects/pa/files?name=big.pdf",
                                          headers=self.headers, content=b"%PDF-" + b"x" * (10 * 1024 * 1024)).status_code, 413)
        self.client.post("/portal-api/logout", headers=self.headers)
        self.client.post("/portal-api/login", headers=self.headers, json={
            "email": "b@example.com", "password": "test-password-456"
        })
        self.assertEqual(self.client.get(f"/portal-api/files/{file_id}/download").status_code, 404)
        self.assertEqual(self.client.get("/portal-api/workspace").json()["files"], [])

    def test_event_snapshot_is_scoped_and_revocable(self):
        with self.sessions() as db:
            db.add(PortalSession(token_hash=token_hash("token-a"), user_id="a",
                                 expires_at=datetime.now(timezone.utc) + timedelta(hours=1)))
            db.commit()
        first = snapshot(self.sessions, "token-a")
        self.assertEqual(first[0], "a")
        self.assertIsNone(snapshot(self.sessions, "unknown"))
        with self.sessions() as db:
            db.get(PortalProject, "pb").status = "Completed"
            db.commit()
        self.assertEqual(first, snapshot(self.sessions, "token-a"))
        with self.sessions() as db:
            db.get(PortalProject, "pa").status = "Completed"
            db.commit()
        self.assertNotEqual(first, snapshot(self.sessions, "token-a"))
        with self.sessions() as db:
            db.delete(db.get(PortalSession, token_hash("token-a")))
            db.commit()
        self.assertIsNone(snapshot(self.sessions, "token-a"))
        self.assertEqual(self.client.get("/portal-api/events").status_code, 401)

    def test_event_stream_change_and_expiry(self):
        async def check():
            request = AsyncMock()
            request.is_disconnected.return_value = False
            with patch("app.portal_events.asyncio.sleep", new_callable=AsyncMock), \
                 patch("app.portal_events.asyncio.to_thread", new_callable=AsyncMock,
                       side_effect=[("a", "changed"), None]):
                stream = event_stream(request, self.sessions, "token", ("a", "initial"))
                self.assertIn("event: ready", await anext(stream))
                self.assertIn("event: change", await anext(stream))
                self.assertIn("event: expired", await anext(stream))
                await stream.aclose()
        asyncio.run(check())


if __name__ == "__main__":
    unittest.main()
