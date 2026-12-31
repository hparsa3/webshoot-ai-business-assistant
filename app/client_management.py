"""Staff operations for correcting and removing client accounts."""

from contextlib import ExitStack

from fastapi import APIRouter, Depends, HTTPException, Response
from sqlalchemy import delete, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from .account_models import AccountToken
from .booking import lock_booking_schedule
from .database import get_db
from .portal_api import UserEdit, staff_user_data
from .portal_models import PortalProject, PortalSession, PortalUser
from .teaser_api import remove_project_records

staff = APIRouter(prefix="/portal-admin", tags=["team clients"])


@staff.patch("/users/{user_id}")
def edit_client(user_id: str, data: UserEdit, db: Session = Depends(get_db)):
    user = db.scalar(select(PortalUser).where(PortalUser.id == user_id).with_for_update())
    if not user:
        raise HTTPException(404, "Client not found.")
    if not data.name.strip():
        raise HTTPException(422, "Enter a client name.")
    email_changed = user.email != data.email
    if email_changed:
        # Old sessions and invitation/reset links must not remain valid after an address change.
        db.execute(delete(PortalSession).where(PortalSession.user_id == user_id))
        db.execute(delete(AccountToken).where(AccountToken.user_id == user_id))
    user.name, user.email = data.name.strip(), data.email
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "That email is already used by another client.") from None
    return staff_user_data(user)


@staff.delete("/users/{user_id}", status_code=204)
def delete_client(user_id: str, db: Session = Depends(get_db)):
    lock_booking_schedule(db)
    user = db.scalar(select(PortalUser).where(PortalUser.id == user_id).with_for_update())
    if not user:
        raise HTTPException(404, "Client not found.")
    projects = db.scalars(select(PortalProject).where(PortalProject.user_id == user_id)
                          .order_by(PortalProject.id).with_for_update()).all()
    with ExitStack() as locks:
        for project in projects:
            remove_project_records(project, db, locks)
        db.flush()
        db.execute(delete(PortalSession).where(PortalSession.user_id == user_id))
        db.execute(delete(AccountToken).where(AccountToken.user_id == user_id))
        db.delete(user)
        db.commit()
    return Response(status_code=204)
