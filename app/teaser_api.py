import hashlib
import os
import re
import secrets
from contextlib import ExitStack
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from urllib.parse import quote

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from .database import get_db
from .mail import send_mail
from .media_chunks import CHUNK_SIZE, add_chunk, has_chunks, read_chunks
from .portal_api import current_user, mutation_guard, utc_timestamp
from .project_status import change_project_status
from .payment_reporting import record_payment
from .portal_models import (MessageImage, MessageRead, TeamMessageRead, MessageMetadata, MessageEmailJob, PortalAttachment, PortalMessage, PortalProject, PortalUpdate, PortalUser, ProjectBooking)
from .booking import lock_booking_schedule
from .teaser_media import preview_lock, wake_previews
from .teaser_models import TeaserChunk, TeaserDriveSource, TeaserReview
from .drive_source import drive_configured, parse_drive_link

router = APIRouter(prefix="/portal-api", tags=["teaser review"])
staff = APIRouter(prefix="/portal-admin", tags=["team teasers"])
TRANSFER_EMAIL = os.getenv("TRANSFER_EMAIL", "webshootco@gmail.com")


def digest(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def review_data(r: TeaserReview, db: Session) -> dict:
    project = db.get(PortalProject, r.project_id)
    return {"id": r.id, "projectId": r.project_id, "projectName": project.name if project else "",
            "title": r.title, "status": r.status, "createdAt": utc_timestamp(r.created_at),
            "approvedAt": utc_timestamp(r.approved_at), "paidAt": utc_timestamp(r.paid_at),
            "feedback": r.feedback, "amount": str(r.amount) if r.status in ("approved", "paid") else None,
            "currency": r.currency if r.status in ("approved", "paid") else None,
            "transferEmail": TRANSFER_EMAIL if r.status in ("approved", "paid") else None}


def own_review(db: Session, review_id: str, user: PortalUser, lock: bool = False) -> TeaserReview:
    q = select(TeaserReview).join(PortalProject, TeaserReview.project_id == PortalProject.id).where(
        TeaserReview.id == review_id, PortalProject.user_id == user.id)
    r = db.scalar(q.with_for_update() if lock else q)
    if not r:
        raise HTTPException(404, "Teaser not found.")
    return r


def staff_review(db: Session, review_id: str, lock: bool = False) -> TeaserReview:
    q = select(TeaserReview).where(TeaserReview.id == review_id)
    r = db.scalar(q.with_for_update() if lock else q)
    if not r:
        raise HTTPException(404, "Teaser not found.")
    return r


class Feedback(BaseModel):
    text: str = Field(min_length=1, max_length=4000)


class Delivery(BaseModel):
    token: str = Field(min_length=32, max_length=128)


class DriveTeaser(BaseModel):
    title: str = Field(min_length=1, max_length=150)
    amount: Decimal = Field(gt=0, max_digits=12, decimal_places=2)
    currency: str = Field(min_length=3, max_length=3)
    url: str = Field(min_length=1, max_length=2048)


@staff.get("/projects/{project_id}/teasers")
def list_staff(project_id: str, db: Session = Depends(get_db)):
    if not db.get(PortalProject, project_id):
        raise HTTPException(404, "Project not found.")
    rows = db.scalars(select(TeaserReview).where(TeaserReview.project_id == project_id)
                      .order_by(TeaserReview.created_at.desc())).all()
    result = []
    for r in rows:
        source = db.get(TeaserDriveSource, r.id)
        result.append({**review_data(r, db), "sourceType": "drive" if source else "upload",
                       "processingError": source.error if source else None})
    return result


@staff.post("/projects/{project_id}/teasers/drive")
def import_drive(project_id: str, body: DriveTeaser, db: Session = Depends(get_db)):
    if not db.get(PortalProject, project_id):
        raise HTTPException(404, "Project not found.")
    if not body.title.strip() or not re.fullmatch(r"[A-Z]{3}", body.currency):
        raise HTTPException(400, "Enter a title and a three-letter uppercase currency code.")
    try:
        file_id, resource_key = parse_drive_link(body.url)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from None
    if not drive_configured():
        raise HTTPException(503, "Google Drive import is not configured. Set GOOGLE_DRIVE_API_KEY on the server.")
    r = TeaserReview(project_id=project_id, title=body.title.strip(), filename="teaser.mp4",
                     amount=body.amount, currency=body.currency, original=b"", original_size=0)
    db.add(r)
    db.flush()
    db.add(TeaserDriveSource(review_id=r.id, file_id=file_id, resource_key=resource_key))
    db.commit()
    db.refresh(r)
    wake_previews(r.id)
    return review_data(r, db)


@staff.post("/projects/{project_id}/teasers")
async def upload(project_id: str, request: Request,
                 title: str = Query(min_length=1, max_length=150),
                 amount: Decimal = Query(gt=0, max_digits=12, decimal_places=2),
                 currency: str = Query(min_length=3, max_length=3),
                 db: Session = Depends(get_db)):
    if not db.get(PortalProject, project_id):
        raise HTTPException(404, "Project not found.")
    if not re.fullmatch(r"[A-Z]{3}", currency) or not title.strip():
        raise HTTPException(400, "Enter a title and a three-letter uppercase currency code.")
    r = TeaserReview(project_id=project_id, title=title.strip(), filename="teaser.mp4",
                     amount=amount, currency=currency, original=b"", original_size=0)
    db.add(r)
    db.flush()
    buffer = bytearray()
    position, size = 0, 0
    try:
        async for incoming in request.stream():
            view = memoryview(incoming)
            size += len(view)
            while view:
                take = min(CHUNK_SIZE - len(buffer), len(view))
                buffer.extend(view[:take])
                view = view[take:]
                if len(buffer) == CHUNK_SIZE:
                    if position == 0 and buffer[4:8] != b"ftyp":
                        raise HTTPException(415, "Upload an MP4 video.")
                    add_chunk(db, r.id, "original", position, bytes(buffer))
                    position += 1
                    buffer.clear()
        if position == 0 and (len(buffer) < 12 or buffer[4:8] != b"ftyp"):
            raise HTTPException(415, "Upload an MP4 video.")
        if buffer:
            add_chunk(db, r.id, "original", position, bytes(buffer))
    except BaseException:
        db.rollback()
        raise
    r.original_size = size
    db.commit()
    db.refresh(r)
    wake_previews(r.id)
    return review_data(r, db)


@staff.post("/teasers/{review_id}/retry")
def retry(review_id: str, db: Session = Depends(get_db)):
    r = staff_review(db, review_id, True)
    if r.status not in ("failed", "processing"):
        raise HTTPException(409, "Only failed or interrupted previews can be retried.")
    r.status = "processing"
    source = db.get(TeaserDriveSource, r.id)
    if source:
        source.error = None
    db.commit()
    wake_previews(r.id)
    return review_data(r, db)


@staff.delete("/teasers/{review_id}", status_code=204)
def delete_teaser(review_id: str, db: Session = Depends(get_db)):
    with preview_lock(review_id) as acquired:
        if not acquired:
            raise HTTPException(409, "This teaser is being processed. Try deleting it after processing finishes.")
        review = staff_review(db, review_id, True)
        db.execute(delete(TeaserChunk).where(TeaserChunk.review_id == review_id))
        db.execute(delete(TeaserDriveSource).where(TeaserDriveSource.review_id == review_id))
        db.delete(review)
        db.commit()
    return Response(status_code=204)


@staff.delete("/projects/{project_id}", status_code=204)
def delete_project(project_id: str, db: Session = Depends(get_db)):
    # Serialize with booking changes and preview workers before removing project data.
    lock_booking_schedule(db)
    project = db.scalar(select(PortalProject).where(PortalProject.id == project_id).with_for_update())
    if not project:
        raise HTTPException(404, "Project not found.")
    with ExitStack() as locks:
        remove_project_records(project, db, locks)
        db.commit()
    return Response(status_code=204)


def remove_project_records(project: PortalProject, db: Session, locks: ExitStack) -> None:
    from .opportunity_agent import OpportunityProjectLink
    review_ids = db.scalars(select(TeaserReview.id).where(TeaserReview.project_id == project.id)
                            .order_by(TeaserReview.id).with_for_update()).all()
    for review_id in review_ids:
        if not locks.enter_context(preview_lock(review_id)):
            raise HTTPException(409, "A teaser is being processed. Wait for it to finish before deleting the project.")
    if review_ids:
        db.execute(delete(TeaserChunk).where(TeaserChunk.review_id.in_(review_ids)))
        db.execute(delete(TeaserDriveSource).where(TeaserDriveSource.review_id.in_(review_ids)))
        db.execute(delete(TeaserReview).where(TeaserReview.id.in_(review_ids)))
    message_ids = select(PortalMessage.id).where(PortalMessage.project_id == project.id)
    db.execute(delete(MessageImage).where(MessageImage.message_id.in_(message_ids)))
    db.execute(delete(MessageRead).where(MessageRead.message_id.in_(message_ids)))
    db.execute(delete(TeamMessageRead).where(TeamMessageRead.message_id.in_(message_ids)))
    db.execute(delete(MessageMetadata).where(MessageMetadata.message_id.in_(message_ids)))
    db.execute(delete(MessageEmailJob).where(MessageEmailJob.message_id.in_(message_ids)))
    for model in (PortalAttachment, PortalMessage, PortalUpdate, ProjectBooking):
        db.execute(delete(model).where(model.project_id == project.id))
    db.execute(delete(OpportunityProjectLink).where(OpportunityProjectLink.project_id == project.id))
    db.delete(project)


@router.get("/teasers")
def list_client(user: PortalUser = Depends(current_user), db: Session = Depends(get_db)):
    rows = db.scalars(select(TeaserReview).join(PortalProject, TeaserReview.project_id == PortalProject.id)
                      .where(PortalProject.user_id == user.id).order_by(TeaserReview.created_at.desc())).all()
    return [review_data(r, db) for r in rows]


@router.post("/teasers/{review_id}/feedback", dependencies=[Depends(mutation_guard)])
def feedback(review_id: str, body: Feedback, user: PortalUser = Depends(current_user), db: Session = Depends(get_db)):
    r = own_review(db, review_id, user, True)
    if r.status != "review" or not body.text.strip():
        raise HTTPException(409, "This teaser cannot accept changes right now.")
    r.feedback, r.status = body.text.strip(), "changes_requested"
    project = db.get(PortalProject, r.project_id)
    if project:
        change_project_status(project, "In progress", db)
    db.add(PortalMessage(project_id=r.project_id, author="You", text="Teaser changes requested — " + r.title + ": " + r.feedback))
    db.commit()
    return review_data(r, db)


@router.post("/teasers/{review_id}/approve", dependencies=[Depends(mutation_guard)])
def approve(review_id: str, user: PortalUser = Depends(current_user), db: Session = Depends(get_db)):
    r = own_review(db, review_id, user, True)
    if r.status != "review":
        raise HTTPException(409, "This teaser cannot be approved right now.")
    r.status, r.approved_at = "approved", datetime.now(timezone.utc)
    project = db.get(PortalProject, r.project_id)
    if project and project.status != "Completed":
        change_project_status(project, "In progress", db)
    db.add(PortalUpdate(project_id=r.project_id, title="Teaser approved", detail=r.title + " is awaiting payment confirmation."))
    db.commit()
    return review_data(r, db)


@router.get("/teasers/{review_id}/preview")
def preview(review_id: str, request: Request, user: PortalUser = Depends(current_user), db: Session = Depends(get_db)):
    r = own_review(db, review_id, user)
    if not r.preview_size or r.status in ("processing", "failed"):
        raise HTTPException(409, "Preview is not ready.")
    size = r.preview_size
    start, end, code = 0, size - 1, 200
    header = request.headers.get("range")
    headers = {"Accept-Ranges": "bytes", "Cache-Control": "private, no-store", "X-Content-Type-Options": "nosniff"}
    if header:
        match = re.fullmatch(r"bytes=(\d*)-(\d*)", header)
        if not match or not any(match.groups()):
            return Response(status_code=416, headers={"Content-Range": f"bytes */{size}"})
        a, b = match.groups()
        if a:
            start, end = int(a), min(int(b), size - 1) if b else size - 1
        else:
            start, end = max(0, size - int(b)), size - 1
        if start > end or start >= size:
            return Response(status_code=416, headers={"Content-Range": f"bytes */{size}"})
        code = 206
        headers["Content-Range"] = f"bytes {start}-{end}/{size}"
    if has_chunks(db, r.id, "preview"):
        headers["Content-Length"] = str(end - start + 1)
        return StreamingResponse(read_chunks(db, r.id, "preview", start, end), status_code=code,
                                 media_type="video/mp4", headers=headers)
    data = db.scalar(select(func.substr(TeaserReview.preview, start + 1, end - start + 1))
                     .where(TeaserReview.id == r.id))
    return Response(content=data, status_code=code, media_type="video/mp4", headers=headers)


def download_response(r: TeaserReview, db: Session) -> Response:
    headers = {
        "Content-Disposition": 'attachment; filename="teaser.mp4"',
        "Cache-Control": "private, no-store", "X-Content-Type-Options": "nosniff"}
    if has_chunks(db, r.id, "original"):
        headers["Content-Length"] = str(r.original_size)
        return StreamingResponse(read_chunks(db, r.id, "original", 0, r.original_size - 1),
                                 media_type="video/mp4", headers=headers)
    return Response(content=r.original, media_type="video/mp4", headers=headers)


@router.get("/teasers/{review_id}/download")
def download(review_id: str, user: PortalUser = Depends(current_user), db: Session = Depends(get_db)):
    r = own_review(db, review_id, user)
    if r.status != "paid":
        raise HTTPException(403, "Payment has not been confirmed.")
    return download_response(r, db)


def send_email(to: str, title: str, url: str) -> bool:
    return send_mail(to, "Webshoot Inc. — your teaser is ready",
                     f"Payment for {title} has been confirmed. Download your teaser here:\n{url}\nThis link expires in 7 days.")


def issue_link(r: TeaserReview, request: Request, db: Session):
    project = db.get(PortalProject, r.project_id)
    user = db.get(PortalUser, project.user_id) if project else None
    if not user:
        raise HTTPException(404, "Client not found.")
    token = secrets.token_urlsafe(32)
    base = os.getenv("PUBLIC_PORTAL_URL", str(request.base_url).rstrip("/") + "/portal/").rstrip("/")
    url = base + "/#/delivery/" + quote(token, safe="")
    r.delivery_hash, r.delivery_expires = digest(token), datetime.now(timezone.utc) + timedelta(days=7)
    db.commit()
    return {"emailSent": send_email(user.email, r.title, url), "deliveryUrl": url}


@staff.post("/teasers/{review_id}/confirm-payment")
def confirm_payment(review_id: str, request: Request, db: Session = Depends(get_db)):
    r = staff_review(db, review_id, True)
    if r.status != "approved":
        raise HTTPException(409, "Only an approved teaser can be marked paid.")
    r.status, r.paid_at = "paid", datetime.now(timezone.utc)
    project = db.get(PortalProject, r.project_id)
    if project:
        record_payment(db, r, project)
        change_project_status(project, "Completed", db)
    db.add(PortalUpdate(project_id=r.project_id, title="Payment confirmed", detail=r.title + " is ready to download."))
    return issue_link(r, request, db)


@staff.post("/teasers/{review_id}/send-link")
def resend(review_id: str, request: Request, db: Session = Depends(get_db)):
    r = staff_review(db, review_id, True)
    if r.status != "paid":
        raise HTTPException(409, "Confirm payment first.")
    return issue_link(r, request, db)


@router.post("/teaser-delivery", dependencies=[Depends(mutation_guard)])
def delivery(body: Delivery, db: Session = Depends(get_db)):
    r = db.scalar(select(TeaserReview).where(TeaserReview.delivery_hash == digest(body.token)))
    expires = r.delivery_expires if r else None
    if expires and expires.tzinfo is None:
        expires = expires.replace(tzinfo=timezone.utc)
    if not r or r.status != "paid" or not expires or expires <= datetime.now(timezone.utc):
        raise HTTPException(404, "This download link is invalid or expired.")
    return download_response(r, db)

