import logging
import hashlib
import queue
import subprocess
import tempfile
import threading
from contextlib import contextmanager
from pathlib import Path

from sqlalchemy import text

from .database import SessionLocal, engine
from .media_chunks import CHUNK_SIZE, add_chunk, clear_chunks, has_chunks, read_chunks
from .teaser_models import TeaserDriveSource, TeaserReview
from .portal_models import PortalProject
from .project_status import change_project_status
from .drive_source import DriveImportError, import_drive_original

logger = logging.getLogger(__name__)
LOGO = Path(__file__).resolve().parent / "static/images/webshoot-inc-logo.png"
_active = set()
_active_lock = threading.Lock()
_preview_jobs: queue.Queue[str | None] = queue.Queue()


@contextmanager
def preview_lock(review_id: str):
    with _active_lock:
        already_active = review_id in _active
        if not already_active:
            _active.add(review_id)
    if already_active:
        yield False
        return
    try:
        if engine.dialect.name != "postgresql":
            yield True
            return
        lock_id = int.from_bytes(hashlib.blake2b(review_id.encode(), digest_size=8).digest(), "big", signed=True)
        with engine.connect().execution_options(isolation_level="AUTOCOMMIT") as connection:
            acquired = connection.scalar(text("SELECT pg_try_advisory_lock(:id)"), {"id": lock_id})
            try:
                yield bool(acquired)
            finally:
                if acquired:
                    connection.execute(text("SELECT pg_advisory_unlock(:id)"), {"id": lock_id})
    finally:
        with _active_lock:
            _active.discard(review_id)


def make_preview(review_id: str) -> None:
    with preview_lock(review_id) as acquired:
        if acquired:
            _make_preview(review_id)


def preview_recovery_loop(stop: threading.Event) -> None:
    while not stop.is_set():
        try:
            review_id = _preview_jobs.get(timeout=1)
        except queue.Empty:
            continue
        if review_id is None or stop.is_set():
            return
        try:
            make_preview(review_id)
        except Exception:
            logger.exception("Could not process queued teaser %s", review_id)


def wake_previews(review_id: str | None = None) -> None:
    _preview_jobs.put(review_id)


def _make_preview(review_id: str) -> None:

    try:
        import imageio_ffmpeg

        with tempfile.TemporaryDirectory() as directory:
            source = Path(directory) / "source.mp4"
            output = Path(directory) / "preview.mp4"
            import_drive_original(SessionLocal, review_id, source)
            with SessionLocal() as db:
                review = db.get(TeaserReview, review_id)
                if not review or review.status != "processing":
                    return
                with source.open("wb") as file:
                    if has_chunks(db, review_id, "original"):
                        for chunk in read_chunks(db, review_id, "original", 0, review.original_size - 1):
                            file.write(chunk)
                    else:
                        file.write(review.original)
            filters = ("[0:v]scale=w='min(960,iw)':h=-2[base];"
                       "[1:v]scale=160:-1,format=rgba,colorchannelmixer=aa=0.55[mark];"
                       "[base][mark]overlay=(W-w)/2:(H-h)/2:eof_action=repeat:repeatlast=1[out]")
            subprocess.run([imageio_ffmpeg.get_ffmpeg_exe(), "-nostdin", "-loglevel", "error", "-y",
                            "-threads", "1", "-i", str(source), "-threads", "1", "-i", str(LOGO), "-filter_complex_threads", "1",
                            "-filter_complex", filters, "-map", "[out]", "-map", "0:a?", "-c:v", "libx264",
                            "-preset", "ultrafast", "-crf", "28", "-threads", "1", "-c:a", "aac",
                            "-movflags", "+faststart", str(output)], check=True,
                           stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
            with SessionLocal() as db:
                review = db.get(TeaserReview, review_id)
                if review and review.status == "processing":
                    clear_chunks(db, review_id, "preview")
                    with output.open("rb") as file:
                        position = 0
                        while chunk := file.read(CHUNK_SIZE):
                            add_chunk(db, review_id, "preview", position, chunk)
                            position += 1
                    review.preview, review.preview_size, review.status = b"", output.stat().st_size, "review"
                    project = db.get(PortalProject, review.project_id)
                    if project and project.status != "Completed":
                        change_project_status(project, "Awaiting feedback", db)
                    db.commit()
    except Exception as exc:
        if isinstance(exc, DriveImportError):
            logger.warning("Drive import failed for %s: %s", review_id, exc)
        else:
            logger.exception("Teaser preview processing failed for %s", review_id)
        with SessionLocal() as db:
            review = db.get(TeaserReview, review_id)
            if review and review.status == "processing":
                review.status = "failed"
                drive = db.get(TeaserDriveSource, review_id)
                if drive:
                    drive.error = str(exc) if isinstance(exc, DriveImportError) else "Preview processing failed. Retry or check server logs."
                db.commit()
