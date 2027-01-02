import unittest
from datetime import datetime, timezone
from unittest.mock import patch

from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.database import Base, get_db
from app.main import app
from app.opportunity_agent import Opportunity
from app.opportunity_schedule import Schedule, ScheduleRun, run_scheduled_discovery


class ScheduleTests(unittest.TestCase):
    def setUp(self):
        self.engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
        Base.metadata.create_all(self.engine)
        self.sessions = sessionmaker(bind=self.engine)
        def override():
            with self.sessions() as db:
                yield db
        self.env = patch.dict("os.environ", {"ADMIN_API_KEY": "schedule-test", "OPENAI_API_KEY": "test"})
        self.env.start()
        app.dependency_overrides[get_db] = override
        self.client = TestClient(app)
        self.headers = {"X-Admin-Key": "schedule-test"}
        self.instant = datetime(2027, 6, 1, 15, 0, tzinfo=timezone.utc)

    def tearDown(self):
        self.client.close()
        app.dependency_overrides.pop(get_db, None)
        self.env.stop()
        self.engine.dispose()

    def enable(self):
        response = self.client.put("/portal-admin/opportunity-schedule", headers=self.headers, json={"enabled": True})
        self.assertEqual(response.status_code, 200, response.text)

    def test_opt_in_validation_and_one_run_per_day(self):
        path = "/portal-admin/opportunity-schedule"
        self.assertEqual(self.client.get(path).status_code, 401)
        self.assertFalse(self.client.get(path, headers=self.headers).json()["settings"]["enabled"])
        self.assertFalse(run_scheduled_discovery(self.sessions, self.instant))
        self.assertEqual(self.client.put(path, headers=self.headers, json={"timezone_name": "Invalid/Zone"}).status_code, 422)
        self.enable()
        source = {"title": "Video RFP", "url": "https://example.com/1", "brief": "Video production"}
        assessment = {"fit": "high", "needs": [], "evidence": [], "gaps": [], "next_step": "Review", "outreach_draft": ""}
        with patch("app.opportunity_schedule.search_sources", return_value=[source]) as search, \
             patch("app.opportunity_schedule.assess_sources", return_value=[{"source": source, "assessment": assessment}]) as assess:
            self.assertFalse(run_scheduled_discovery(self.sessions, self.instant.replace(hour=12)))
            self.assertTrue(run_scheduled_discovery(self.sessions, self.instant))
            self.assertFalse(run_scheduled_discovery(self.sessions, self.instant))
            self.assertEqual(search.call_count, 1)
            self.assertEqual(assess.call_count, 1)
            self.assertTrue(run_scheduled_discovery(self.sessions, self.instant.replace(day=2)))
            self.assertEqual(assess.call_count, 1)
        with self.sessions() as db:
            self.assertEqual(len(db.scalars(select(Opportunity)).all()), 1)
            self.assertEqual(len(db.scalars(select(ScheduleRun)).all()), 2)
        runs = self.client.get(path, headers=self.headers).json()["runs"]
        self.assertEqual(sorted(r["savedCount"] for r in runs), [0, 1])

    def test_disabled_during_search_does_not_save(self):
        self.enable()
        def disable(*args):
            with self.sessions() as db:
                db.get(Schedule, 1).enabled = False
                db.commit()
            return [{"title": "RFP", "url": "https://example.com", "brief": "Video"}]
        with patch("app.opportunity_schedule.search_sources", side_effect=disable), \
             patch("app.opportunity_schedule.assess_sources") as assess:
            self.assertTrue(run_scheduled_discovery(self.sessions, self.instant))
            assess.assert_not_called()
        with self.sessions() as db:
            self.assertEqual(db.scalar(select(ScheduleRun)).state, "cancelled")
            self.assertEqual(db.scalars(select(Opportunity)).all(), [])
