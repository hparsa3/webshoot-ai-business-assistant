import secrets
import base64
import binascii
import os
from pathlib import PurePosixPath
from urllib.parse import quote
import time
from collections import OrderedDict
from datetime import date, datetime, time as clock_time, timedelta, timezone
from threading import Lock
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import delete, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from .database import get_db, SessionLocal
from .models import InquiryRecord
from .portal_events import event_stream, snapshot
from .portal_models import MessageImage, MessageRead, TeamMessageRead, MessageMetadata, MessageEmailJob, PortalAttachment, PortalMessage, PortalProject, PortalSession, PortalUpdate, PortalUser, ProjectBooking
from .message_notifications import enqueue_message_email
from .booking import booking_start, booking_zone_name, booking_data, lock_booking_schedule
from .portal_security import hash_password, token_hash, verify_password
from .project_status import change_project_status
from .calendar_export import calendar_document
from .reporting import make_report, record_created, record_event
from .payment_reporting import payment_report

router = APIRouter(prefix="/portal-api", tags=["client portal"])
staff = APIRouter(prefix="/portal-admin", tags=["portal staff"])
COOKIE = "webshoot_portal_session"
SESSION_SECONDS = 8 * 60 * 60
MAX_FILE_BYTES = 10 * 1024 * 1024
FILE_TYPES = {
    ".pdf": ("application/pdf", (b"%PDF-",)),
    ".png": ("image/png", (b"\x89PNG\r\n\x1a\n",)),
    ".jpg": ("image/jpeg", (b"\xff\xd8\xff",)),
    ".jpeg": ("image/jpeg", (b"\xff\xd8\xff",)),
    ".zip": ("application/zip", (b"PK\x03\x04", b"PK\x05\x06")),
}
FILE_BODY = {"requestBody": {"required": True, "content": {
    "application/octet-stream": {"schema": {"type": "string", "format": "binary"}}
}}}
Service = Literal["photography", "videography", "both", "website_design", "music_production", "music_video"]
Status = Literal["In progress", "Awaiting feedback", "Planning", "Completed", "Confirmed", "Cancelled"]
_attempts: OrderedDict[str, tuple[int, float]] = OrderedDict()
_lock = Lock()
_dummy_hash = hash_password(secrets.token_urlsafe(32))


class EmailInput(BaseModel):
    email: str = Field(min_length=3, max_length=254)

    @field_validator("email")
    @classmethod
    def normalize_email(cls, value: str) -> str:
        value = value.strip().lower()
        if "@" not in value or any(c.isspace() for c in value):
            raise ValueError("Enter a valid email address")
        return value


class Login(EmailInput):
    password: str = Field(min_length=1, max_length=256)


class UserCreate(EmailInput):
    name: str = Field(min_length=1, max_length=100)
    password: str = Field(min_length=12, max_length=256)


class UserEdit(EmailInput):
    name: str = Field(min_length=1, max_length=100)


class BookingCreate(BaseModel):
    date: date
    time: clock_time


class ProjectCreate(BaseModel):
    user_id: str
    name: str = Field(min_length=1, max_length=150)
    service: Service
    status: Status = "Planning"
    target: date
    milestone: str = Field(min_length=1, max_length=200)
    booking: BookingCreate | None = None


class ProjectEdit(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=150)
    service: Service | None = None
    status: Status
    target: date
    milestone: str = Field(min_length=1, max_length=200)


class InquiryProjectCreate(BaseModel):
    name: str = Field(min_length=1, max_length=150)
    status: Status = "Planning"
    target: date
    milestone: str = Field(min_length=1, max_length=200)
    booking: BookingCreate | None = None


class UpdateCreate(BaseModel):
    title: str = Field(min_length=1, max_length=150)
    detail: str = Field(min_length=1, max_length=4000)


class MessageCreate(BaseModel):
    text: str = Field(min_length=1, max_length=2000)


class ClientMessageCreate(BaseModel):
    text: str = Field(default="", max_length=2000)
    image: str | None = Field(default=None, max_length=6990508)


def decode_message_image(encoded: str) -> tuple[str, bytes]:
    try:
        content = base64.b64decode(encoded, validate=True)
    except (ValueError, binascii.Error):
        raise HTTPException(422, "Invalid image.") from None
    if not content or len(content) > 5 * 1024 * 1024:
        raise HTTPException(422, "Image must be 5 MB or smaller.")
    if content.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png", content
    if content.startswith(b"\xff\xd8\xff"):
        return "image/jpeg", content
    raise HTTPException(422, "Choose a JPG, JPEG or PNG image.")


def message_metadata(db: Session, messages: list) -> dict:
    ids = [m.id for m in messages]
    return {m.message_id: m for m in db.scalars(
        select(MessageMetadata).where(MessageMetadata.message_id.in_(ids))).all()} if ids else {}


def message_data(message: PortalMessage, image_ids: set[str], metadata: dict | None = None) -> dict:
    meta = (metadata or {}).get(message.id)
    return {"id": message.id, "projectId": message.project_id, "author": message.author,
            "text": message.text, "time": message.created_at.isoformat(), "hasImage": message.id in image_ids,
            "pinned": bool(meta and meta.pinned), "editedAt": meta.edited_at.isoformat() if meta and meta.edited_at else None}


def message_image_response(image: MessageImage | None) -> Response:
    if not image:
        raise HTTPException(404, "Image not found.")
    return Response(image.content, media_type=image.media_type,
                    headers={"Cache-Control": "private, no-store", "X-Content-Type-Options": "nosniff"})


def mutation_guard(request: Request) -> None:
    # A cross-origin HTML form cannot set this header. No CORS access is granted.
    if request.headers.get("X-Portal-Request") != "1":
        raise HTTPException(403, "Invalid portal request")


def throttle(request: Request) -> None:
    key = request.client.host if request.client else "unknown"
    now = time.monotonic()
    with _lock:
        count, until = _attempts.pop(key, (0, now + 300))
        if now >= until:
            count, until = 0, now + 300
        if count >= 10:
            _attempts[key] = (count, until)
            raise HTTPException(429, "Too many sign-in attempts. Try again later.")
        _attempts[key] = (count + 1, until)
        if len(_attempts) > 10000:
            _attempts.popitem(last=False)


def current_user(request: Request, db: Session = Depends(get_db)) -> PortalUser:
    token = request.cookies.get(COOKIE)
    session = db.get(PortalSession, token_hash(token)) if token else None
    if not session:
        raise HTTPException(401, "Sign in to continue.")
    expires = session.expires_at
    if expires.tzinfo is None:
        expires = expires.replace(tzinfo=timezone.utc)
    if expires <= datetime.now(timezone.utc):
        raise HTTPException(401, "Your session has expired.")
    user = db.get(PortalUser, session.user_id)
    if not user:
        raise HTTPException(401, "Sign in to continue.")
    return user


def owned_project(project_id: str, user: PortalUser, db: Session) -> PortalProject:
    project = db.scalar(select(PortalProject).where(
        PortalProject.id == project_id, PortalProject.user_id == user.id
    ))
    if not project:
        raise HTTPException(404, "Project not found")
    return project


def project_data(project: PortalProject, db: Session) -> dict:
    updates = db.scalars(select(PortalUpdate).where(PortalUpdate.project_id == project.id)
                         .order_by(PortalUpdate.created_at.desc(), PortalUpdate.id.desc())).all()
    status_update = next((u for u in updates if u.title == "Project status changed"), None)
    return {
        "id": project.id, "name": project.name, "service": project.service,
        "status": project.status, "target": project.target.isoformat(),
          "statusChangedAt": utc_timestamp(status_update.created_at) if status_update else None,
        "milestone": project.milestone,
        "booking": booking_data(db.get(ProjectBooking, project.id)),
        "updates": [{"title": u.title, "detail": u.detail, "date": u.created_at.isoformat()} for u in updates],
    }


def user_data(user: PortalUser) -> dict:
    return {"id": user.id, "name": user.name, "email": user.email}


def staff_user_data(user: PortalUser) -> dict:
    last_login = user.last_login_at
    if last_login and last_login.tzinfo is None:
        last_login = last_login.replace(tzinfo=timezone.utc)
    return {**user_data(user), "lastLoginAt": last_login.isoformat() if last_login else None,
            "invitationPending": user.password_hash == "!pending"}


def utc_timestamp(value: datetime | None) -> str | None:
    if value is None:
        return None
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc).isoformat()


def attachment_data(file: PortalAttachment) -> dict:
    size = f"{file.size_bytes / (1024 * 1024):.1f} MB" if file.size_bytes >= 1024 * 1024 else f"{max(1, (file.size_bytes + 1023) // 1024)} KB"
    return {"id": file.id, "projectId": file.project_id, "name": file.name, "size": size,
            "status": "Ready", "description": "Uploaded by " + ("client" if file.source == "client" else "Webshoot Inc.")}


async def read_attachment(request: Request, name: str) -> tuple[str, bytes]:
    if not name or len(name) > 180 or any(c in name for c in ("/", "\\", "\r", "\n", "\x00")) or name in (".", ".."):
        raise HTTPException(400, "Invalid file name.")
    kind = FILE_TYPES.get(PurePosixPath(name).suffix.lower())
    if not kind:
        raise HTTPException(415, "Use a PDF, PNG, JPEG or ZIP file.")
    length = request.headers.get("content-length")
    if length:
        try:
            if int(length) > MAX_FILE_BYTES or int(length) < 0:
                raise HTTPException(413, "Files must be 10 MB or smaller.")
        except ValueError as exc:
            raise HTTPException(400, "Invalid content length.") from exc
    content = bytearray()
    async for chunk in request.stream():
        if len(content) + len(chunk) > MAX_FILE_BYTES:
            raise HTTPException(413, "Files must be 10 MB or smaller.")
        content.extend(chunk)
    if not content or not any(content.startswith(signature) for signature in kind[1]):
        raise HTTPException(415, "File content does not match its extension.")
    return kind[0], bytes(content)


def save_attachment(db: Session, project_id: str, name: str, media_type: str, content: bytes, source: str):
    file = PortalAttachment(project_id=project_id, name=name, media_type=media_type,
                            size_bytes=len(content), content=content, source=source)
    db.add(file)
    db.commit()
    return attachment_data(file)


def download_attachment(file: PortalAttachment) -> Response:
    return Response(file.content, media_type=file.media_type, headers={
        "Content-Disposition": "attachment; filename*=UTF-8''" + quote(file.name, safe=""),
        "X-Content-Type-Options": "nosniff",
        "Cache-Control": "private, no-store",
    })


@router.post("/login", dependencies=[Depends(mutation_guard)])
def login(data: Login, request: Request, response: Response, db: Session = Depends(get_db)):
    throttle(request)
    user = db.scalar(select(PortalUser).where(PortalUser.email == data.email))
    valid = verify_password(data.password, user.password_hash if user and user.password_hash != "!pending" else _dummy_hash)
    if not user or not valid:
        raise HTTPException(401, "Invalid email or password.")
    old_token = request.cookies.get(COOKIE)
    if old_token:
        db.execute(delete(PortalSession).where(PortalSession.token_hash == token_hash(old_token)))
    db.execute(delete(PortalSession).where(PortalSession.expires_at <= datetime.now(timezone.utc)))
    token = secrets.token_urlsafe(32)
    user.last_login_at = datetime.now(timezone.utc)
    db.add(PortalSession(token_hash=token_hash(token), user_id=user.id,
                         expires_at=datetime.now(timezone.utc) + timedelta(seconds=SESSION_SECONDS)))
    db.commit()
    response.set_cookie(COOKIE, token, max_age=SESSION_SECONDS, httponly=True,
                        secure=request.url.scheme == "https" or os.getenv("RENDER") == "true",
                        samesite="strict", path="/portal-api")
    return user_data(user)


@router.post("/logout", dependencies=[Depends(mutation_guard)])
def logout(request: Request, response: Response, db: Session = Depends(get_db)):
    token = request.cookies.get(COOKIE)
    if token:
        db.execute(delete(PortalSession).where(PortalSession.token_hash == token_hash(token)))
        db.commit()
    response.delete_cookie(COOKIE, path="/portal-api", httponly=True,
                           secure=request.url.scheme == "https" or os.getenv("RENDER") == "true",
                           samesite="strict")
    return {"status": "signed out"}


@router.get("/me")
def me(user: PortalUser = Depends(current_user)):
    return user_data(user)


@router.get("/events")
def portal_events(request: Request):
    token = request.cookies.get(COOKIE)
    initial = snapshot(SessionLocal, token) if token else None
    if not initial:
        raise HTTPException(401, "Sign in to continue.")
    return StreamingResponse(event_stream(request, SessionLocal, token, initial),
                             media_type="text/event-stream", headers={
                                 "Cache-Control": "no-store", "X-Accel-Buffering": "no"
                             })


@router.get("/workspace")
def workspace(user: PortalUser = Depends(current_user), db: Session = Depends(get_db)):
    from .teaser_models import TeaserReview
    projects = db.scalars(select(PortalProject).where(PortalProject.user_id == user.id)).all()
    ids = [p.id for p in projects]
    messages = db.scalars(select(PortalMessage).where(PortalMessage.project_id.in_(ids))
                          .order_by(PortalMessage.created_at)).all() if ids else []
    files = db.scalars(select(PortalAttachment).where(PortalAttachment.project_id.in_(ids))
                       .order_by(PortalAttachment.created_at.desc())).all() if ids else []
    read_ids = db.scalars(select(MessageRead.message_id).where(MessageRead.user_id == user.id)).all()
    image_ids = set(db.scalars(select(MessageImage.message_id).join(
        PortalMessage, MessageImage.message_id == PortalMessage.id
    ).where(PortalMessage.project_id.in_(ids))).all()) if ids else set()
    prices = {}
    if ids:
        reviews = db.scalars(select(TeaserReview).where(
            TeaserReview.project_id.in_(ids), TeaserReview.status.in_(["approved", "paid"])
        ).order_by(TeaserReview.created_at.desc(), TeaserReview.id.desc())).all()
        for review in reviews:
            prices.setdefault(review.project_id, {"amount": str(review.amount), "currency": review.currency})
    metadata = message_metadata(db, messages)
    return {"user": user_data(user), "projects": [
                {**project_data(p, db), "price": prices.get(p.id)} for p in projects],
            "readMessageIds": read_ids,
            "files": [attachment_data(f) for f in files],
            "messages": [message_data(m, image_ids, metadata) for m in messages]}


class MessageReadInput(BaseModel):
    message_id: str | None = Field(default=None, max_length=36)
    message_ids: list[str] | None = Field(default=None, max_length=200)


class ClientProjectEdit(BaseModel):
    name: str = Field(min_length=1, max_length=150)
    target: date


@router.patch("/projects/{project_id}", dependencies=[Depends(mutation_guard)])
def client_edit_project(project_id: str, data: ClientProjectEdit,
                        user: PortalUser = Depends(current_user), db: Session = Depends(get_db)):
    project = owned_project(project_id, user, db)
    if not data.name.strip():
        raise HTTPException(422, "Enter a project name.")
    project.name, project.target = data.name.strip(), data.target
    db.commit()
    return project_data(project, db)


@router.delete("/projects/{project_id}", status_code=204, dependencies=[Depends(mutation_guard)])
def client_delete_project(project_id: str, user: PortalUser = Depends(current_user), db: Session = Depends(get_db)):
    from contextlib import ExitStack
    from .teaser_api import remove_project_records

    lock_booking_schedule(db)
    project = db.scalar(select(PortalProject).where(
        PortalProject.id == project_id, PortalProject.user_id == user.id
    ).with_for_update())
    if not project:
        raise HTTPException(404, "Project not found.")
    with ExitStack() as locks:
        remove_project_records(project, db, locks)
        db.commit()
    return Response(status_code=204)


@router.post("/notifications/read", dependencies=[Depends(mutation_guard)])
def mark_notifications_read(data: MessageReadInput, user: PortalUser = Depends(current_user),
                            db: Session = Depends(get_db)):
    if data.message_id is not None and data.message_ids is not None:
        raise HTTPException(422, "Provide message_id or message_ids.")
    # Serialize read receipts for this account across concurrent requests.
    db.scalar(select(PortalUser).where(PortalUser.id == user.id).with_for_update())
    query = select(PortalMessage.id).join(PortalProject, PortalMessage.project_id == PortalProject.id).where(
        PortalProject.user_id == user.id, PortalMessage.author == "Webshoot Inc.")
    if data.message_id:
        query = query.where(PortalMessage.id == data.message_id)
    if data.message_ids is not None:
        query = query.where(PortalMessage.id.in_(data.message_ids))
    ids = db.scalars(query).all()
    if data.message_id and not ids:
        raise HTTPException(404, "Notification not found.")
    if data.message_ids is not None and set(ids) != set(data.message_ids):
        raise HTTPException(404, "Notification not found.")
    existing = set(db.scalars(select(MessageRead.message_id).where(MessageRead.user_id == user.id)).all())
    db.add_all(MessageRead(user_id=user.id, message_id=mid) for mid in ids if mid not in existing)
    db.commit()
    return {"readMessageIds": list(existing.union(ids))}


@router.post("/projects/{project_id}/files", status_code=201, dependencies=[Depends(mutation_guard)],
             openapi_extra=FILE_BODY)
async def upload_client_file(project_id: str, request: Request, name: str = Query(..., max_length=180),
                             user: PortalUser = Depends(current_user), db: Session = Depends(get_db)):
    owned_project(project_id, user, db)
    media_type, content = await read_attachment(request, name)
    return save_attachment(db, project_id, name, media_type, content, "client")


@router.get("/files/{file_id}/download")
def client_download(file_id: str, user: PortalUser = Depends(current_user), db: Session = Depends(get_db)):
    file = db.get(PortalAttachment, file_id)
    if not file:
        raise HTTPException(404, "File not found")
    owned_project(file.project_id, user, db)
    return download_attachment(file)


@staff.post("/projects/{project_id}/files", status_code=201, openapi_extra=FILE_BODY)
async def upload_staff_file(project_id: str, request: Request, name: str = Query(..., max_length=180),
                            db: Session = Depends(get_db)):
    if not db.get(PortalProject, project_id):
        raise HTTPException(404, "Project not found")
    media_type, content = await read_attachment(request, name)
    return save_attachment(db, project_id, name, media_type, content, "staff")


@staff.get("/files/{file_id}/download")
def staff_download(file_id: str, db: Session = Depends(get_db)):
    file = db.get(PortalAttachment, file_id)
    if not file:
        raise HTTPException(404, "File not found")
    return download_attachment(file)


@staff.get("/projects/{project_id}/files")
def staff_files(project_id: str, db: Session = Depends(get_db)):
    if not db.get(PortalProject, project_id):
        raise HTTPException(404, "Project not found")
    files = db.scalars(select(PortalAttachment).where(PortalAttachment.project_id == project_id)
                       .order_by(PortalAttachment.created_at.desc())).all()
    return [attachment_data(file) for file in files]


@router.post("/projects/{project_id}/messages", status_code=201, dependencies=[Depends(mutation_guard)])
def send_message(project_id: str, data: ClientMessageCreate, user: PortalUser = Depends(current_user),
                 db: Session = Depends(get_db)):
    owned_project(project_id, user, db)
    if not data.text.strip() and not data.image:
        raise HTTPException(422, "Enter a message or attach an image.")
    image = decode_message_image(data.image) if data.image else None
    message = PortalMessage(project_id=project_id, author="You", text=data.text.strip())
    db.add(message)
    db.flush()
    if image:
        db.add(MessageImage(message_id=message.id, media_type=image[0], content=image[1]))
    enqueue_message_email(db, message)
    db.commit()
    db.refresh(message)
    return message_data(message, {message.id} if image else set())


@router.get("/messages/{message_id}/image")
def client_message_image(message_id: str, user: PortalUser = Depends(current_user), db: Session = Depends(get_db)):
    message = db.scalar(select(PortalMessage).join(PortalProject, PortalMessage.project_id == PortalProject.id)
                        .where(PortalMessage.id == message_id, PortalProject.user_id == user.id))
    if not message:
        raise HTTPException(404, "Image not found.")
    return message_image_response(db.get(MessageImage, message_id))


@staff.get("/messages/{message_id}/image")
def staff_message_image(message_id: str, db: Session = Depends(get_db)):
    return message_image_response(db.get(MessageImage, message_id))


@staff.post("/users", status_code=201)
def create_user(data: UserCreate, db: Session = Depends(get_db)):
    user = PortalUser(email=data.email, name=data.name, password_hash=hash_password(data.password))
    db.add(user)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(409, "Account already exists") from exc
    return user_data(user)


@staff.get("/reports/payments")
def team_payment_report(period: Literal["day", "week", "month", "year"] = "month", anchor: date | None = None,
                        db: Session = Depends(get_db)):
    return payment_report(db, period, anchor)


@staff.get("/reports")
def team_report(period: Literal["day", "week", "month", "year"] = "month", anchor: date | None = None,
                db: Session = Depends(get_db)):
    return make_report(db, period, anchor)


@staff.get("/calendar.ics")
def export_booking_calendar(month: date | None = None, db: Session = Depends(get_db)):
    if month and month.day != 1:
        raise HTTPException(422, "Use the first day of the month.")
    rows = db.execute(select(PortalProject, ProjectBooking)
                      .join(ProjectBooking, ProjectBooking.project_id == PortalProject.id)
                      .order_by(ProjectBooking.starts_at)).all()
    if month:
        rows = [(project, booking) for project, booking in rows
                if (booking_data(booking) or {}).get("date", "")[:7] == month.isoformat()[:7]]
    filename = "webshoot-bookings" + ("-" + month.strftime("%Y-%m") if month else "") + ".ics"
    return Response(calendar_document(rows), media_type="text/calendar", headers={
        "Content-Disposition": f'attachment; filename="{filename}"', "Cache-Control": "no-store",
    })


@staff.get("/workspace")
def staff_workspace(db: Session = Depends(get_db)):
    users = db.scalars(select(PortalUser).order_by(PortalUser.name)).all()
    projects = db.scalars(select(PortalProject).order_by(PortalProject.name)).all()
    messages = db.scalars(select(PortalMessage).order_by(PortalMessage.created_at)).all()
    image_ids = set(db.scalars(select(MessageImage.message_id)).all())
    metadata = message_metadata(db, messages)
    return {
        "users": [staff_user_data(user) for user in users],
        "projects": [{**project_data(project, db), "userId": project.user_id,
                      "createdAt": utc_timestamp(project.created_at)} for project in projects],
        "messages": [message_data(m, image_ids, metadata) for m in messages],
        "teamReadMessageIds": list(db.scalars(select(TeamMessageRead.message_id)).all()),
    }


@staff.post("/messages/{message_id}/read")
def mark_team_message_read(message_id: str, db: Session = Depends(get_db)):
    message = db.scalar(select(PortalMessage).where(PortalMessage.id == message_id).with_for_update())
    if not message:
        raise HTTPException(404, "Message not found.")
    if not db.get(TeamMessageRead, message_id):
        db.add(TeamMessageRead(message_id=message_id))
        db.commit()
    return {"status": "read"}


@staff.delete("/messages/{message_id}")
def delete_team_message(message_id: str, db: Session = Depends(get_db)):
    message = get_message_for_update(message_id, db)
    return remove_message(message, db)


def remove_message(message: PortalMessage, db: Session):
    message_id = message.id
    for model in (MessageImage, MessageRead, TeamMessageRead, MessageMetadata):
        db.execute(delete(model).where(model.message_id == message_id))
    db.execute(delete(MessageEmailJob).where(MessageEmailJob.message_id == message_id))
    db.delete(message)
    db.commit()
    return {"status": "deleted"}


class MessageEdit(BaseModel):
    text: str = Field(max_length=2000)


class MessagePin(BaseModel):
    pinned: bool


def get_message_for_update(message_id: str, db: Session, user_id: str | None = None):
    query = select(PortalMessage).where(PortalMessage.id == message_id)
    if user_id is not None:
        query = query.join(PortalProject, PortalMessage.project_id == PortalProject.id).where(PortalProject.user_id == user_id)
    message = db.scalar(query.with_for_update())
    if not message:
        raise HTTPException(404, "Message not found.")
    return message


def update_message_text(message: PortalMessage, data: MessageEdit, author: str, db: Session):
    if message.author != author:
        raise HTTPException(403, "You can only edit your own messages.")
    text = data.text.strip()
    if not text and not db.get(MessageImage, message.id):
        raise HTTPException(422, "Enter a message or keep the attached image.")
    message.text = text
    meta = db.get(MessageMetadata, message.id)
    if not meta:
        meta = MessageMetadata(message_id=message.id)
        db.add(meta)
    meta.edited_at = datetime.now(timezone.utc)
    db.commit()
    return {"status": "updated"}


def pin_message(message: PortalMessage, data: MessagePin, db: Session):
    meta = db.get(MessageMetadata, message.id)
    if not meta:
        meta = MessageMetadata(message_id=message.id)
        db.add(meta)
    meta.pinned = data.pinned
    db.commit()
    return {"status": "saved"}


def clear_project_messages(project_id: str, db: Session):
    ids = select(PortalMessage.id).where(PortalMessage.project_id == project_id)
    for model in (MessageImage, MessageRead, TeamMessageRead, MessageMetadata, MessageEmailJob):
        db.execute(delete(model).where(model.message_id.in_(ids)))
    db.execute(delete(PortalMessage).where(PortalMessage.project_id == project_id))
    db.commit()
    return {"status": "cleared"}


@router.patch("/messages/{message_id}", dependencies=[Depends(mutation_guard)])
def client_edit_message(message_id: str, data: MessageEdit, user: PortalUser = Depends(current_user),
                        db: Session = Depends(get_db)):
    return update_message_text(get_message_for_update(message_id, db, user.id), data, "You", db)


@router.delete("/messages/{message_id}", dependencies=[Depends(mutation_guard)])
def client_delete_message(message_id: str, user: PortalUser = Depends(current_user), db: Session = Depends(get_db)):
    message = get_message_for_update(message_id, db, user.id)
    if message.author != "You":
        raise HTTPException(403, "You can only delete your own messages.")
    return remove_message(message, db)


@router.patch("/messages/{message_id}/pin", dependencies=[Depends(mutation_guard)])
def client_pin_message(message_id: str, data: MessagePin, user: PortalUser = Depends(current_user),
                       db: Session = Depends(get_db)):
    return pin_message(get_message_for_update(message_id, db, user.id), data, db)


@router.delete("/projects/{project_id}/messages", dependencies=[Depends(mutation_guard)])
def client_clear_messages(project_id: str, user: PortalUser = Depends(current_user), db: Session = Depends(get_db)):
    owned_project(project_id, user, db)
    return clear_project_messages(project_id, db)


@staff.patch("/messages/{message_id}")
def staff_edit_message(message_id: str, data: MessageEdit, db: Session = Depends(get_db)):
    return update_message_text(get_message_for_update(message_id, db), data, "Webshoot Inc.", db)


@staff.patch("/messages/{message_id}/pin")
def staff_pin_message(message_id: str, data: MessagePin, db: Session = Depends(get_db)):
    return pin_message(get_message_for_update(message_id, db), data, db)


@staff.delete("/projects/{project_id}/messages")
def staff_clear_messages(project_id: str, db: Session = Depends(get_db)):
    if not db.get(PortalProject, project_id):
        raise HTTPException(404, "Project not found.")
    return clear_project_messages(project_id, db)


@staff.get("/clients/{client_id}")
def staff_client_detail(client_id: str, db: Session = Depends(get_db)):
    user = db.get(PortalUser, client_id)
    if not user:
        raise HTTPException(404, "Client not found")
    projects = db.scalars(select(PortalProject).where(PortalProject.user_id == user.id)
                          .order_by(PortalProject.created_at.desc().nulls_last())).all()
    inquiries = db.scalars(select(InquiryRecord).where(func.lower(func.trim(InquiryRecord.email)) == user.email.lower())
                         .order_by(InquiryRecord.created_at.desc())).all()
    linked = {p.inquiry_id: p.id for p in projects if p.inquiry_id}
    project_ids = [p.id for p in projects]
    messages = db.scalars(select(PortalMessage).where(PortalMessage.project_id.in_(project_ids))
                          .order_by(PortalMessage.created_at)).all() if project_ids else []
    image_ids = set(db.scalars(select(MessageImage.message_id).where(
        MessageImage.message_id.in_([m.id for m in messages]))).all()) if messages else set()
    metadata = message_metadata(db, messages)
    return {
        "client": staff_user_data(user),
        "projects": [{**project_data(p, db), "userId": user.id, "createdAt": utc_timestamp(p.created_at)} for p in projects],
        "messages": [message_data(m, image_ids, metadata) for m in messages],
        "inquiries": [{"id": i.id, "service": i.service_type, "message": i.message,
                       "eventDate": i.event_date.isoformat() if i.event_date else None,
                       "bookingDate": i.booking_date.isoformat() if i.booking_date else None,
                       "bookingTime": i.booking_time.strftime("%H:%M") if i.booking_time else None,
                       "createdAt": utc_timestamp(i.created_at), "projectId": linked.get(i.id)} for i in inquiries],
    }


@staff.post("/clients/{client_id}/inquiries/{inquiry_id}/project", status_code=201)
def convert_inquiry(client_id: str, inquiry_id: str, data: InquiryProjectCreate, db: Session = Depends(get_db)):
    if data.status == "Cancelled":
        raise HTTPException(422, "Create the project before cancelling it.")
    if data.status == "Confirmed" and not data.booking:
        raise HTTPException(422, "Approve and reserve a date in the project workspace first.")
    user = db.get(PortalUser, client_id)
    inquiry = db.get(InquiryRecord, inquiry_id)
    if not user or not inquiry or inquiry.email.strip().lower() != user.email.lower():
        raise HTTPException(404, "Matching client inquiry not found")
    if db.scalar(select(PortalProject.id).where(PortalProject.inquiry_id == inquiry.id)):
        raise HTTPException(409, "This inquiry already has a project")
    project = PortalProject(user_id=user.id, inquiry_id=inquiry.id, service=inquiry.service_type,
                            **data.model_dump(exclude={"booking", "status"}),
                            status="Planning" if data.booking else data.status)
    db.add(project)
    try:
        record_created(db, project)
        if data.booking:
            reserve_project(db, project, data.booking)
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        if data.booking and db.scalar(select(ProjectBooking.project_id).where(
                ProjectBooking.starts_at == booking_start(data.booking.date, data.booking.time))):
            raise HTTPException(409, "This date and time has already been booked. Please choose another time.") from exc
        raise HTTPException(409, "This inquiry already has a project") from exc
    return {**project_data(project, db), "userId": user.id}


@staff.post("/projects", status_code=201)
def create_project(data: ProjectCreate, db: Session = Depends(get_db)):
    if data.status == "Cancelled":
        raise HTTPException(422, "Create the project before cancelling it.")
    if data.status == "Confirmed" and not data.booking:
        raise HTTPException(422, "Approve and reserve a date in the project workspace first.")
    if not db.get(PortalUser, data.user_id):
        raise HTTPException(404, "Client not found")
    project = PortalProject(**data.model_dump(exclude={"booking", "status"}),
                            status="Planning" if data.booking else data.status)
    db.add(project)
    record_created(db, project)
    try:
        if data.booking:
            reserve_project(db, project, data.booking)
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(409, "This date and time has already been booked. Please choose another time.") from exc
    return project_data(project, db)


@staff.patch("/projects/{project_id}")
def edit_project(project_id: str, data: ProjectEdit, db: Session = Depends(get_db)):
    if data.status == "Cancelled":
        lock_booking_schedule(db)
    project = db.get(PortalProject, project_id)
    if not project:
        raise HTTPException(404, "Project not found")
    if data.status == "Confirmed" and not db.get(ProjectBooking, project_id):
        raise HTTPException(422, "Approve and reserve a date in the project workspace first.")
    if data.name is not None and not data.name.strip():
        raise HTTPException(422, "Enter a project name.")
    for key, value in data.model_dump(exclude_none=True, exclude={"status"}).items():
        setattr(project, key, value.strip() if key == "name" else value)
    change_project_status(project, data.status, db)
    db.commit()
    return project_data(project, db)


class ProjectStatusChange(BaseModel):
    status: Status


@staff.patch("/projects/{project_id}/status")
def set_project_status(project_id: str, data: ProjectStatusChange, db: Session = Depends(get_db)):
    if data.status == "Cancelled":
        lock_booking_schedule(db)
    project = db.scalar(select(PortalProject).where(PortalProject.id == project_id).with_for_update())
    if not project:
        raise HTTPException(404, "Project not found.")
    if data.status == "Confirmed" and not db.get(ProjectBooking, project_id):
        raise HTTPException(422, "Approve and reserve a date in the project workspace first.")
    change_project_status(project, data.status, db)
    db.commit()
    return project_data(project, db)


def reserve_project(db: Session, project: PortalProject, data: BookingCreate):
    start = booking_start(data.date, data.time)
    lock_booking_schedule(db)
    if db.get(ProjectBooking, project.id):
        raise HTTPException(409, "This project already has a reservation. Release it before changing the time.")
    if db.scalar(select(ProjectBooking.project_id).where(ProjectBooking.starts_at == start)):
        raise HTTPException(409, "This date and time has already been booked. Please choose another time.")
    db.add(ProjectBooking(project_id=project.id, starts_at=start, timezone_name=booking_zone_name()))
    change_project_status(project, "Confirmed", db)


@staff.post("/projects/{project_id}/booking")
def confirm_booking(project_id: str, data: BookingCreate, db: Session = Depends(get_db)):
    project = db.get(PortalProject, project_id)
    if not project:
        raise HTTPException(404, "Project not found")
    reserve_project(db, project, data)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(409, "This date and time has already been booked. Please choose another time.") from exc
    return project_data(project, db)


@staff.delete("/projects/{project_id}/booking")
def release_booking(project_id: str, db: Session = Depends(get_db)):
    lock_booking_schedule(db)
    project = db.get(PortalProject, project_id)
    booking = db.get(ProjectBooking, project_id)
    if not project or not booking:
        raise HTTPException(404, "Reservation not found")
    db.delete(booking)
    record_event(db, project, "booking_released")
    if project.status == "Confirmed":
        change_project_status(project, "Planning", db)
    db.commit()
    return project_data(project, db)


@staff.post("/projects/{project_id}/updates", status_code=201)
def add_update(project_id: str, data: UpdateCreate, db: Session = Depends(get_db)):
    project = db.get(PortalProject, project_id)
    if not project:
        raise HTTPException(404, "Project not found")
    db.add(PortalUpdate(project_id=project_id, **data.model_dump()))
    db.commit()
    return project_data(project, db)


@staff.post("/projects/{project_id}/messages", status_code=201)
def staff_message(project_id: str, data: ClientMessageCreate, db: Session = Depends(get_db)):
    if not db.get(PortalProject, project_id):
        raise HTTPException(404, "Project not found")
    if not data.text.strip() and not data.image:
        raise HTTPException(422, "Enter a message or attach an image.")
    image = decode_message_image(data.image) if data.image else None
    message = PortalMessage(project_id=project_id, author="Webshoot Inc.", text=data.text.strip())
    db.add(message)
    db.flush()
    if image:
        db.add(MessageImage(message_id=message.id, media_type=image[0], content=image[1]))
    enqueue_message_email(db, message)
    db.commit()
    return {"status": "saved"}
