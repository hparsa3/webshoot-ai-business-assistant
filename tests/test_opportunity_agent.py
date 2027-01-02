import unittest
from types import SimpleNamespace
from unittest.mock import patch

from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.database import Base, get_db
from app.main import app
from app.opportunity_agent import ensure_opportunity_columns, provider_failure, search_sources
from sqlalchemy import text

ASSESSMENT = {"fit": "high", "needs": ["Video"], "evidence": ["Video production"],
              "gaps": ["Budget unknown"], "next_step": "Review brief", "outreach_draft": "Hello"}


class OpportunityTests(unittest.TestCase):
    def setUp(self):
        self.engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
        Base.metadata.create_all(self.engine)
        sessions = sessionmaker(bind=self.engine)
        def override():
            with sessions() as db:
                yield db
        self.env = patch.dict("os.environ", {"ADMIN_API_KEY": "test-key", "OPENAI_API_KEY": ""})
        self.env.start()
        app.dependency_overrides[get_db] = override
        self.client = TestClient(app)
        self.headers = {"X-Admin-Key": "test-key"}

    def tearDown(self):
        self.client.close()
        app.dependency_overrides.pop(get_db, None)
        self.env.stop()
        self.engine.dispose()

    def test_saved_pipeline_and_validation(self):
        source = {"title": "Video contract", "url": "https://example.com/rfp", "brief": "Video production"}
        path = "/portal-admin/opportunities"
        self.assertEqual(self.client.get(path).status_code, 401)
        self.assertEqual(self.client.post(path + "/search", json={"query": "Montreal"}, headers=self.headers).status_code, 503)
        self.assertEqual(self.client.post(path, json={**source, "url": "javascript:alert(1)",
                                                     "assessment": ASSESSMENT}, headers=self.headers).status_code, 422)
        response = self.client.post(path, json={**source, "assessment": ASSESSMENT}, headers=self.headers)
        self.assertEqual(response.status_code, 201)
        id = response.json()["id"]
        self.assertEqual(self.client.post(path, json={**source, "assessment": ASSESSMENT}, headers=self.headers).status_code, 409)
        response = self.client.patch(path + "/" + id, json={"stage": "proposal", "notes": "Review",
            "outreach_draft": "Edited", "follow_up_date": "2027-06-12", "follow_up_action": "Call client"}, headers=self.headers)
        self.assertEqual(response.json()["assessment"]["outreach_draft"], "Edited")
        self.assertEqual(response.json()["followUpDate"], "2027-06-12")
        self.assertEqual(response.json()["followUpAction"], "Call client")
        self.assertEqual(self.client.get(path, headers=self.headers).json()[0]["stage"], "proposal")
        response = self.client.patch(path + "/" + id, json={"stage": "proposal", "follow_up_date": None}, headers=self.headers)
        self.assertIsNone(response.json()["followUpDate"])
        self.assertEqual(response.json()["followUpAction"], "Call client")
        self.assertEqual(self.client.patch(path + "/" + id, json={"stage": "proposal", "follow_up_date": "invalid"},
                                           headers=self.headers).status_code, 422)

    def test_existing_opportunities_survive_follow_up_migration(self):
        engine = create_engine("sqlite://")
        try:
            with engine.begin() as connection:
                connection.execute(text("CREATE TABLE sales_opportunities (id TEXT PRIMARY KEY)"))
                connection.execute(text("INSERT INTO sales_opportunities VALUES ('existing')"))
                ensure_opportunity_columns(connection)
                ensure_opportunity_columns(connection)
                row = connection.execute(text("SELECT id, follow_up_date, follow_up_action FROM sales_opportunities")).one()
                self.assertEqual(tuple(row), ("existing", None, ""))
        finally:
            engine.dispose()

    def test_search_uses_cited_sources(self):
        annotation = SimpleNamespace(type="url_citation", url="https://example.com/rfp", title="RFP",
                                     start_index=6, end_index=10)
        part = SimpleNamespace(type="output_text", text="Video [1]", annotations=[annotation])
        response = SimpleNamespace(output=[SimpleNamespace(type="message", content=[part])])
        with patch.dict("os.environ", {"OPENAI_API_KEY": "test"}), patch("openai.OpenAI") as client:
            client.return_value.responses.create.return_value = response
            sources = search_sources("video contracts", "video")
        self.assertEqual(sources[0]["url"], "https://example.com/rfp")
        self.assertEqual(sources[0]["title"], "RFP")

    def test_provider_errors_are_actionable_without_exposing_secrets(self):
        for status, expected in ((401, 502), (404, 502), (429, 503), (400, 502)):
            error = Exception("secret credential")
            error.status_code = status
            failure = provider_failure(error, "search")
            self.assertEqual(failure.status_code, expected)
            self.assertNotIn("secret credential", failure.detail)
