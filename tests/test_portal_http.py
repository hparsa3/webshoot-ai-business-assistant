"""HTTP smoke test using a disposable SQLite database and a local server."""
import http.client
import json
import os
import socket
import subprocess
import sys
import tempfile
import time
import unittest
from http.cookies import SimpleCookie
from pathlib import Path
from uuid import uuid4

from sqlalchemy import create_engine
from sqlalchemy.engine import make_url

from app.database import Base
from app import portal_models  # Register portal tables.
from app import models  # Register inquiry tables.

ROOT = Path(__file__).resolve().parents[1]


class PortalHttpSmoke(unittest.TestCase):
    def test_client_team_and_live_events(self):
        with tempfile.TemporaryDirectory() as temp:
            postgres = os.environ.get("PORTAL_SMOKE_POSTGRES_URL")
            if postgres:
                url = make_url(postgres)
                if url.get_backend_name() != "postgresql" or url.host not in ("localhost", "127.0.0.1") or url.database != "portal_ci_test":
                    self.fail("PostgreSQL smoke tests require a local portal_ci_test database")
            database = postgres or "sqlite:///" + (Path(temp) / "smoke.db").as_posix()
            engine = create_engine(database)
            Base.metadata.create_all(engine)
            engine.dispose()
            with socket.socket() as sock:
                sock.bind(("127.0.0.1", 0))
                port = sock.getsockname()[1]
            env = {**os.environ, "DATABASE_URL": database, "ADMIN_API_KEY": "smoke-test-admin-key",
                   "RENDER": "false"}
            process = subprocess.Popen(
                [sys.executable, "-m", "uvicorn", "app.main:app", "--host", "127.0.0.1",
                 "--port", str(port), "--lifespan", "on", "--log-level", "error"],
                cwd=ROOT, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            )
            stream = None
            try:
                def call(method, path, body=None, headers=None):
                    connection = http.client.HTTPConnection("127.0.0.1", port, timeout=12)
                    headers = dict(headers or {})
                    if isinstance(body, dict):
                        body = json.dumps(body).encode()
                        headers["Content-Type"] = "application/json"
                    try:
                        connection.request(method, path, body=body, headers=headers)
                        response = connection.getresponse()
                        return response.status, dict(response.getheaders()), response.read()
                    finally:
                        connection.close()

                for _ in range(100):
                    try:
                        status, _, _ = call("GET", "/health")
                        if status == 200:
                            break
                    except OSError:
                        pass
                    if process.poll() is not None:
                        self.fail("Test server exited before startup")
                    time.sleep(0.1)
                else:
                    self.fail("Test server did not start")
                self.assertEqual(call("GET", "/portal/")[0], 200)
                self.assertEqual(call("GET", "/static/images/webshoot-inc-logo.png")[0], 200)
                admin = {"X-Admin-Key": "smoke-test-admin-key"}
                email = f"smoke-{uuid4()}@example.com"
                status, _, raw = call("POST", "/portal-admin/users", {
                    "name": "Test Client", "email": email, "password": "smoke-password-123"
                }, admin)
                self.assertEqual(status, 201)
                user_id = json.loads(raw)["id"]
                status, _, raw = call("POST", "/portal-admin/projects", {
                    "user_id": user_id, "name": "Smoke project", "service": "website_design",
                    "status": "Planning", "target": "2027-06-01", "milestone": "Discovery"
                }, admin)
                self.assertEqual(status, 201)
                project_id = json.loads(raw)["id"]
                status, headers, _ = call("POST", "/portal-api/login", {
                    "email": email, "password": "smoke-password-123"
                }, {"X-Portal-Request": "1"})
                self.assertEqual(status, 200)
                cookie = SimpleCookie()
                cookie.load(headers["set-cookie"] if "set-cookie" in headers else headers["Set-Cookie"])
                session = {"Cookie": "; ".join(f"{k}={v.value}" for k, v in cookie.items()), "X-Portal-Request": "1"}
                self.assertEqual(call("GET", "/portal-api/workspace", headers=session)[0], 200)
                status, _, raw = call("POST", f"/portal-api/projects/{project_id}/files?name=brief.pdf",
                                      b"%PDF-1.4\nSmoke", session)
                self.assertEqual(status, 201)
                file_id = json.loads(raw)["id"]
                self.assertEqual(call("GET", f"/portal-api/files/{file_id}/download", headers=session)[2],
                                 b"%PDF-1.4\nSmoke")

                stream = http.client.HTTPConnection("127.0.0.1", port, timeout=15)
                stream.request("GET", "/portal-api/events", headers=session)
                response = stream.getresponse()
                self.assertEqual(response.status, 200)

                def next_event():
                    for _ in range(20):
                        line = response.readline().decode().strip()
                        if line.startswith("event:"):
                            return line
                    self.fail("Expected an event")

                self.assertEqual(next_event(), "event: ready")
                self.assertEqual(call("PATCH", f"/portal-admin/projects/{project_id}", {
                    "status": "In progress", "target": "2027-06-01", "milestone": "Design"
                }, admin)[0], 200)
                self.assertEqual(next_event(), "event: change")
                workspace = json.loads(call("GET", "/portal-api/workspace", headers=session)[2])
                self.assertEqual(workspace["projects"][0]["status"], "In progress")
            finally:
                if stream:
                    stream.close()
                # Windows virtualenv launchers can leave the Python child alive
                # when only the launcher is terminated, keeping SQLite locked.
                if os.name == "nt" and process.poll() is None:
                    subprocess.run(["taskkill", "/PID", str(process.pid), "/T", "/F"],
                                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=10, check=False)
                else:
                    process.terminate()
                try:
                    process.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait(timeout=5)
