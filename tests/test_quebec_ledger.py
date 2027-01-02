import csv
import io
import unittest
from datetime import date
from unittest.mock import patch

from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.database import Base, get_db
from app.inventory_api import ensure_ledger_columns
from app.main import app


class QuebecLedgerTests(unittest.TestCase):
    def setUp(self):
        self.engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
        Base.metadata.create_all(self.engine)
        self.sessions = sessionmaker(bind=self.engine)
        self.env = patch.dict("os.environ", {"ADMIN_API_KEY": "test-ledger-key", "BOOKING_TIMEZONE": "America/Toronto"})
        self.env.start()

        def override():
            with self.sessions() as db:
                yield db

        app.dependency_overrides[get_db] = override
        self.client = TestClient(app)
        self.headers = {"X-Admin-Key": "test-ledger-key"}
        self.entry = dict(purchase_date="2027-03-02", invoice_date="2027-03-01", vendor="Fournisseur",
                          item="Camera", category="Equipment", quantity=1, total="114.98", currency="CAD",
                          gst="5.00", qst="9.98", business_percent="100", classification="capital",
                          tax_treatment="taxable", federal_tax_type="GST",
                          gst_number="GST123", qst_number="QST123", receipt="INV-1")

    def tearDown(self):
        self.client.close()
        app.dependency_overrides.pop(get_db, None)
        self.env.stop()
        self.engine.dispose()

    def add(self, **changes):
        response = self.client.post("/portal-admin/inventory/entries", headers=self.headers, json={**self.entry, **changes})
        self.assertEqual(response.status_code, 201, response.text)
        return response.json()["id"]

    def test_tax_totals_credit_notes_dates_and_exports(self):
        self.add()
        self.add(document_type="credit_note", total="11.50", gst="0.50", qst="1.00")
        self.add(entry_type="sale", currency="USD", cad_rate="1.4", total="100", gst="0", qst="0")
        self.add(currency="EUR", total="100", gst=None, qst=None)
        self.add(invoice_date="2026-12-31")
        params = {"start": "2027-03-01", "end": "2027-03-01"}
        report = self.client.get("/portal-admin/ledger/report", headers=self.headers, params=params).json()
        totals = {r["kind"]: r for r in report["totals"]}
        self.assertEqual(totals["purchase"]["total"], "103.48")
        self.assertEqual(totals["purchase"]["gst"], "4.50")
        self.assertEqual(totals["purchase"]["needsReview"], 1)
        self.assertEqual(totals["sale"]["total"], "140.00")
        csv_response = self.client.get("/portal-admin/ledger/report.csv", headers=self.headers, params=params)
        rows = list(csv.reader(io.StringIO(csv_response.content.decode("utf-8-sig"))))
        self.assertEqual(len(rows), 5)
        for path in ("/portal-admin/ledger/report.pdf", "/portal-admin/exports/purchases.pdf",
                     "/portal-admin/exports/performance.pdf", "/portal-admin/exports/payments.pdf",
                     "/portal-admin/exports/calendar.pdf"):
            self.assertEqual(self.client.get(path).status_code, 401)
            response = self.client.get(path, headers=self.headers)
            self.assertEqual(response.status_code, 200, response.text[:200] if response.status_code != 200 else "")
            self.assertTrue(response.content.startswith(b"%PDF-"))

    def test_documents_audit_and_void(self):
        entry_id = self.add()
        path = "/portal-admin/ledger/entries/" + entry_id
        self.assertEqual(self.client.post(path + "/documents?filename=bad.exe", content=b"bad", headers=self.headers).status_code, 415)
        response = self.client.post(path + "/documents?filename=invoice.pdf", content=b"%PDF-1.4\nexample", headers=self.headers)
        self.assertEqual(response.status_code, 201)
        doc_id = response.json()["id"]
        self.assertEqual(self.client.get("/portal-admin/ledger/documents/" + doc_id, headers=self.headers).content, b"%PDF-1.4\nexample")
        self.assertEqual(self.client.delete("/portal-admin/inventory/entries/" + entry_id, headers=self.headers).status_code, 200)
        actions = [r["action"] for r in self.client.get(path + "/audit", headers=self.headers).json()]
        self.assertEqual(actions, ["created", "document_added", "voided"])
        self.assertEqual(self.client.get("/portal-admin/ledger/report", headers=self.headers).json()["entries"], [])

    def test_existing_purchase_migration(self):
        engine = create_engine("sqlite://")
        try:
            with engine.begin() as conn:
                conn.execute(text("CREATE TABLE company_purchases (id VARCHAR(36) PRIMARY KEY)"))
                conn.execute(text("INSERT INTO company_purchases (id) VALUES ('legacy')"))
                ensure_ledger_columns(conn)
                ensure_ledger_columns(conn)
                row = conn.execute(text("SELECT entry_type, document_type, gst FROM company_purchases")).one()
                self.assertEqual(tuple(row), ("purchase", "invoice", None))
        finally:
            engine.dispose()
