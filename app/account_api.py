import secrets
import time
from collections import OrderedDict
from datetime import datetime, timedelta, timezone
from threading import Lock

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy import delete, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from .account_models import AccountToken
from .database import get_db
from .mail import portal_base, send_mail
from .portal_api import EmailInput, mutation_guard, staff_user_data
from .portal_models import PortalSession, PortalUser
from .portal_security import hash_password, token_hash

router = APIRouter(prefix="/portal-api", tags=["account access"])
staff = APIRouter(prefix="/portal-admin", tags=["team account access"])
PENDING = "!pending"
_attempts = OrderedDict()
_lock = Lock()


def limit(request: Request, action: str):
    key = (request.client.host if request.client else "unknown", action)
    now = time.monotonic()
    with _lock:
        count, until = _attempts.pop(key, (0, now + 900))
        if now >= until:
            count, until = 0, now + 900
        if count >= 10:
            _attempts[key] = (count, until)
            raise HTTPException(429, "Too many attempts. Please try again later.")
        _attempts[key] = (count + 1, until)
        if len(_attempts) > 10000:
            _attempts.popitem(last=False)


class Invite(EmailInput):
    name: str = Field(min_length=2, max_length=100)


class SetPassword(BaseModel):
    token: str = Field(min_length=32, max_length=128)
    password: str = Field(min_length=12, max_length=256)


def issue(db: Session, user: PortalUser, purpose: str) -> str:
    db.execute(delete(AccountToken).where(AccountToken.user_id == user.id, AccountToken.purpose == purpose))
    token = secrets.token_urlsafe(32)
    duration = timedelta(hours=24) if purpose == "activate" else timedelta(minutes=30)
    db.add(AccountToken(token_hash=token_hash(token), user_id=user.id, purpose=purpose,
                        expires_at=datetime.now(timezone.utc) + duration))
    db.commit()
    return portal_base() + "/#/" + purpose + "/" + token


def deliver(email: str, purpose: str, link: str) -> bool:
    if purpose == "activate":
        return send_mail(email, "Webshoot Inc. — activate your client account",
                         "Activate your client account and choose a password:\n" + link + "\nThis link expires in 24 hours.")
    return send_mail(email, "Webshoot Inc. — reset your password",
                     "Choose a new password using this link:\n" + link + "\nThis link expires in 30 minutes. If you did not request it, ignore this email.")


@staff.post("/invitations", status_code=201)
def invite(body: Invite, db: Session = Depends(get_db)):
    user = PortalUser(name=body.name.strip(), email=body.email, password_hash=PENDING)
    if not user.name:
        raise HTTPException(400, "Enter a client name.")
    db.add(user)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(409, "Account already exists.") from exc
    link = issue(db, user, "activate")
    return {"client": staff_user_data(user), "emailSent": deliver(user.email, "activate", link), "inviteUrl": link}


@staff.post("/users/{user_id}/invite")
def reinvite(user_id: str, db: Session = Depends(get_db)):
    user = db.get(PortalUser, user_id)
    if not user:
        raise HTTPException(404, "Client not found.")
    if user.password_hash != PENDING:
        raise HTTPException(409, "This account is already active.")
    link = issue(db, user, "activate")
    return {"emailSent": deliver(user.email, "activate", link), "inviteUrl": link}


@router.post("/forgot-password", dependencies=[Depends(mutation_guard)])
def forgot(body: EmailInput, request: Request, tasks: BackgroundTasks, db: Session = Depends(get_db)):
    limit(request, "forgot")
    user = db.scalar(select(PortalUser).where(PortalUser.email == body.email))
    if user and user.password_hash != PENDING:
        link = issue(db, user, "reset")
        tasks.add_task(deliver, user.email, "reset", link)
    return {"status": "If the account exists, a reset email will be sent."}


def consume(body: SetPassword, purpose: str, request: Request, db: Session):
    limit(request, purpose)
    token = db.scalar(select(AccountToken).where(AccountToken.token_hash == token_hash(body.token),
                                                 AccountToken.purpose == purpose).with_for_update())
    expires = token.expires_at if token else None
    if expires and expires.tzinfo is None:
        expires = expires.replace(tzinfo=timezone.utc)
    if not token or not expires or expires <= datetime.now(timezone.utc):
        raise HTTPException(400, "This link is invalid or expired.")
    user = db.get(PortalUser, token.user_id)
    if not user or (purpose == "activate" and user.password_hash != PENDING):
        raise HTTPException(400, "This link is invalid or expired.")
    user.password_hash = hash_password(body.password)
    db.execute(delete(PortalSession).where(PortalSession.user_id == user.id))
    db.execute(delete(AccountToken).where(AccountToken.user_id == user.id))
    db.commit()
    return {"status": "Password saved. You can sign in."}


@router.post("/activate", dependencies=[Depends(mutation_guard)])
def activate(body: SetPassword, request: Request, db: Session = Depends(get_db)):
    return consume(body, "activate", request, db)


@router.post("/reset-password", dependencies=[Depends(mutation_guard)])
def reset_password(body: SetPassword, request: Request, db: Session = Depends(get_db)):
    return consume(body, "reset", request, db)
