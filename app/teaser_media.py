import logging
import subprocess
import tempfile
from pathlib import Path

from .database import SessionLocal
from .media_chunks import CHUNK_SIZE, add_chunk, clear_chunks, has_chunks, read_chunks
from .teaser_models import TeaserReview

logger = logging.getLogger(__name__)
LOGO = Path(__file__).resolve().parent / "static/images/webshoot-inc-logo.png"


def make_preview(review_id: str) -> None:
    import imageio_ffmpeg

    try:
        with tempfile.TemporaryDirectory() as directory:
            source = Path(directory) / "source.mp4"
            output = Path(directory) / "preview.mp4"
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
            filters = ("[0:v]scale=w='min(1280,iw)':h=-2[base];"
                       "[1:v]scale=160:-1,format=rgba,colorchannelmixer=aa=0.55[mark];"
                       "[base][mark]overlay=(W-w)/2:(H-h)/2:shortest=1[out]")
            subprocess.run([imageio_ffmpeg.get_ffmpeg_exe(), "-nostdin", "-loglevel", "error", "-y",
                            "-i", str(source), "-loop", "1", "-i", str(LOGO), "-filter_complex_threads", "1",
                            "-filter_complex", filters, "-map", "[out]", "-map", "0:a?", "-c:v", "libx264",
                            "-preset", "veryfast", "-crf", "26", "-threads", "2", "-c:a", "aac",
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
                    db.commit()
    except Exception:
        logger.exception("Teaser preview processing failed for %s", review_id)
        with SessionLocal() as db:
            review = db.get(TeaserReview, review_id)
            if review and review.status == "processing":
                review.status = "failed"
                db.commit()
