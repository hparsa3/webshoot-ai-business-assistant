"""Opt-in, durable email notifications for newly created portal messages."""
import logging
import os
from datetime import datetime, timedelta, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from .database import SessionLocal
from .mail import portal_base, send_mail
from .portal_models import MessageEmailJob, PortalMessage, PortalProject, PortalUser

logger = logging.getLogger(__name__)


def enabled() -> bool:
    return os.getenv("MESSAGE_EMAIL_NOTIFICATIONS", "").strip().lower() == "true"


def enqueue_message_email(db: Session, message: PortalMessage):
    if not enabled():
        return
    project = db.get(PortalProject, message.project_id)
    if not project:
        return
    if message.author == "You":
        recipient = os.getenv("TEAM_NOTIFICATION_EMAIL", "").strip()
        audience = "team"
    else:
        user = db.get(PortalUser, project.user_id)
        recipient = user.email if user else ""
        audience = "client"
    if recipient:
        db.add(MessageEmailJob(message_id=message.id, recipient=recipient, audience=audience,
                               project_id=project.id, next_attempt_at=datetime.now(timezone.utc)))


def deliver_one(session_factory=SessionLocal) -> bool:
    if not enabled():
        return False
    with session_factory() as db:
        job = db.scalar(select(MessageEmailJob).where(
            MessageEmailJob.state == "pending", MessageEmailJob.next_attempt_at <= datetime.now(timezone.utc)
        ).order_by(MessageEmailJob.next_attempt_at).limit(1).with_for_update(skip_locked=True))
        if not job:
            return False
        # A cleared conversation or deleted project must not trigger a stale notification.
        if not db.get(PortalMessage, job.message_id) or not db.get(PortalProject, job.project_id):
            job.state = "cancelled"
            db.commit()
            return True
        base = portal_base()
        link = base + ("/#/team/messages" if job.audience == "team" else "/#/messages/" + job.project_id)
        subject = "Webshoot Inc. — new portal message"
        body = "A new message is available in your Webshoot portal. Sign in to view it:\n" + link
        try:
            sent = send_mail(job.recipient, subject, body)
        except Exception:
            logger.warning("Portal message notification delivery failed")
            sent = False
        job.attempts += 1
        if sent:
            job.state = "sent"
        elif job.attempts >= 3:
            job.state = "failed"
        else:
            job.next_attempt_at = datetime.now(timezone.utc) + timedelta(minutes=5 * job.attempts)
        db.commit()
        return True


def notification_loop(stop):
    while not stop.is_set():
        try:
            if deliver_one():
                continue
        except Exception:
            logger.exception("Portal notification worker failed")
        stop.wait(15)
