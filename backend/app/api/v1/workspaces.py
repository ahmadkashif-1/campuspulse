from datetime import date

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from backend.app.core.database import get_db
from backend.app.core.dependencies import require_roles
from backend.app.models import DayOfWeek, Role, User
from backend.app.schemas.phase3 import (
    LiveTimetableResponse,
    ParentDashboardResponse,
    TeacherWorkspaceResponse,
)
from backend.app.services.parent_dashboard_service import get_parent_dashboard
from backend.app.services.schedule_service import get_live_timetable, get_teacher_workspace

router = APIRouter(tags=["workspaces"])


@router.get("/teacher/my-workspace", response_model=TeacherWorkspaceResponse)
def teacher_workspace(
    user: User = Depends(require_roles(Role.TEACHER)),
    db: Session = Depends(get_db),
) -> TeacherWorkspaceResponse:
    try:
        return get_teacher_workspace(
            db,
            school_id=user.school_id,
            teacher=user,
            target_date=date.today(),
        )
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.get("/parent/my-dashboard", response_model=ParentDashboardResponse)
def parent_dashboard(
    user: User = Depends(require_roles(Role.PARENT)),
    db: Session = Depends(get_db),
) -> ParentDashboardResponse:
    return get_parent_dashboard(db, parent=user)


@router.get("/timetable/live", response_model=LiveTimetableResponse)
def live_timetable(
    target_date: date = Query(default_factory=date.today, alias="date"),
    day: DayOfWeek | None = None,
    user: User = Depends(require_roles(Role.PRINCIPAL, Role.TEACHER, Role.PARENT)),
    db: Session = Depends(get_db),
) -> LiveTimetableResponse:
    return get_live_timetable(
        db,
        school_id=user.school_id,
        target_date=target_date,
        requested_day=day,
    )
