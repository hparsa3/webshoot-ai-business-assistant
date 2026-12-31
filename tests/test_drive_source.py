import io
import os
import tempfile
import unittest
from datetime import date
from decimal import Decimal
from pathlib import Path
from unittest.mock import patch
from urllib.error import HTTPError

from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.database import Base, get_db
from app.drive_source import DriveImportError, fetch_drive_file, import_drive_original, parse_drive_link
from app.main import app
from app.media_chunks import CHUNK_SIZE, read_chunks
from app.portal_models import PortalProject, PortalUser
from app.teaser_models import TeaserDriveSource, TeaserReview


class DriveSourceTests(unittest.TestCase):
    def test_links(self):
        self.assertEqual(parse_drive_link("https://drive.google.com/file/d/abcdefghijk123/view?resourcekey=key123456789"),
                         ("abcdefghijk123", "key123456789"))
        self.assertEqual(parse_drive_link("https://drive.google.com/open?id=abcdefghijk123"), ("abcdefghijk123", None))
        for url in ("http://drive.google.com/file/d/abcdefghijk123/view",
                    "https://drive.google.com.evil.test/file/d/abcdefghijk123/view",
                    "https://drive.google.com@evil.test/open?id=abcdefghijk123",
                    "https://drive.google.com/drive/folders/abcdefghijk123",
                    "https://drive.google.com/open?id=../../secret"):
            with self.assertRaises(ValueError):
                parse_drive_link(url)

    @patch.dict(os.environ, {"GOOGLE_DRIVE_API_KEY": "test-key"})
    def test_fetch_checks_video_and_sanitizes_errors(self):
        with tempfile.TemporaryDirectory() as tmp, patch("app.drive_source.build_opener") as opener:
            path = Path(tmp) / "video.mp4"
            opener.return_value.open.return_value = io.BytesIO(b"0000ftypisomvideo")
            fetch_drive_file("abcdefghijk123", "key123456789", path)
            self.assertEqual(path.read_bytes(), b"0000ftypisomvideo")
            request = opener.return_value.open.call_args.args[0]
            self.assertEqual(request.get_header("X-goog-api-key"), "test-key")
            self.assertEqual(request.get_header("X-goog-drive-resource-keys"), "abcdefghijk123/key123456789")
            opener.return_value.open.side_effect = HTTPError("secret-url", 403, "denied", {}, None)
            with self.assertRaisesRegex(DriveImportError, "access denied"):
                fetch_drive_file("abcdefghijk123", None, path)
            opener.return_value.open.side_effect = None
            opener.return_value.open.return_value = io.BytesIO(b"<html>not video</html>")
            with self.assertRaisesRegex(DriveImportError, "not an MP4"):
                fetch_drive_file("abcdefghijk123", None, path)

    def test_import_endpoint_and_chunk_storage(self):
        engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
        Base.metadata.create_all(engine)
        sessions = sessionmaker(bind=engine)
        with sessions() as db:
            db.add(PortalUser(id="u", name="Client", email="u@example.com", password_hash="hash"))
            db.flush()
            db.add(PortalProject(id="p", user_id="u", name="Film", service="videography",
                                 status="Planning", target=date(2027, 1, 1), milestone="Brief"))
            db.commit()

        def override():
            with sessions() as db:
                yield db

        app.dependency_overrides[get_db] = override
        try:
            with patch.dict(os.environ, {"ADMIN_API_KEY": "test-admin", "GOOGLE_DRIVE_API_KEY": "test-key"}), \
                    patch("app.teaser_api.wake_previews") as wake, TestClient(app) as client:
                body = {"title": "Trailer", "amount": "125.50", "currency": "USD",
                        "url": "https://drive.google.com/file/d/abcdefghijk123/view"}
                path = "/portal-admin/projects/p/teasers/drive"
                headers = {"X-Admin-Key": "test-admin"}
                self.assertEqual(client.post(path, json=body).status_code, 401)
                self.assertEqual(client.post(path, headers=headers, json={**body, "url": "https://evil.test"}).status_code, 400)
                with patch.dict(os.environ, {"GOOGLE_DRIVE_API_KEY": ""}):
                    self.assertEqual(client.post(path, headers=headers, json=body).status_code, 503)
                response = client.post(path, headers=headers, json=body)
                self.assertEqual(response.status_code, 200)
                rid = response.json()["id"]
                wake.assert_called_once_with(rid)
                self.assertNotIn("fileId", response.json())
                with sessions() as db:
                    self.assertEqual(db.get(TeaserDriveSource, rid).file_id, "abcdefghijk123")
                    self.assertEqual(db.get(TeaserReview, rid).amount, Decimal("125.50"))
                video = b"0000ftypisom" + b"x" * CHUNK_SIZE
                with tempfile.TemporaryDirectory() as tmp, patch("app.drive_source.fetch_drive_file",
                        side_effect=lambda _id, _key, dest: dest.write_bytes(video)):
                    import_drive_original(sessions, rid, Path(tmp) / "source.mp4")
                with sessions() as db:
                    self.assertEqual(db.get(TeaserReview, rid).original_size, len(video))
                    self.assertEqual(b"".join(read_chunks(db, rid, "original", 0, len(video) - 1)), video)
        finally:
            app.dependency_overrides.pop(get_db, None)
            engine.dispose()


if __name__ == "__main__":
    unittest.main()
