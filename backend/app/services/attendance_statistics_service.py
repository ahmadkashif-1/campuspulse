from calendar import monthrange
from datetime import date, timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from backend.app.models import (
    AttendanceRecord,
    AttendanceStatus,
    Role,
    TeacherAttendanceRecord,
    TeacherProfile,
    User,
)
from backend.app.schemas.attendance_statistics import (
    AttendanceTrend,
    DailyAttendancePoint,
    MonthlyAttendanceStatistics,
    StudentMonthlyAttendance,
    TeacherMonthlyAttendance,
)


def _weekdays_between(start: date, end: date) -> int:
    if end < start:
        return 0
    return sum(
        1
        for day_number in range((end - start).days + 1)
        if (start + timedelta(days=day_number)).weekday() < 5
    )


def get_monthly_attendance_statistics(
    db: Session,
    *,
    school_id: int,
    month_start: date,
    as_of: date | None = None,
) -> MonthlyAttendanceStatistics:
    current_date = as_of or date.today()
    month_end = date(
        month_start.year,
        month_start.month,
        monthrange(month_start.year, month_start.month)[1],
    )
    through_date = min(month_end, current_date)
    if through_date < month_start:
        through_date = None

    student_counts = {
        status: 0
        for status in AttendanceStatus
    }
    if through_date is not None:
        for status, count in db.execute(
            select(AttendanceRecord.status, func.count())
            .where(
                AttendanceRecord.school_id == school_id,
                AttendanceRecord.date >= month_start,
                AttendanceRecord.date <= through_date,
            )
            .group_by(AttendanceRecord.status)
        ).all():
            student_counts[status] = count

    recorded_student_days = sum(student_counts.values())
    attended_student_days = (
        student_counts[AttendanceStatus.PRESENT]
        + student_counts[AttendanceStatus.LATE]
    )
    student_percentage = (
        round(100 * attended_student_days / recorded_student_days, 1)
        if recorded_student_days
        else None
    )
    students = StudentMonthlyAttendance(
        attendance_percentage=student_percentage,
        present_count=student_counts[AttendanceStatus.PRESENT],
        late_count=student_counts[AttendanceStatus.LATE],
        absent_count=student_counts[AttendanceStatus.ABSENT],
        recorded_student_days=recorded_student_days,
    )

    active_teacher_count = db.scalar(
        select(func.count())
        .select_from(TeacherProfile)
        .join(User, User.id == TeacherProfile.user_id)
        .where(
            User.school_id == school_id,
            User.role == Role.TEACHER,
            User.is_active.is_(True),
        )
    ) or 0
    school_days_elapsed = (
        _weekdays_between(month_start, through_date)
        if through_date is not None
        else 0
    )
    expected_teacher_days = active_teacher_count * school_days_elapsed

    absent_teacher_days = 0
    if through_date is not None:
        absence_dates = db.scalars(
            select(TeacherAttendanceRecord.date)
            .join(User, User.id == TeacherAttendanceRecord.teacher_id)
            .where(
                TeacherAttendanceRecord.school_id == school_id,
                TeacherAttendanceRecord.date >= month_start,
                TeacherAttendanceRecord.date <= through_date,
                TeacherAttendanceRecord.status == AttendanceStatus.ABSENT,
                User.school_id == school_id,
                User.role == Role.TEACHER,
                User.is_active.is_(True),
            )
        ).all()
        absent_teacher_days = sum(day.weekday() < 5 for day in absence_dates)

    present_teacher_days = max(0, expected_teacher_days - absent_teacher_days)
    teacher_percentage = (
        round(100 * present_teacher_days / expected_teacher_days, 1)
        if expected_teacher_days
        else None
    )
    teachers = TeacherMonthlyAttendance(
        attendance_percentage=teacher_percentage,
        present_teacher_days=present_teacher_days,
        absent_teacher_days=absent_teacher_days,
        expected_teacher_days=expected_teacher_days,
        active_teacher_count=active_teacher_count,
        school_days_elapsed=school_days_elapsed,
    )

    return MonthlyAttendanceStatistics(
        month=month_start.strftime("%Y-%m"),
        through_date=through_date,
        students=students,
        teachers=teachers,
    )


def get_attendance_trend(
    db: Session,
    *,
    school_id: int,
    end_date: date,
    days: int,
) -> AttendanceTrend:
    start_date = end_date - timedelta(days=days - 1)
    daily_counts: dict[date, dict[AttendanceStatus, int]] = {}
    rows = db.execute(
        select(AttendanceRecord.date, AttendanceRecord.status, func.count())
        .where(
            AttendanceRecord.school_id == school_id,
            AttendanceRecord.date >= start_date,
            AttendanceRecord.date <= end_date,
        )
        .group_by(AttendanceRecord.date, AttendanceRecord.status)
        .order_by(AttendanceRecord.date)
    ).all()
    for recorded_date, status, count in rows:
        daily_counts.setdefault(recorded_date, {})[status] = count

    points = []
    for offset in range(days):
        point_date = start_date + timedelta(days=offset)
        counts = daily_counts.get(point_date, {})
        present_count = counts.get(AttendanceStatus.PRESENT, 0)
        late_count = counts.get(AttendanceStatus.LATE, 0)
        absent_count = counts.get(AttendanceStatus.ABSENT, 0)
        recorded_student_days = present_count + late_count + absent_count
        attended_count = present_count + late_count
        points.append(
            DailyAttendancePoint(
                date=point_date,
                present_count=present_count,
                late_count=late_count,
                absent_count=absent_count,
                recorded_student_days=recorded_student_days,
                attendance_percentage=(
                    round(100 * attended_count / recorded_student_days, 1)
                    if recorded_student_days
                    else None
                ),
            )
        )
    return AttendanceTrend(
        start_date=start_date,
        end_date=end_date,
        days=days,
        points=points,
    )
