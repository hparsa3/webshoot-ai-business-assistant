import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.database import Base, get_db
from app.main import app


class BankReconciliationTests(unittest.TestCase):
    def setUp(self):
        self.engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
        Base.metadata.create_all(self.engine)
        self.sessions = sessionmaker(bind=self.engine)
        self.env = patch.dict("os.environ", {"ADMIN_API_KEY": "bank-test-key"})
        self.env.start()
        def override():
            with self.sessions() as db:
                yield db
        app.dependency_overrides[get_db] = override
        self.client = TestClient(app)
        self.headers = {"X-Admin-Key": "bank-test-key"}
        self.csv = "date,description,amount,reference\n2027-01-15,Camera shop,-100.00,TX1\n"
        self.entry = dict(purchase_date="2027-01-15", vendor="Shop", item="Camera", category="Equipment",
                          quantity=1, total="100.00", currency="CAD")

    def tearDown(self):
        self.client.close()
        app.dependency_overrides.pop(get_db, None)
        self.env.stop()
        self.engine.dispose()

    def post(self, path, data=None):
        return self.client.post("/portal-admin" + path, json=data, headers=self.headers)

    def test_import_match_guard_reset_and_exports(self):
        self.assertEqual(self.client.get("/portal-admin/bank/report").status_code, 401)
        self.assertEqual(self.post("/bank/import", {"account": "Operating", "csv": self.csv}).json()["added"], 1)
        self.assertEqual(self.post("/bank/import", {"account": "Operating", "csv": self.csv}).json()["skipped"], 1)
        entry = self.post("/inventory/entries", self.entry).json()["id"]
        report = self.client.get("/portal-admin/bank/report", headers=self.headers).json()
        tx = report["transactions"][0]["id"]
        path = "/bank/transactions/" + tx
        candidates = self.client.get("/portal-admin" + path + "/candidates", headers=self.headers).json()
        self.assertEqual([c["id"] for c in candidates], [entry])
        self.assertEqual(self.post(path + "/match", {"ledger_id": entry}).status_code, 200)
        self.assertEqual(self.client.put("/portal-admin/inventory/entries/" + entry, json=self.entry,
                                         headers=self.headers).status_code, 409)
        self.assertEqual(self.client.delete("/portal-admin/inventory/entries/" + entry, headers=self.headers).status_code, 409)
        self.assertEqual(self.post(path + "/reset").status_code, 200)
        self.assertEqual(self.post(path + "/ignore", {"reason": "Account transfer"}).status_code, 200)
        events = self.client.get("/portal-admin" + path + "/audit", headers=self.headers).json()
        self.assertEqual([e["action"] for e in events], ["imported", "matched", "reset", "ignored"])
        for suffix in ("report.csv", "report.pdf", "template.csv"):
            self.assertEqual(self.client.get("/portal-admin/bank/" + suffix, headers=self.headers).status_code, 200)

    def test_invalid_import_and_credit_note(self):
        bad = self.csv + "2027-01-16,Invalid,not-money,TX2\n"
        self.assertEqual(self.post("/bank/import", {"account": "Operating", "csv": bad}).status_code, 422)
        self.assertEqual(self.client.get("/portal-admin/bank/report", headers=self.headers).json()["transactions"], [])
        self.post("/bank/import", {"account": "Operating", "csv": self.csv.replace("-100.00", "100.00")})
        tx = self.client.get("/portal-admin/bank/report", headers=self.headers).json()["transactions"][0]["id"]
        entry = self.post("/inventory/entries", {**self.entry, "document_type": "credit_note"}).json()["id"]
        self.assertEqual(self.post("/bank/transactions/" + tx + "/match", {"ledger_id": entry}).status_code, 200)
