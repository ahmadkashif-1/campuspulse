from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from backend.app.core.database import get_db
from backend.app.core.dependencies import require_roles
from backend.app.models import Role, Student, TeacherProfile, User
from scripts.seed_demo import DEMO_PRINCIPAL_EMAIL, reset_demo_database

router = APIRouter(prefix="/demo", tags=["demo"])


class DemoResetResponse(BaseModel):
    message: str
    school_name: str
    city: str
    student_count: int
    teacher_count: int


@router.post("/reset", response_model=DemoResetResponse)
def reset_demo(
    user: User = Depends(require_roles(Role.PRINCIPAL)),
    db: Session = Depends(get_db),
) -> DemoResetResponse:
    if user.email != DEMO_PRINCIPAL_EMAIL:
        raise HTTPException(status_code=403, detail="Only the demo principal can reset demo data")

    school = reset_demo_database(db)
    student_count = db.scalar(
        select(func.count()).select_from(Student).where(Student.school_id == school.id)
    )
    teacher_count = db.scalar(
        select(func.count())
        .select_from(TeacherProfile)
        .join(User, User.id == TeacherProfile.user_id)
        .where(User.school_id == school.id)
    )
    return DemoResetResponse(
        message="Demo data reset successfully",
        school_name=school.name,
        city=school.city,
        student_count=student_count or 0,
        teacher_count=teacher_count or 0,
    )
