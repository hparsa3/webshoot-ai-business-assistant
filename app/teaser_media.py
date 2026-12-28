import logging
import subprocess
import tempfile
from pathlib import Path

from .database import SessionLocal
from .teaser_models import TeaserReview

logger = logging.getLogger(__name__)
LOGO = Path(__file__).resolve().parent / "static/images/webshoot-inc-logo.png"


def make_preview(review_id: str) -> None:
    import imageio_ffmpeg

    try:
        with SessionLocal() as db:
            review = db.get(TeaserReview, review_id)
            if not review or review.status != "processing":
                return
            original = review.original
        with tempfile.TemporaryDirectory() as directory:
            source = Path(directory) / "source.mp4"
            output = Path(directory) / "preview.mp4"
            source.write_bytes(original)
            del original
            filters = ("[0:v]scale=w='min(1280,iw)':h=-2[base];"
                       "[1:v]scale=160:-1,format=rgba,colorchannelmixer=aa=0.55[mark];"
                       "[base][mark]overlay=(W-w)/2:(H-h)/2:shortest=1[out]")
            subprocess.run([imageio_ffmpeg.get_ffmpeg_exe(), "-nostdin", "-loglevel", "error", "-y",
                            "-i", str(source), "-loop", "1", "-i", str(LOGO), "-filter_complex_threads", "1",
                            "-filter_complex", filters, "-map", "[out]", "-map", "0:a?", "-c:v", "libx264",
                            "-preset", "veryfast", "-crf", "26", "-threads", "2", "-c:a", "aac",
                            "-movflags", "+faststart", str(output)], check=True, timeout=900,
                           stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
            preview = output.read_bytes()
        with SessionLocal() as db:
            review = db.get(TeaserReview, review_id)
            if review and review.status == "processing":
                review.preview, review.preview_size, review.status = preview, len(preview), "review"
                db.commit()
    except Exception:
        logger.exception("Teaser preview processing failed for %s", review_id)
        with SessionLocal() as db:
            review = db.get(TeaserReview, review_id)
            if review and review.status == "processing":
                review.status = "failed"
                db.commit()
