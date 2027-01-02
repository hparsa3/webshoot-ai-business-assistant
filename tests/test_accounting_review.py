import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.database import Base, get_db
from app.main import app


class AccountingReviewTests(unittest.TestCase):
    def setUp(self):
        self.engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
        Base.metadata.create_all(self.engine)
        sessions = sessionmaker(bind=self.engine)
        def override():
            with sessions() as db:
                yield db
        self.env = patch.dict("os.environ", {"ADMIN_API_KEY": "review-test-key"})
        self.env.start()
        app.dependency_overrides[get_db] = override
        self.client = TestClient(app)
        self.headers = {"X-Admin-Key": "review-test-key"}

    def tearDown(self):
        self.client.close()
        app.dependency_overrides.pop(get_db, None)
        self.env.stop()
        self.engine.dispose()

    def test_review_is_scoped_and_reports_missing_records(self):
        entry = dict(purchase_date="2027-02-01", vendor="Shop", item="Camera", category="Equipment",
                     quantity=1, total="100.00", currency="CAD")
        response = self.client.post("/portal-admin/inventory/entries", json=entry, headers=self.headers)
        self.assertEqual(response.status_code, 201)
        self.client.post("/portal-admin/bank/import", json={"account": "CAD", "csv":
            "date,description,amount,reference\n2027-02-02,Shop,-100.00,ref1\n"}, headers=self.headers)
        path = "/portal-admin/accountant/review?start=2027-01-01&end=2027-12-31"
        self.assertEqual(self.client.get(path).status_code, 401)
        review = self.client.get(path, headers=self.headers).json()
        self.assertEqual(review["entryCount"], 1)
        self.assertIn("Original document not attached", review["entries"][0]["issues"])
        self.assertEqual(len(review["unmatchedBank"]), 1)
        pdf = self.client.get(path.replace("/review?", "/review.pdf?"), headers=self.headers)
        self.assertTrue(pdf.content.startswith(b"%PDF-"))
        self.assertEqual(self.client.get(path.replace("2027-01-01", "2028-01-01"),
                                         headers=self.headers).status_code, 400)
        self.client.delete("/portal-admin/inventory/entries/" + response.json()["id"], headers=self.headers)
        self.assertEqual(self.client.get(path, headers=self.headers).json()["entryCount"], 0)
