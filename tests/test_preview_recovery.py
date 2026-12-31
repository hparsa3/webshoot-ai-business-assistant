import unittest
import queue
import threading
from types import SimpleNamespace
from unittest.mock import patch

from app.teaser_media import make_preview, preview_lock, preview_recovery_loop, wake_previews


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

    def test_only_explicitly_queued_previews_are_processed(self):
        jobs = queue.Queue()
        stop = threading.Event()
        with patch("app.teaser_media._preview_jobs", jobs), patch("app.teaser_media.make_preview", side_effect=lambda _: stop.set()) as process:
            wake_previews("review")
            preview_recovery_loop(stop)
            process.assert_called_once_with("review")


if __name__ == "__main__":
    unittest.main()
