import unittest
from datetime import datetime, timezone
from types import SimpleNamespace

from app.calendar_export import calendar_document, escape_text


class CalendarExportTests(unittest.TestCase):
    def test_calendar_uses_utc_and_escapes_and_folds_text(self):
        project = SimpleNamespace(id="project-1", name="Wedding, reception; " + "ع" * 80)
        booking = SimpleNamespace(starts_at=datetime(2027, 6, 1, 15, 30), timezone_name="America/Toronto")
        result = calendar_document([(project, booking)], datetime(2027, 1, 1, tzinfo=timezone.utc))
        self.assertIn("DTSTART:20270601T153000Z", result)
        self.assertIn("UID:project-1@webshootco.com", result)
        self.assertIn("SUMMARY:Wedding\\, reception\\; ", result)
        self.assertTrue(all(len(line.encode("utf-8")) <= 75 for line in result.split("\r\n")))
        self.assertTrue(result.endswith("END:VCALENDAR\r\n"))
        self.assertEqual(escape_text("a\nb\\c"), "a\\nb\\\\c")

    def test_empty_calendar_is_valid(self):
        self.assertNotIn("BEGIN:VEVENT", calendar_document([]))
