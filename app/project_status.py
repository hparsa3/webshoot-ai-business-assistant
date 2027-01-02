from datetime import datetime, timezone

from .portal_models import PortalProject, PortalUpdate, ProjectBooking, new_id
from .reporting import record_event, STATUS_EVENTS


def change_project_status(project: PortalProject, status: str, db) -> None:
    """Record each actual status transition for the client in the same transaction."""
    previous = project.status
    if previous == status:
        return
    project.status = status
    now = datetime.now(timezone.utc)
    update_id = new_id()
    db.add(PortalUpdate(id=update_id, project_id=project.id, title="Project status changed",
                        detail=previous + " → " + status, created_at=now))
    if status in STATUS_EVENTS:
        record_event(db, project, STATUS_EVENTS[status], event_id=update_id, at=now)
    if status == "Cancelled":
        booking = db.get(ProjectBooking, project.id)
        if booking:
            db.delete(booking)
            record_event(db, project, "booking_released", at=now)
