from datetime import date

from sqlalchemy import select
from sqlalchemy.orm import Session, aliased

from backend.app.models import (
    ClassRoom,
    DayOfWeek,
    ProxyAssignment,
    ProxyStatus,
    TeacherProfile,
    TimeSlot,
    TimetableEntry,
    User,
)
from backend.app.schemas.phase3 import (
    AssignedClassroom,
    LiveTimetableItem,
    LiveTimetableResponse,
    TeacherWorkspaceResponse,
)

WEEKDAYS = (
    DayOfWeek.MONDAY,
    DayOfWeek.TUESDAY,
    DayOfWeek.WEDNESDAY,
    DayOfWeek.THURSDAY,
    DayOfWeek.FRIDAY,
)


def day_for_date(target_date: date) -> DayOfWeek | None:
    return WEEKDAYS[target_date.weekday()] if target_date.weekday() < len(WEEKDAYS) else None


def get_live_timetable(
    db: Session,
    *,
    school_id: int,
    target_date: date,
    requested_day: DayOfWeek | None = None,
) -> LiveTimetableResponse:
    day = requested_day or day_for_date(target_date)
    if day is None:
        return LiveTimetableResponse(date=target_date, day_of_week=None, entries=[])

    statement = (
        select(TimetableEntry, ClassRoom, TimeSlot, User)
        .join(ClassRoom, ClassRoom.id == TimetableEntry.classroom_id)
        .join(TimeSlot, TimeSlot.id == TimetableEntry.timeslot_id)
        .join(User, User.id == TimetableEntry.teacher_id)
        .where(
            TimetableEntry.school_id == school_id,
            TimetableEntry.day_of_week == day,
            ClassRoom.school_id == school_id,
            TimeSlot.school_id == school_id,
            User.school_id == school_id,
        )
    )
    regular_rows = db.execute(statement).all()

    substitute_user = aliased(User)
    original_user = aliased(User)
    approved_proxies = db.execute(
        select(ProxyAssignment, substitute_user, original_user)
        .join(substitute_user, substitute_user.id == ProxyAssignment.substitute_teacher_id)
        .join(original_user, original_user.id == ProxyAssignment.original_teacher_id)
        .where(
            ProxyAssignment.school_id == school_id,
            ProxyAssignment.date == target_date,
            ProxyAssignment.status == ProxyStatus.APPROVED,
            substitute_user.school_id == school_id,
            original_user.school_id == school_id,
        )
    ).all()
    proxy_by_slot = {
        (proxy.classroom_id, proxy.timeslot_id, proxy.original_teacher_id): (
            proxy,
            substitute,
            original,
        )
        for proxy, substitute, original in approved_proxies
    }

    entries: list[LiveTimetableItem] = []
    for timetable_entry, classroom, timeslot, scheduled_teacher in regular_rows:
        proxy_data = proxy_by_slot.get(
            (classroom.id, timeslot.id, timetable_entry.teacher_id)
        )
        if proxy_data is None:
            entries.append(
                LiveTimetableItem(
                    date=target_date,
                    day_of_week=day.value,
                    period_number=timeslot.period_number,
                    timeslot_id=timeslot.id,
                    start_time=timeslot.start_time,
                    end_time=timeslot.end_time,
                    classroom_id=classroom.id,
                    grade_level=classroom.grade_level,
                    section=classroom.section,
                    room_number=classroom.room_number,
                    subject_name=timetable_entry.subject_name,
                    teacher_id=scheduled_teacher.id,
                    teacher_name=scheduled_teacher.full_name,
                    is_proxy=False,
                )
            )
            continue

        proxy, substitute, original = proxy_data
        entries.append(
            LiveTimetableItem(
                date=target_date,
                day_of_week=day.value,
                period_number=timeslot.period_number,
                timeslot_id=timeslot.id,
                start_time=timeslot.start_time,
                end_time=timeslot.end_time,
                classroom_id=classroom.id,
                grade_level=classroom.grade_level,
                section=classroom.section,
                room_number=classroom.room_number,
                subject_name=timetable_entry.subject_name,
                teacher_id=substitute.id,
                teacher_name=substitute.full_name,
                is_proxy=True,
                original_teacher_id=original.id,
                original_teacher_name=original.full_name,
                proxy_assignment_id=proxy.id,
            )
        )

    entries.sort(key=lambda item: (item.period_number, item.grade_level, item.section))
    return LiveTimetableResponse(
        date=target_date,
        day_of_week=day.value,
        entries=entries,
    )


def get_teacher_workspace(
    db: Session, *, school_id: int, teacher: User, target_date: date
) -> TeacherWorkspaceResponse:
    profile = db.get(TeacherProfile, teacher.id)
    if profile is None:
        raise ValueError("Teacher profile is not configured")
    schedule = get_live_timetable(
        db,
        school_id=school_id,
        target_date=target_date,
    )
    teacher_entries = [
        entry for entry in schedule.entries if entry.teacher_id == teacher.id
    ]
    classrooms: dict[int, AssignedClassroom] = {}
    for entry in teacher_entries:
        assigned = classrooms.get(entry.classroom_id)
        if assigned is None:
            classrooms[entry.classroom_id] = AssignedClassroom(
                classroom_id=entry.classroom_id,
                grade_level=entry.grade_level,
                section=entry.section,
                room_number=entry.room_number,
                proxy_periods=int(entry.is_proxy),
            )
        elif entry.is_proxy:
            assigned.proxy_periods += 1
    return TeacherWorkspaceResponse(
        date=target_date,
        teacher_id=teacher.id,
        full_name=teacher.full_name,
        primary_subject=profile.primary_subject,
        star_rating=profile.star_rating,
        max_daily_periods=profile.max_daily_periods,
        workload_count=len(teacher_entries),
        timetable=teacher_entries,
        assigned_classrooms=sorted(
            classrooms.values(),
            key=lambda item: (item.grade_level, item.section),
        ),
    )
