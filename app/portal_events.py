import asyncio
import hashlib
import logging
from datetime import datetime, timezone

from sqlalchemy import select

from .portal_models import MessageRead, MessageMetadata, PortalAttachment, PortalMessage, PortalProject, PortalSession, PortalUpdate, PortalUser
from .portal_security import token_hash

logger = logging.getLogger(__name__)
POLL_SECONDS = 5


def snapshot(session_factory, token: str) -> tuple[str, str] | None:
    """Return a scoped change fingerprint, releasing the DB connection immediately."""
    with session_factory() as db:
        session = db.get(PortalSession, token_hash(token))
        if not session:
            return None
        expires = session.expires_at
        if expires.tzinfo is None:
            expires = expires.replace(tzinfo=timezone.utc)
        if expires <= datetime.now(timezone.utc) or not db.get(PortalUser, session.user_id):
            return None
        projects = db.execute(select(
            PortalProject.id, PortalProject.name, PortalProject.service, PortalProject.status,
            PortalProject.target, PortalProject.milestone
        ).where(PortalProject.user_id == session.user_id).order_by(PortalProject.id)).all()
        ids = [p.id for p in projects]
        updates = db.scalars(select(PortalUpdate.id).where(PortalUpdate.project_id.in_(ids))
                             .order_by(PortalUpdate.id)).all() if ids else []
        messages = db.execute(select(PortalMessage.id, PortalMessage.text, MessageMetadata.pinned, MessageMetadata.edited_at)
                              .outerjoin(MessageMetadata, MessageMetadata.message_id == PortalMessage.id)
                              .where(PortalMessage.project_id.in_(ids)).order_by(PortalMessage.id)).all() if ids else []
        files = db.scalars(select(PortalAttachment.id).where(PortalAttachment.project_id.in_(ids))
                           .order_by(PortalAttachment.id)).all() if ids else []
        reads = db.scalars(select(MessageRead.message_id).where(MessageRead.user_id == session.user_id)
                           .order_by(MessageRead.message_id)).all()
        fingerprint = hashlib.sha256(repr((projects, updates, messages, files, reads)).encode()).hexdigest()
        return session.user_id, fingerprint


async def event_stream(request, session_factory, token: str, initial: tuple[str, str]):
    previous = initial
    # A ready event also refreshes the client after a reconnect.
    yield "retry: 5000\nevent: ready\ndata: {}\n\n"
    while not await request.is_disconnected():
        await asyncio.sleep(POLL_SECONDS)
        try:
            current = await asyncio.to_thread(snapshot, session_factory, token)
        except Exception:
            logger.exception("Portal event snapshot failed")
            return  # EventSource reconnects with a fresh session.
        if current is None or current[0] != initial[0]:
            yield "event: expired\ndata: {}\n\n"
            return
        if current != previous:
            previous = current
            yield "event: change\ndata: {}\n\n"
        else:
            yield ": keep-alive\n\n"
