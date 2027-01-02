import unittest
from datetime import date, datetime, timezone
from unittest.mock import patch

from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.database import Base, get_db
from app.main import app
from app.portal_models import PortalUser, PortalProject, ProjectBooking, ProjectReportEvent
from app.project_status import change_project_status
from app.reporting import backfill_report_history, make_report, record_created, period_bounds


class ReportingTests(unittest.TestCase):
    def setUp(self):
        self.engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
        Base.metadata.create_all(self.engine)
        self.sessions = sessionmaker(bind=self.engine)
        self.zone = patch.dict("os.environ", {"BOOKING_TIMEZONE": "UTC", "ADMIN_API_KEY": "report-test-key"})
        self.zone.start()
        with self.sessions() as db:
            db.add(PortalUser(id="u", name="Client", email="test@example.com", password_hash="unused"))
            db.flush()
            project = PortalProject(id="p", user_id="u", name="Wedding", service="both", status="Planning",
                                    target=date(2027, 1, 1), milestone="Brief", created_at=datetime(2027, 1, 1, tzinfo=timezone.utc))
            db.add(project)
            record_created(db, project)
            db.add(ProjectBooking(project_id="p", starts_at=datetime(2027, 2, 1, tzinfo=timezone.utc), timezone_name="UTC"))
            db.commit()

    def tearDown(self):
        self.zone.stop()
        self.engine.dispose()

    def test_periods_and_backfill_are_idempotent(self):
        self.assertEqual(period_bounds("week", date(2027, 1, 1)), (date(2026, 12, 28), date(2027, 1, 4)))
        self.assertEqual(period_bounds("month", date(2028, 2, 29)), (date(2028, 2, 1), date(2028, 3, 1)))
        with self.sessions() as db:
            change_project_status(db.get(PortalProject, "p"), "Completed", db)
            db.commit()
            backfill_report_history(db)
            db.commit()
            backfill_report_history(db)
            db.commit()
            self.assertEqual(len(db.scalars(select(ProjectReportEvent)).all()), 2)
            report = make_report(db, "year", date(2027, 1, 1))
            self.assertEqual(report["totals"]["created"], 1)
            self.assertEqual(len(report["series"]), 12)

    def test_cancellation_releases_booking_and_is_reported(self):
        with self.sessions() as db:
            project = db.get(PortalProject, "p")
            change_project_status(project, "Cancelled", db)
            db.commit()
            self.assertIsNone(db.get(ProjectBooking, "p"))
            report = make_report(db, "day", datetime.now(timezone.utc).date())
            self.assertEqual(report["totals"]["cancelled"], 1)
            self.assertEqual(report["totals"]["booking_released"], 1)
            self.assertEqual(len(report["series"]), 24)

    def test_report_requires_staff_access(self):
        def override():
            with self.sessions() as db:
                yield db
        app.dependency_overrides[get_db] = override
        client = TestClient(app)
        try:
            self.assertEqual(client.get("/portal-admin/reports").status_code, 401)
            response = client.get("/portal-admin/reports?period=month&anchor=2027-01-01", headers={"X-Admin-Key": "report-test-key"})
            self.assertEqual(response.status_code, 200)
            self.assertEqual(response.json()["totals"]["created"], 1)
            self.assertEqual(client.get("/portal-admin/reports?period=invalid", headers={"X-Admin-Key": "report-test-key"}).status_code, 422)
        finally:
            client.close()
            app.dependency_overrides.pop(get_db, None)
