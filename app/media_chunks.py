from collections.abc import Iterator

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from .teaser_models import TeaserChunk

CHUNK_SIZE = 1024 * 1024


def add_chunk(db: Session, review_id: str, kind: str, position: int, content: bytes) -> None:
    db.add(TeaserChunk(review_id=review_id, kind=kind, position=position, content=content))
    db.flush()


def has_chunks(db: Session, review_id: str, kind: str) -> bool:
    return db.scalar(select(TeaserChunk.position).where(
        TeaserChunk.review_id == review_id, TeaserChunk.kind == kind).limit(1)) is not None


def clear_chunks(db: Session, review_id: str, kind: str) -> None:
    db.execute(delete(TeaserChunk).where(TeaserChunk.review_id == review_id, TeaserChunk.kind == kind))


def read_chunks(db: Session, review_id: str, kind: str, start: int, end: int) -> Iterator[bytes]:
    for position in range(start // CHUNK_SIZE, end // CHUNK_SIZE + 1):
        content = db.scalar(select(TeaserChunk.content).where(
            TeaserChunk.review_id == review_id, TeaserChunk.kind == kind, TeaserChunk.position == position))
        if content is None:
            raise RuntimeError("Video chunk is missing.")
        offset = position * CHUNK_SIZE
        yield content[max(0, start - offset):min(len(content), end - offset + 1)]
