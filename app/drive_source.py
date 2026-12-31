"""Import link-shared MP4 files through the Google Drive API."""

import os
import re
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import parse_qs, urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

from .media_chunks import CHUNK_SIZE, add_chunk, clear_chunks
from .teaser_models import TeaserDriveSource, TeaserReview

TOKEN = re.compile(r"[A-Za-z0-9_-]{10,200}")


class DriveImportError(Exception):
    """An error safe to show to the team."""


def parse_drive_link(url: str) -> tuple[str, str | None]:
    try:
        parts = urlsplit(url.strip())
        if parts.scheme != "https" or parts.netloc.lower() != "drive.google.com":
            raise ValueError
        query = parse_qs(parts.query)
        match = re.fullmatch(r"/file/d/([A-Za-z0-9_-]+)(?:/(?:view|preview|edit))?/?", parts.path)
        if match:
            file_id = match.group(1)
        elif parts.path in ("/open", "/uc") and len(query.get("id", [])) == 1:
            file_id = query["id"][0]
        else:
            raise ValueError
        keys = query.get("resourcekey", [])
        if len(keys) > 1 or not TOKEN.fullmatch(file_id) or (keys and not TOKEN.fullmatch(keys[0])):
            raise ValueError
        return file_id, keys[0] if keys else None
    except ValueError:
        raise ValueError("Enter a Google Drive file link, such as https://drive.google.com/file/d/FILE_ID/view.") from None


def drive_configured() -> bool:
    key = os.getenv("GOOGLE_DRIVE_API_KEY", "").strip()
    return bool(key and not key.startswith("replace_"))


class GoogleRedirects(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        target = urlsplit(newurl)
        host = (target.hostname or "").lower()
        if target.scheme != "https" or not (host.endswith(".googleusercontent.com") or host.endswith(".googleapis.com")):
            raise DriveImportError("Google Drive returned an unexpected redirect.")
        # The redirected URL is signed. Never forward the API or resource key.
        return Request(newurl, headers={"User-Agent": "Webshoot-Portal/1.0"})


def fetch_drive_file(file_id: str, resource_key: str | None, destination: Path) -> None:
    if not drive_configured():
        raise DriveImportError("Set GOOGLE_DRIVE_API_KEY on the server.")
    headers = {"X-Goog-Api-Key": os.environ["GOOGLE_DRIVE_API_KEY"].strip(), "User-Agent": "Webshoot-Portal/1.0"}
    if resource_key:
        headers["X-Goog-Drive-Resource-Keys"] = file_id + "/" + resource_key
    request = Request("https://www.googleapis.com/drive/v3/files/" + file_id + "?alt=media", headers=headers)
    try:
        with build_opener(GoogleRedirects()).open(request, timeout=60) as response, destination.open("wb") as output:
            first = response.read(12)
            if len(first) < 12 or first[4:8] != b"ftyp":
                raise DriveImportError("The Drive file is not an MP4 video.")
            output.write(first)
            while chunk := response.read(CHUNK_SIZE):
                output.write(chunk)
    except HTTPError as exc:
        if exc.code in (403, 404):
            raise DriveImportError("Drive access denied or file unavailable. Check link sharing and API key restrictions.") from None
        raise DriveImportError(f"Google Drive returned HTTP {exc.code}.") from None
    except (URLError, TimeoutError, OSError):
        raise DriveImportError("Could not download the Drive file. Check connectivity and retry.") from None


def import_drive_original(session_factory, review_id: str, destination: Path) -> None:
    with session_factory() as db:
        source = db.get(TeaserDriveSource, review_id)
        review = db.get(TeaserReview, review_id)
        if not source or not review or review.status != "processing" or review.original_size:
            return
        file_id, resource_key = source.file_id, source.resource_key
    fetch_drive_file(file_id, resource_key, destination)
    with session_factory() as db:
        review = db.get(TeaserReview, review_id)
        source = db.get(TeaserDriveSource, review_id)
        if not review or review.status != "processing" or review.original_size:
            return
        clear_chunks(db, review_id, "original")
        with destination.open("rb") as file:
            position = 0
            while chunk := file.read(CHUNK_SIZE):
                add_chunk(db, review_id, "original", position, chunk)
                position += 1
        review.original_size = destination.stat().st_size
        if source:
            source.error = None
        db.commit()
