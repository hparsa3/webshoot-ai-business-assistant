import csv
import io
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.database import Base, get_db
from app.main import app


class InventoryTests(unittest.TestCase):
    def setUp(self):
        self.engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
        Base.metadata.create_all(self.engine)
        self.sessions = sessionmaker(bind=self.engine)
        self.env = patch.dict("os.environ", {"ADMIN_API_KEY": "inventory-test-key"})
        self.env.start()

        def override():
            with self.sessions() as db:
                yield db

        app.dependency_overrides[get_db] = override
        self.client = TestClient(app)
        self.headers = {"X-Admin-Key": "inventory-test-key"}
        self.purchase = dict(purchase_date="2027-01-15", vendor="Camera shop", item="Lens",
                             category="Equipment", quantity=2, total="125.50", tax="5.50",
                             currency="CAD", receipt="INV-123", notes="")

    def tearDown(self):
        self.client.close()
        app.dependency_overrides.pop(get_db, None)
        self.env.stop()
        self.engine.dispose()

    def test_protection_validation_and_crud(self):
        path = "/portal-admin/inventory"
        self.assertEqual(self.client.get(path + "/report").status_code, 401)
        self.assertEqual(self.client.get(path + "/report.csv").status_code, 401)
        invalid = {**self.purchase, "tax": "126.00"}
        self.assertEqual(self.client.post(path + "/purchases", json=invalid, headers=self.headers).status_code, 422)
        response = self.client.post(path + "/purchases", json=self.purchase, headers=self.headers)
        self.assertEqual(response.status_code, 201)
        purchase_id = response.json()["id"]
        url = path + "/purchases/" + purchase_id
        response = self.client.put(url, json={**self.purchase, "item": "Camera"}, headers=self.headers)
        self.assertEqual(response.json()["item"], "Camera")
        self.assertEqual(self.client.delete(url, headers=self.headers).status_code, 200)
        self.assertEqual(self.client.delete(url, headers=self.headers).status_code, 404)

    def test_report_period_currencies_and_safe_csv(self):
        path = "/portal-admin/inventory"
        for changes in ({}, {"currency": "USD", "tax": None, "vendor": "=SUM(A1)"},
                        {"purchase_date": "2026-12-31", "total": "999.00"}):
            response = self.client.post(path + "/purchases", json={**self.purchase, **changes}, headers=self.headers)
            self.assertEqual(response.status_code, 201)
        params = {"start": "2027-01-01", "end": "2027-12-31"}
        report = self.client.get(path + "/report", params=params, headers=self.headers).json()
        self.assertEqual(report["count"], 2)
        self.assertEqual({t["currency"]: t["total"] for t in report["totals"]}, {"CAD": "125.50", "USD": "125.50"})
        self.assertEqual(report["totals"][1]["unknownTax"], 1)
        response = self.client.get(path + "/report.csv", params=params, headers=self.headers)
        rows = list(csv.reader(io.StringIO(response.content.decode("utf-8-sig"))))
        self.assertEqual(len(rows), 3)
        self.assertIn("'=SUM(A1)", [row[1] for row in rows[1:]])
        self.assertEqual(self.client.get(path + "/report", params={"start": "2027-12-31", "end": "2027-01-01"},
                                         headers=self.headers).status_code, 400)
