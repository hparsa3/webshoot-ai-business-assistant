import unittest
from datetime import date, datetime, timezone
from decimal import Decimal
from unittest.mock import patch

from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.database import Base, get_db
from app.main import app
from app.payment_reporting import backfill_payments, payment_report, record_payment
from app.portal_models import PortalProject, PortalUser
from app.teaser_models import PaymentConfirmation, TeaserReview


class PaymentReportingTests(unittest.TestCase):
    def setUp(self):
        self.engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
        Base.metadata.create_all(self.engine)
        self.sessions = sessionmaker(bind=self.engine)
        self.env = patch.dict("os.environ", {"BOOKING_TIMEZONE": "UTC", "ADMIN_API_KEY": "payment-test-key"})
        self.env.start()
        with self.sessions() as db:
            db.add(PortalUser(id="u", name="Client", email="test@example.com", password_hash="unused"))
            db.flush()
            db.add(PortalProject(id="p", user_id="u", name="Wedding", service="both", status="Planning",
                                 target=date(2027, 1, 1), milestone="Brief"))
            db.flush()
            for rid, currency, amount in (("a", "CAD", "125.50"), ("b", "USD", "50.25")):
                db.add(TeaserReview(id=rid, project_id="p", title=rid, filename="video.mp4", amount=Decimal(amount),
                                    currency=currency, status="paid", original=b"", original_size=0,
                                    paid_at=datetime(2027, 1, 15, 12, tzinfo=timezone.utc)))
            db.commit()

    def tearDown(self):
        self.env.stop()
        self.engine.dispose()

    def test_backfill_separates_currencies_and_survives_deletion(self):
        with self.sessions() as db:
            backfill_payments(db)
            db.commit()
            backfill_payments(db)
            db.commit()
            self.assertEqual(len(db.scalars(select(PaymentConfirmation)).all()), 2)
            db.delete(db.get(TeaserReview, "a"))
            db.commit()
            report = payment_report(db, "month", date(2027, 1, 1))
            self.assertEqual({t["currency"]: t["amount"] for t in report["totals"]}, {"CAD": "125.50", "USD": "50.25"})
            self.assertEqual(report["entryCount"], 2)

    def test_confirmation_records_once_and_report_is_staff_only(self):
        with self.sessions() as db:
            review = db.get(TeaserReview, "a")
            review.status = "approved"
            review.paid_at = None
            db.commit()
        def override():
            with self.sessions() as db:
                yield db
        app.dependency_overrides[get_db] = override
        client = TestClient(app)
        headers = {"X-Admin-Key": "payment-test-key"}
        try:
            with patch("app.teaser_api.send_email", return_value=False):
                self.assertEqual(client.post("/portal-admin/teasers/a/confirm-payment", headers=headers).status_code, 200)
                self.assertEqual(client.post("/portal-admin/teasers/a/confirm-payment", headers=headers).status_code, 409)
            self.assertEqual(client.get("/portal-admin/reports/payments").status_code, 401)
            with self.sessions() as db:
                self.assertIsNotNone(db.get(PaymentConfirmation, "a"))
        finally:
            client.close()
            app.dependency_overrides.pop(get_db, None)
