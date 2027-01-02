import hashlib
import io
import json
import unittest
import zipfile
from unittest.mock import patch

from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.database import Base, get_db
from app.main import app


class AccountantPackageTests(unittest.TestCase):
    def setUp(self):
        self.engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
        Base.metadata.create_all(self.engine)
        sessions = sessionmaker(bind=self.engine)
        self.env = patch.dict("os.environ", {"ADMIN_API_KEY": "package-test-key"})
        self.env.start()
        def override():
            with sessions() as db:
                yield db
        app.dependency_overrides[get_db] = override
        self.client = TestClient(app)
        self.headers = {"X-Admin-Key": "package-test-key"}

    def tearDown(self):
        self.client.close()
        app.dependency_overrides.pop(get_db, None)
        self.env.stop()
        self.engine.dispose()

    def test_package_contains_scoped_documents_audit_and_verified_manifest(self):
        entry = dict(purchase_date="2027-02-01", vendor="Shop", item="Camera", category="Equipment",
                     quantity=1, total="100.00", currency="CAD")
        response = self.client.post("/portal-admin/inventory/entries", json=entry, headers=self.headers)
        entry_id = response.json()["id"]
        document = b"%PDF-1.4\nreceipt"
        response = self.client.post("/portal-admin/ledger/entries/" + entry_id + "/documents?filename=receipt.pdf",
                                    content=document, headers=self.headers)
        self.assertEqual(response.status_code, 201)
        self.client.delete("/portal-admin/inventory/entries/" + entry_id, headers=self.headers)
        path = "/portal-admin/accountant/package.zip?start=2027-01-01&end=2027-12-31"
        self.assertEqual(self.client.get(path).status_code, 401)
        response = self.client.get(path, headers=self.headers)
        self.assertEqual(response.status_code, 200, response.text[:100] if response.status_code != 200 else "")
        with zipfile.ZipFile(io.BytesIO(response.content)) as archive:
            manifest = json.loads(archive.read("manifest.json"))
            for item in manifest["files"]:
                content = archive.read(item["path"])
                self.assertEqual(hashlib.sha256(content).hexdigest(), item["sha256"])
            self.assertEqual(archive.read(manifest["documents"][0]["path"]), document)
            self.assertIn(b'"voided"', archive.read("audit/ledger.json"))
            self.assertNotIn(entry_id.encode(), archive.read("accounting/ledger.csv"))
            self.assertTrue(archive.read("bank/reconciliation.pdf").startswith(b"%PDF-"))
        self.assertEqual(self.client.get("/portal-admin/accountant/package.zip?start=2027-12-31&end=2027-01-01",
                                         headers=self.headers).status_code, 400)
