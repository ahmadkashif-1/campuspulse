from datetime import date

from pydantic import BaseModel

from backend.app.models import Wing


class PrincipalTeacherPulse(BaseModel):
    teacher_id: int
    full_name: str
    primary_subject: str
    wing_eligibility: Wing
    star_rating: float
    daily_periods: int
    max_daily_periods: int
    is_present_today: bool
    is_active: bool


class PrincipalClassroomItem(BaseModel):
    classroom_id: int
    grade_level: int
    section: str
    room_number: str


class PrincipalCommandCenter(BaseModel):
    date: date
    school_name: str
    student_count: int
    present_student_count: int
    present_today_percent: float | None
    total_teacher_count: int
    active_teacher_count: int
    absent_teacher_count: int
    pending_approval_count: int
    overdue_fee_count: int
    teachers: list[PrincipalTeacherPulse]
    classrooms: list[PrincipalClassroomItem]
