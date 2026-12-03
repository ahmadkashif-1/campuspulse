from datetime import date, timedelta

import pytest
from sqlalchemy import delete, func, select
from sqlalchemy import create_engine, inspect

from backend.app.core.database import _upgrade_attendance_marker_column
from backend.app.models import (
    ActionQueue,
    ActionType,
    ClassRoom,
    DayOfWeek,
    FeeStatus,
    ProxyAssignment,
    School,
    Student,
    TeacherProfile,
    TimeSlot,
    TimetableEntry,
    User,
    Wing,
)
from backend.app.services.proxy_engine import generate_proxy_plan


def _next_monday() -> date:
    days_until_monday = (7 - date.today().weekday()) % 7
    return date.today() + timedelta(days=days_until_monday or 7)


def _prepare_proxy_case(db, *, candidate_count=2):
    db.execute(delete(ProxyAssignment))
    db.execute(delete(TimetableEntry))
    school = db.scalar(select(School).limit(1))
    absent = db.scalar(select(User).where(User.email == "senior.teacher@campuspulse.pk"))
    absent_profile = db.get(TeacherProfile, absent.id)
    profiles = db.scalars(
        select(TeacherProfile).where(TeacherProfile.user_id != absent.id).order_by(TeacherProfile.user_id)
    ).all()
    for profile in profiles:
        profile.is_present_today = False
    candidates = profiles[:candidate_count]
    classrooms = db.scalars(
        select(ClassRoom).where(ClassRoom.school_id == school.id).order_by(ClassRoom.grade_level)
    ).all()
    target_room = db.scalar(select(ClassRoom).where(ClassRoom.grade_level == 9))
    target_slot = db.scalar(select(TimeSlot).where(TimeSlot.period_number == 1))
    db.add(
        TimetableEntry(
            school_id=school.id,
            day_of_week=DayOfWeek.MONDAY,
            timeslot_id=target_slot.id,
            classroom_id=target_room.id,
            subject_name="Physics",
            teacher_id=absent.id,
        )
    )
    absent_profile.is_present_today = True
    return school, absent, candidates, classrooms, target_room, target_slot


def test_proxy_ranks_subject_match_and_star_rating_and_is_idempotent(seeded_session):
    db = seeded_session
    _, absent, candidates, _, target_room, _ = _prepare_proxy_case(db)
    matched, mismatched = candidates
    matched.is_present_today = True
    matched.wing_eligibility = Wing.SENIOR
    matched.primary_subject = "Physics"
    matched.star_rating = 4.2
    matched.max_daily_periods = 6
    mismatched.is_present_today = True
    mismatched.wing_eligibility = Wing.JUNIOR
    mismatched.primary_subject = "Art"
    mismatched.secondary_subjects = []
    mismatched.star_rating = 4.9
    mismatched.max_daily_periods = 6
    db.flush()

    plan = generate_proxy_plan(db, _next_monday(), absent.id)
    result = next(item for item in plan.periods if item.classroom_id == target_room.id)
    assert plan.covered_count == 1
    assert result.substitute_teacher_id == matched.user_id
    assert result.candidate_scores[0].score == pytest.approx(132.0)
    assert result.candidate_scores[0].eligible
    assert result.candidate_scores[1].score == pytest.approx(-51.0)
    assert not result.candidate_scores[1].eligible
    assert "Physics Specialist" in result.match_reason
    assert "Free in Period 1" in result.match_reason
    proxy_notice = db.scalar(
        select(ActionQueue).where(ActionQueue.action_type == ActionType.PROXY_NOTICE)
    )
    assert "Period 1" in proxy_notice.message_body
    assert "Physics" in proxy_notice.message_body

    db.commit()
    second_plan = generate_proxy_plan(db, _next_monday(), absent.id)
    assert second_plan.covered_count == 1
    assert second_plan.periods[0].assignment_id == result.assignment_id
    assert db.scalar(
        select(func.count())
        .select_from(ProxyAssignment)
        .where(ProxyAssignment.date == _next_monday(), ProxyAssignment.original_teacher_id == absent.id)
    ) == 1
    assert db.scalar(
        select(func.count())
        .select_from(ActionQueue)
        .where(ActionQueue.action_type == ActionType.PROXY_NOTICE)
    ) == 1


def test_proxy_never_assigns_teacher_at_capacity_or_already_booked(seeded_session):
    db = seeded_session
    school, absent, candidates, classrooms, target_room, target_slot = _prepare_proxy_case(db)
    maxed, busy = candidates
    for profile in (maxed, busy):
        profile.is_present_today = True
        profile.wing_eligibility = Wing.SENIOR
        profile.primary_subject = "Physics"
        profile.max_daily_periods = 6
    maxed.star_rating = 5.0
    busy.star_rating = 4.0
    maxed_entries = [
        TimetableEntry(
            school_id=school.id,
            day_of_week=DayOfWeek.MONDAY,
            timeslot_id=db.scalar(select(TimeSlot).where(TimeSlot.period_number == period)).id,
            classroom_id=classrooms[period - 1].id,
            subject_name="Physics",
            teacher_id=maxed.user_id,
        )
        for period in (2, 3, 5, 6, 7, 8)
    ]
    busy_room = classrooms[7]
    busy_entry = TimetableEntry(
        school_id=school.id,
        day_of_week=DayOfWeek.MONDAY,
        timeslot_id=target_slot.id,
        classroom_id=busy_room.id,
        subject_name="Physics",
        teacher_id=busy.user_id,
    )
    db.add_all([*maxed_entries, busy_entry])
    db.flush()

    plan = generate_proxy_plan(db, _next_monday(), absent.id)
    result = next(item for item in plan.periods if item.classroom_id == target_room.id)
    assert result.assignment_id is None
    assert result.uncovered_reason
    scores = {candidate.teacher_id: candidate for candidate in result.candidate_scores}
    assert not scores[maxed.user_id].eligible
    assert "daily period limit reached" in " ".join(scores[maxed.user_id].explanation)
    assert not scores[busy.user_id].eligible
    assert "already teaching" in " ".join(scores[busy.user_id].explanation)
    assert db.scalar(select(func.count()).select_from(ProxyAssignment)) == 0


def _principal_token(client) -> str:
    response = client.post("/api/v1/auth/demo-login", json={"role": "PRINCIPAL"})
    assert response.status_code == 200
    return response.json()["access_token"]


def test_absence_alerts_are_queued_once_for_idempotent_attendance(client, monkeypatch):
    from backend.app.services import whatsapp_drafter

    monkeypatch.setattr(whatsapp_drafter, "GROQ_API_KEY", "")
    token = _principal_token(client)
    headers = {"Authorization": f"Bearer {token}"}
    classroom = client.get(
        "/api/v1/attendance/classroom/1?date=2026-12-20",
        headers=headers,
    ).json()
    students = classroom["students"]
    payload = {
        "classroom_id": 1,
        "target_date": "2026-12-20",
        "records": [
            {"student_id": student["student_id"], "status": "ABSENT" if index == 0 else "PRESENT"}
            for index, student in enumerate(students)
        ],
    }

    first = client.post("/api/v1/attendance/bulk", json=payload, headers=headers)
    assert first.status_code == 200, first.text
    assert first.json()["created_count"] == len(students)
    assert first.json()["alerts_queued"] == 1
    assert first.json()["records"][0]["status"] == "ABSENT"
    assert not first.json()["records"][0]["whatsapp_notified"]

    second = client.post("/api/v1/attendance/bulk", json=payload, headers=headers)
    assert second.status_code == 200, second.text
    assert second.json()["updated_count"] == len(students)
    assert second.json()["alerts_queued"] == 0


def test_proxy_api_requires_principal_and_lists_generated_assignments(client):
    principal_token = _principal_token(client)
    teacher_login = client.post("/api/v1/auth/demo-login", json={"role": "TEACHER"})
    assert teacher_login.status_code == 200
    teacher_token = teacher_login.json()["access_token"]
    absent_teacher_id = teacher_login.json()["user"]["id"]
    target_date = _next_monday()

    denied = client.post(
        "/api/v1/proxies/mark-teacher-absent",
        json={"target_date": target_date.isoformat(), "absent_teacher_id": absent_teacher_id},
        headers={"Authorization": f"Bearer {teacher_token}"},
    )
    assert denied.status_code == 403

    planned = client.post(
        "/api/v1/proxies/mark-teacher-absent",
        json={"target_date": target_date.isoformat(), "absent_teacher_id": absent_teacher_id},
        headers={"Authorization": f"Bearer {principal_token}"},
    )
    assert planned.status_code == 200, planned.text
    listed = client.get(
        f"/api/v1/proxies?date={target_date.isoformat()}&status=PENDING_APPROVAL",
        headers={"Authorization": f"Bearer {principal_token}"},
    )
    assert listed.status_code == 200
    assert len(listed.json()) == planned.json()["covered_count"]


def test_offline_ptm_and_fee_campaigns_queue_personalized_drafts(client, monkeypatch):
    from backend.app.services import whatsapp_drafter

    monkeypatch.setattr(whatsapp_drafter, "GROQ_API_KEY", "")
    token = _principal_token(client)
    headers = {"Authorization": f"Bearer {token}"}
    ptm = client.post(
        "/api/v1/campaigns/ptm",
        json={
            "target_date": "2026-12-21",
            "time_window": "10:00 AM to 12:00 PM",
            "classroom_ids": [1],
        },
        headers=headers,
    )
    assert ptm.status_code == 200, ptm.text
    assert ptm.json()["queued_count"] == 6

    fees = client.post(
        "/api/v1/campaigns/fee-reminders",
        json={"classroom_ids": [1]},
        headers=headers,
    )
    assert fees.status_code == 200, fees.text
    assert fees.json()["queued_count"] == 4

    actions = client.get("/api/v1/principal/overview", headers=headers)
    assert actions.json()["pending_action_count"] >= 12


def test_offline_campaign_drafts_include_student_and_meeting_or_fee_details(
    seeded_session, monkeypatch
):
    from backend.app.services import whatsapp_drafter
    from backend.app.services.campaign_service import (
        generate_fee_reminders,
        generate_ptm_campaign,
    )

    monkeypatch.setattr(whatsapp_drafter, "GROQ_API_KEY", "")
    db = seeded_session
    school_id = db.scalar(select(School.id).limit(1))
    classroom = db.scalar(select(ClassRoom).where(ClassRoom.grade_level == 1))
    student = db.scalar(
        select(Student)
        .where(Student.classroom_id == classroom.id)
        .order_by(Student.roll_number)
        .limit(1)
    )

    ptm = generate_ptm_campaign(
        db,
        school_id=school_id,
        target_date=date(2026, 12, 21),
        time_window="10:00 AM to 12:00 PM",
        classroom_ids=[classroom.id],
    )
    ptm_action = db.get(ActionQueue, ptm.action_ids[0])
    assert student.full_name in ptm_action.message_body
    assert "10:00 AM to 12:00 PM" in ptm_action.message_body
    assert classroom.room_number in ptm_action.message_body
    assert "Monday, 21 December 2026" in ptm_action.message_body

    fees = generate_fee_reminders(
        db,
        school_id=school_id,
        classroom_ids=[classroom.id],
        fee_statuses=[FeeStatus.OVERDUE],
    )
    assert fees.queued_count == 2
    fee_actions = [db.get(ActionQueue, action_id) for action_id in fees.action_ids]
    assert all("overdue" in action.message_body for action in fee_actions)


def test_existing_sqlite_attendance_data_survives_principal_marker_migration():
    engine = create_engine("sqlite://")
    try:
        with engine.begin() as connection:
            connection.exec_driver_sql(
                "CREATE TABLE attendance_records ("
                "id INTEGER PRIMARY KEY, school_id INTEGER NOT NULL, date DATE NOT NULL, "
                "student_id INTEGER NOT NULL, status VARCHAR(16) NOT NULL, "
                "marked_by_teacher_id INTEGER NOT NULL, whatsapp_notified BOOLEAN NOT NULL)"
            )
            connection.exec_driver_sql(
                "INSERT INTO attendance_records VALUES "
                "(1, 2, '2026-12-03', 3, 'PRESENT', 4, 0)"
            )

        _upgrade_attendance_marker_column(engine)

        marker = next(
            column
            for column in inspect(engine).get_columns("attendance_records")
            if column["name"] == "marked_by_teacher_id"
        )
        assert marker["nullable"]
        with engine.connect() as connection:
            row = connection.exec_driver_sql(
                "SELECT id, school_id, marked_by_teacher_id FROM attendance_records"
            ).one()
        assert tuple(row) == (1, 2, 4)
    finally:
        engine.dispose()
