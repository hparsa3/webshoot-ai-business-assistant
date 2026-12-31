from .portal_models import PortalProject, PortalUpdate


def change_project_status(project: PortalProject, status: str, db) -> None:
    """Record each actual status transition for the client in the same transaction."""
    previous = project.status
    if previous == status:
        return
    project.status = status
    db.add(PortalUpdate(project_id=project.id, title="Project status changed",
                        detail=previous + " → " + status))
