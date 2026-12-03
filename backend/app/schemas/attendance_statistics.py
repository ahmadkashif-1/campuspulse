from datetime import date

from pydantic import BaseModel


class StudentMonthlyAttendance(BaseModel):
    attendance_percentage: float | None
    present_count: int
    late_count: int
    absent_count: int
    recorded_student_days: int


class TeacherMonthlyAttendance(BaseModel):
    attendance_percentage: float | None
    present_teacher_days: int
    absent_teacher_days: int
    expected_teacher_days: int
    active_teacher_count: int
    school_days_elapsed: int


class MonthlyAttendanceStatistics(BaseModel):
    month: str
    through_date: date | None
    students: StudentMonthlyAttendance
    teachers: TeacherMonthlyAttendance


class DailyAttendancePoint(BaseModel):
    date: date
    present_count: int
    late_count: int
    absent_count: int
    recorded_student_days: int
    attendance_percentage: float | None


class AttendanceTrend(BaseModel):
    start_date: date
    end_date: date
    days: int
    points: list[DailyAttendancePoint]
