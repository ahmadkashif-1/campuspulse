from datetime import date

import pytest
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError

from backend.app.models import (
    AttendanceRecord,
    ClassRoom,
    FeeStatus,
    School,
    Student,
    TeacherProfile,
    TimeSlot,
    TimetableEntry,
    User,
)
from scripts.seed_demo import seed_database


def test_seed_populates_expected_school_data(seeded_session):
    db = seeded_session
    assert db.scalar(select(func.count()).select_from(School)) == 1
    assert db.scalar(select(func.count()).select_from(User).where(User.role == "TEACHER")) == 15
    assert db.scalar(select(func.count()).select_from(TeacherProfile)) == 15
    assert db.scalar(select(func.count()).select_from(ClassRoom)) == 10
    assert db.scalar(select(func.count()).select_from(Student)) == 60
    assert db.scalar(select(func.count()).select_from(TimeSlot)) == 8
    assert db.scalar(select(func.count()).select_from(TimetableEntry)) == 350
    assert db.scalar(select(func.count()).select_from(AttendanceRecord)) == 12
    assert db.scalar(select(func.count()).select_from(Student).where(Student.fee_status == FeeStatus.PAID)) > 0
    assert db.scalar(select(func.count()).select_from(Student).where(Student.fee_status == FeeStatus.OVERDUE)) > 0
    assert db.scalar(select(func.count()).select_from(AttendanceRecord).where(AttendanceRecord.date == date.today())) == 12


def test_seed_is_idempotent(seeded_session):
    db = seeded_session
    before = (
        db.scalar(select(func.count()).select_from(User)),
        db.scalar(select(func.count()).select_from(Student)),
        db.scalar(select(func.count()).select_from(TimetableEntry)),
        db.scalar(select(func.count()).select_from(AttendanceRecord)),
    )
    seed_database(db)
    after = (
        db.scalar(select(func.count()).select_from(User)),
        db.scalar(select(func.count()).select_from(Student)),
        db.scalar(select(func.count()).select_from(TimetableEntry)),
        db.scalar(select(func.count()).select_from(AttendanceRecord)),
    )
    assert after == before


def test_seeded_timetable_has_no_teacher_or_class_conflicts(seeded_session):
    db = seeded_session
    teacher_conflicts = db.execute(
        select(
            TimetableEntry.day_of_week,
            TimetableEntry.timeslot_id,
            TimetableEntry.teacher_id,
            func.count(),
        )
        .group_by(TimetableEntry.day_of_week, TimetableEntry.timeslot_id, TimetableEntry.teacher_id)
        .having(func.count() > 1)
    ).all()
    class_conflicts = db.execute(
        select(
            TimetableEntry.day_of_week,
            TimetableEntry.timeslot_id,
            TimetableEntry.classroom_id,
            func.count(),
        )
        .group_by(TimetableEntry.day_of_week, TimetableEntry.timeslot_id, TimetableEntry.classroom_id)
        .having(func.count() > 1)
    ).all()
    assert teacher_conflicts == []
    assert class_conflicts == []
    daily_loads = db.execute(
        select(
            TimetableEntry.day_of_week,
            TimetableEntry.teacher_id,
            func.count(),
        )
        .group_by(TimetableEntry.day_of_week, TimetableEntry.teacher_id)
    ).all()
    assert max(load for _, _, load in daily_loads) <= 6


def test_database_constraints_reject_duplicate_attendance(seeded_session):
    db = seeded_session
    existing = db.scalar(select(AttendanceRecord).limit(1))
    duplicate = AttendanceRecord(
        school_id=existing.school_id,
        date=existing.date,
        student_id=existing.student_id,
        status=existing.status,
        marked_by_teacher_id=existing.marked_by_teacher_id,
        whatsapp_notified=False,
    )
    db.add(duplicate)
    with pytest.raises(IntegrityError):
        db.flush()
    db.rollback()
