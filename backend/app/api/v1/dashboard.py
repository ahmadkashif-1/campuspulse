from datetime import date

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from backend.app.core.database import get_db
from backend.app.core.dependencies import require_roles
from backend.app.models import Role, User
from backend.app.schemas.attendance_statistics import (
    AttendanceTrend,
    MonthlyAttendanceStatistics,
)
from backend.app.schemas.phase4 import PrincipalCommandCenter
from backend.app.services.attendance_statistics_service import (
    get_attendance_trend,
    get_monthly_attendance_statistics,
)
from backend.app.services.command_center_service import get_principal_command_center

router = APIRouter(prefix="/principal", tags=["principal dashboard"])


@router.get("/command-center", response_model=PrincipalCommandCenter)
def principal_command_center(
    target_date: date = Query(default_factory=date.today, alias="date"),
    user: User = Depends(require_roles(Role.PRINCIPAL)),
    db: Session = Depends(get_db),
) -> PrincipalCommandCenter:
    try:
        return get_principal_command_center(
            db,
            school_id=user.school_id,
            target_date=target_date,
        )
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.get(
    "/attendance-statistics",
    response_model=MonthlyAttendanceStatistics,
)
def principal_attendance_statistics(
    month: str = Query(
        default_factory=lambda: date.today().strftime("%Y-%m"),
        min_length=7,
        max_length=7,
        pattern=r"^\d{4}-(0[1-9]|1[0-2])$",
    ),
    user: User = Depends(require_roles(Role.PRINCIPAL)),
    db: Session = Depends(get_db),
) -> MonthlyAttendanceStatistics:
    try:
        year, month_number = (int(part) for part in month.split("-"))
        month_start = date(year, month_number, 1)
    except ValueError as exc:
        raise HTTPException(
            status_code=422,
            detail="Month must be a valid YYYY-MM value",
        ) from exc
    return get_monthly_attendance_statistics(
        db,
        school_id=user.school_id,
        month_start=month_start,
    )


@router.get("/attendance-trend", response_model=AttendanceTrend)
def principal_attendance_trend(
    target_date: date = Query(default_factory=date.today, alias="date"),
    days: int = Query(default=7, ge=7, le=30),
    user: User = Depends(require_roles(Role.PRINCIPAL)),
    db: Session = Depends(get_db),
) -> AttendanceTrend:
    if days not in {7, 14, 30}:
        raise HTTPException(
            status_code=422,
            detail="Attendance trend range must be 7, 14, or 30 days",
        )
    return get_attendance_trend(
        db,
        school_id=user.school_id,
        end_date=target_date,
        days=days,
    )
