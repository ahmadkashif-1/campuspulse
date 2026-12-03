from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from backend.app.core.database import get_db
from backend.app.core.dependencies import require_roles
from backend.app.models import ActionQueue, ActionStatus, AttendanceRecord, ClassRoom, Role, School, Student, User
from backend.app.schemas.dashboard import PrincipalOverview

router = APIRouter(prefix="/principal", tags=["principal"])


@router.get("/overview", response_model=PrincipalOverview)
def principal_overview(
    user: User = Depends(require_roles(Role.PRINCIPAL)),
    db: Session = Depends(get_db),
) -> PrincipalOverview:
    school = db.get(School, user.school_id)
    if school is None:
        raise HTTPException(status_code=404, detail="School not found")
    count_for_school = lambda model: db.scalar(
        select(func.count()).select_from(model).where(model.school_id == user.school_id)
    ) or 0
    pending_actions = db.scalar(
        select(func.count())
        .select_from(ActionQueue)
        .where(
            ActionQueue.school_id == user.school_id,
            ActionQueue.status == ActionStatus.PENDING_APPROVAL,
        )
    ) or 0
    return PrincipalOverview(
        school_name=school.name,
        student_count=count_for_school(Student),
        classroom_count=count_for_school(ClassRoom),
        attendance_record_count=count_for_school(AttendanceRecord),
        pending_action_count=pending_actions,
    )
