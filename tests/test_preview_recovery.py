import unittest
from types import SimpleNamespace
from unittest.mock import patch

from app.teaser_media import make_preview, preview_lock, recover_previews


class PreviewRecoveryTests(unittest.TestCase):
    def test_duplicate_preview_is_skipped(self):
        engine = SimpleNamespace(dialect=SimpleNamespace(name="sqlite"))
        with patch("app.teaser_media.engine", engine), patch("app.teaser_media._make_preview") as process:
            with preview_lock("review") as acquired:
                self.assertTrue(acquired)
                make_preview("review")
            process.assert_not_called()
            make_preview("review")
            process.assert_called_once_with("review")

    def test_pending_previews_are_recovered(self):
        with patch("app.teaser_media.SessionLocal") as session, patch("app.teaser_media.make_preview") as process:
            session.return_value.__enter__.return_value.scalars.return_value = ["first", "second"]
            recover_previews()
            self.assertEqual([call.args[0] for call in process.call_args_list], ["first", "second"])


if __name__ == "__main__":
    unittest.main()
