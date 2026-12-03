from datetime import date

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from backend.app.core.database import get_db
from backend.app.core.dependencies import require_roles
from backend.app.models import Role, TeacherProfile, User
from backend.app.schemas.workflows import (
    BulkAttendanceRequest,
    BulkAttendanceResponse,
    ClassroomAttendanceResponse,
)
from backend.app.services.attendance_service import attendance_roster, submit_class_attendance

router = APIRouter(prefix="/attendance", tags=["attendance"])


@router.post("/bulk", response_model=BulkAttendanceResponse)
def bulk_attendance(
    payload: BulkAttendanceRequest,
    user: User = Depends(require_roles(Role.PRINCIPAL, Role.TEACHER)),
    db: Session = Depends(get_db),
) -> BulkAttendanceResponse:
    teacher_id: int | None = user.id if user.role == Role.TEACHER else None
    if teacher_id is not None and db.get(TeacherProfile, teacher_id) is None:
        raise HTTPException(status_code=403, detail="Teacher profile is not configured")
    try:
        response = submit_class_attendance(
            db,
            school_id=user.school_id,
            classroom_id=payload.classroom_id,
            target_date=payload.target_date,
            submitted_by_teacher_id=teacher_id,
            records=[(record.student_id, record.status) for record in payload.records],
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    db.commit()
    return response


@router.get("/classroom/{classroom_id}", response_model=ClassroomAttendanceResponse)
def classroom_attendance(
    classroom_id: int,
    target_date: date = Query(default_factory=date.today, alias="date"),
    user: User = Depends(require_roles(Role.PRINCIPAL, Role.TEACHER)),
    db: Session = Depends(get_db),
) -> ClassroomAttendanceResponse:
    try:
        classroom, roster = attendance_roster(
            db,
            school_id=user.school_id,
            classroom_id=classroom_id,
            target_date=target_date,
        )
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return ClassroomAttendanceResponse(
        classroom_id=classroom.id,
        target_date=target_date,
        grade_level=classroom.grade_level,
        section=classroom.section,
        room_number=classroom.room_number,
        students=roster,
    )
