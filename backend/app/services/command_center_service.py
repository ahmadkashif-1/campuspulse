from datetime import date

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from backend.app.models import (
    ActionQueue,
    ActionStatus,
    AttendanceRecord,
    AttendanceStatus,
    ClassRoom,
    FeeStatus,
    ProxyAssignment,
    ProxyStatus,
    School,
    Student,
    TeacherProfile,
    TimetableEntry,
    User,
)
from backend.app.schemas.phase4 import (
    PrincipalClassroomItem,
    PrincipalCommandCenter,
    PrincipalTeacherPulse,
)
from backend.app.services.schedule_service import day_for_date


def get_principal_command_center(
    db: Session, *, school_id: int, target_date: date
) -> PrincipalCommandCenter:
    school = db.get(School, school_id)
    if school is None:
        raise ValueError("School was not found")
    student_count = db.scalar(
        select(func.count()).select_from(Student).where(Student.school_id == school_id)
    ) or 0
    marked_count = db.scalar(
        select(func.count())
        .select_from(AttendanceRecord)
        .where(
            AttendanceRecord.school_id == school_id,
            AttendanceRecord.date == target_date,
        )
    ) or 0
    present_count = db.scalar(
        select(func.count())
        .select_from(AttendanceRecord)
        .where(
            AttendanceRecord.school_id == school_id,
            AttendanceRecord.date == target_date,
            AttendanceRecord.status.in_(
                [AttendanceStatus.PRESENT, AttendanceStatus.LATE]
            ),
        )
    ) or 0
    pending_count = db.scalar(
        select(func.count())
        .select_from(ActionQueue)
        .where(
            ActionQueue.school_id == school_id,
            ActionQueue.status == ActionStatus.PENDING_APPROVAL,
        )
    ) or 0
    overdue_count = db.scalar(
        select(func.count())
        .select_from(Student)
        .where(
            Student.school_id == school_id,
            Student.fee_status == FeeStatus.OVERDUE,
        )
    ) or 0

    weekday = day_for_date(target_date)
    scheduled_by_teacher: dict[int, int] = {}
    if weekday is not None:
        for teacher_id, count in db.execute(
            select(TimetableEntry.teacher_id, func.count())
            .where(
                TimetableEntry.school_id == school_id,
                TimetableEntry.day_of_week == weekday,
            )
            .group_by(TimetableEntry.teacher_id)
        ).all():
            scheduled_by_teacher[teacher_id] = count

    proxy_counts: dict[int, int] = {}
    relieved_counts: dict[int, int] = {}
    approved_proxies = db.scalars(
        select(ProxyAssignment).where(
            ProxyAssignment.school_id == school_id,
            ProxyAssignment.date == target_date,
            ProxyAssignment.status == ProxyStatus.APPROVED,
        )
    ).all()
    for proxy in approved_proxies:
        proxy_counts[proxy.substitute_teacher_id] = (
            proxy_counts.get(proxy.substitute_teacher_id, 0) + 1
        )
        relieved_counts[proxy.original_teacher_id] = (
            relieved_counts.get(proxy.original_teacher_id, 0) + 1
        )

    teacher_rows = db.execute(
        select(TeacherProfile, User)
        .join(User, User.id == TeacherProfile.user_id)
        .where(
            User.school_id == school_id,
            User.role == "TEACHER",
        )
        .order_by(User.full_name)
    ).all()
    teachers = [
        PrincipalTeacherPulse(
            teacher_id=profile.user_id,
            full_name=user.full_name,
            primary_subject=profile.primary_subject,
            wing_eligibility=profile.wing_eligibility,
            star_rating=profile.star_rating,
            daily_periods=max(
                0,
                scheduled_by_teacher.get(profile.user_id, 0)
                - relieved_counts.get(profile.user_id, 0),
            )
            + proxy_counts.get(profile.user_id, 0),
            max_daily_periods=profile.max_daily_periods,
            is_present_today=profile.is_present_today,
            is_active=user.is_active,
        )
        for profile, user in teacher_rows
    ]
    classrooms = [
        PrincipalClassroomItem(
            classroom_id=room.id,
            grade_level=room.grade_level,
            section=room.section,
            room_number=room.room_number,
        )
        for room in db.scalars(
            select(ClassRoom)
            .where(ClassRoom.school_id == school_id)
            .order_by(ClassRoom.grade_level, ClassRoom.section)
        ).all()
    ]
    return PrincipalCommandCenter(
        date=target_date,
        school_name=f"{school.name}, {school.city}",
        student_count=student_count,
        present_student_count=present_count,
        present_today_percent=(
            round(100 * present_count / marked_count, 1) if marked_count else None
        ),
        total_teacher_count=len(teachers),
        active_teacher_count=sum(teacher.is_active for teacher in teachers),
        absent_teacher_count=sum(
            teacher.is_active and not teacher.is_present_today for teacher in teachers
        ),
        pending_approval_count=pending_count,
        overdue_fee_count=overdue_count,
        teachers=teachers,
        classrooms=classrooms,
    )
