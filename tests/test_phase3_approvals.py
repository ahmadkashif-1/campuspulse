from contextlib import contextmanager
from datetime import date, datetime, timedelta, timezone

from sqlalchemy import create_engine, func, inspect, select

from backend.app.core.database import _upgrade_action_queue_phase3_columns, get_db
from backend.app.models import (
    ActionQueue,
    ActionStatus,
    ActionType,
    AttendanceRecord,
    ClassRoom,
    ProxyAssignment,
    ProxyStatus,
    Role,
    Student,
    TeacherProfile,
    TimeSlot,
    TimetableEntry,
    User,
)
from backend.app.services.schedule_service import day_for_date


@contextmanager
def _session_for(client):
    dependency = client.app.dependency_overrides[get_db]
    generator = dependency()
    session = next(generator)
    try:
        yield session
    finally:
        session.close()
        generator.close()


def _token(client, role: str) -> str:
    response = client.post("/api/v1/auth/demo-login", json={"role": role})
    assert response.status_code == 200
    return response.json()["access_token"]


def _create_proxy_and_notice(client, target_date: date):
    with _session_for(client) as db:
        day = day_for_date(target_date)
        assert day is not None
        scheduled = db.scalar(
            select(TimetableEntry)
            .where(TimetableEntry.day_of_week == day)
            .order_by(TimetableEntry.classroom_id, TimetableEntry.timeslot_id)
        )
        assert scheduled is not None
        substitute = db.scalar(
            select(User)
            .where(
                User.role == Role.TEACHER,
                User.id != scheduled.teacher_id,
            )
            .order_by(User.id)
        )
        assert substitute is not None
        classroom = db.get(ClassRoom, scheduled.classroom_id)
        timeslot = db.get(TimeSlot, scheduled.timeslot_id)
        proxy = ProxyAssignment(
            school_id=scheduled.school_id,
            date=target_date,
            timeslot_id=scheduled.timeslot_id,
            classroom_id=scheduled.classroom_id,
            original_teacher_id=scheduled.teacher_id,
            substitute_teacher_id=substitute.id,
            match_reason="Seeded test proxy",
            status=ProxyStatus.PENDING_APPROVAL,
        )
        db.add(proxy)
        db.flush()
        action = ActionQueue(
            school_id=scheduled.school_id,
            action_type=ActionType.PROXY_NOTICE,
            recipient_name=substitute.full_name,
            recipient_whatsapp=substitute.phone or "",
            message_body=(
                f"Period {timeslot.period_number}, Grade {classroom.grade_level}-"
                f"{classroom.section}, Room {classroom.room_number}"
            ),
            status=ActionStatus.PENDING_APPROVAL,
            proxy_assignment_id=proxy.id,
        )
        db.add(action)
        db.commit()
        return proxy.id, action.id, scheduled.classroom_id, timeslot.period_number, substitute.id


def test_proxy_approval_dispatches_and_live_schedule_overlays_substitute(client):
    target_date = date.today() + timedelta(days=(7 - date.today().weekday()) % 7 or 7)
    proxy_id, action_id, classroom_id, period_number, substitute_id = _create_proxy_and_notice(
        client, target_date
    )
    headers = {"Authorization": f"Bearer {_token(client, 'PRINCIPAL')}"}

    approved = client.post(f"/api/v1/proxies/{proxy_id}/approve", headers=headers)
    assert approved.status_code == 200, approved.text
    assert approved.json()["proxy"]["status"] == "APPROVED"
    assert approved.json()["action"]["id"] == action_id
    assert approved.json()["action"]["status"] == "SENT"
    assert approved.json()["action"]["delivery_status"] == "DELIVERED_SANDBOX"
    assert approved.json()["action"]["delivery_provider"] == "sandbox"
    assert approved.json()["action"]["provider_message_id"].startswith("wamid.demo.")
    assert approved.json()["action"]["sent_at"]

    timetable = client.get(
        f"/api/v1/timetable/live?date={target_date.isoformat()}",
        headers=headers,
    )
    assert timetable.status_code == 200, timetable.text
    live_entry = next(
        item
        for item in timetable.json()["entries"]
        if item["classroom_id"] == classroom_id
        and item["period_number"] == period_number
    )
    assert live_entry["is_proxy"]
    assert live_entry["teacher_id"] == substitute_id
    assert live_entry["proxy_assignment_id"] == proxy_id

    outbox = client.get(
        "/api/v1/actions?status=SENT&action_type=PROXY_NOTICE",
        headers=headers,
    )
    assert outbox.status_code == 200
    assert any(item["id"] == action_id for item in outbox.json())


def test_editing_and_approving_absence_alert_sets_sent_time_and_notified(client):
    target_date = date.today() + timedelta(days=2)
    with _session_for(client) as db:
        student = db.scalar(select(Student).order_by(Student.id))
        assert student is not None
        record = AttendanceRecord(
            school_id=student.school_id,
            date=target_date,
            student_id=student.id,
            status="ABSENT",
            marked_by_teacher_id=None,
            whatsapp_notified=False,
        )
        db.add(record)
        db.flush()
        action = ActionQueue(
            school_id=student.school_id,
            action_type=ActionType.ABSENCE_ALERT,
            recipient_name="Parent",
            recipient_whatsapp=student.parent_whatsapp_number,
            message_body="Draft absence notice",
            status=ActionStatus.PENDING_APPROVAL,
            attendance_record_id=record.id,
        )
        db.add(action)
        db.commit()
        action_id, record_id = action.id, record.id

    headers = {"Authorization": f"Bearer {_token(client, 'PRINCIPAL')}"}
    edited_message = "Assalamu Alaikum, we recorded this absence. Please share the reason."
    response = client.post(
        f"/api/v1/actions/{action_id}/approve",
        json={"message_body": edited_message},
        headers=headers,
    )
    assert response.status_code == 200, response.text
    item = response.json()
    assert item["status"] == "SENT"
    assert item["message_body"] == edited_message
    assert item["sent_at"]
    assert item["delivery_status"] == "DELIVERED_SANDBOX"
    assert item["provider_message_id"].startswith("wamid.demo.")

    with _session_for(client) as db:
        updated_record = db.get(AttendanceRecord, record_id)
        assert updated_record is not None and updated_record.whatsapp_notified


def test_rejecting_proxy_dismisses_notice_and_creates_manual_reassignment(client):
    target_date = date.today() + timedelta(days=(7 - date.today().weekday()) % 7 or 7)
    proxy_id, _, _, _, original_substitute_id = _create_proxy_and_notice(
        client, target_date
    )
    with _session_for(client) as db:
        proxy = db.get(ProxyAssignment, proxy_id)
        day = day_for_date(target_date)
        assert proxy is not None and day is not None
        busy_teacher_ids = set(
            db.scalars(
                select(TimetableEntry.teacher_id).where(
                    TimetableEntry.school_id == proxy.school_id,
                    TimetableEntry.day_of_week == day,
                    TimetableEntry.timeslot_id == proxy.timeslot_id,
                )
            ).all()
        )
        candidates = db.execute(
            select(TeacherProfile, User)
            .join(User, User.id == TeacherProfile.user_id)
            .where(
                User.school_id == proxy.school_id,
                User.role == Role.TEACHER,
                User.is_active.is_(True),
                TeacherProfile.is_present_today.is_(True),
                TeacherProfile.user_id.not_in(
                    busy_teacher_ids | {proxy.original_teacher_id, original_substitute_id}
                ),
            )
        ).all()
        replacement_id = next(
            profile.user_id
            for profile, _ in candidates
            if (
                db.scalar(
                    select(func.count())
                    .select_from(TimetableEntry)
                    .where(
                        TimetableEntry.school_id == proxy.school_id,
                        TimetableEntry.day_of_week == day,
                        TimetableEntry.teacher_id == profile.user_id,
                    )
                )
                or 0
            )
            < profile.max_daily_periods
        )

    headers = {"Authorization": f"Bearer {_token(client, 'PRINCIPAL')}"}
    response = client.post(
        f"/api/v1/proxies/{proxy_id}/reject",
        json={"replacement_teacher_id": replacement_id},
        headers=headers,
    )
    assert response.status_code == 200, response.text
    assert response.json()["proxy"]["status"] == "REJECTED"
    assert response.json()["action"]["status"] == "DISMISSED"
    replacement = response.json()["replacement_proxy"]
    assert replacement["substitute_teacher_id"] == replacement_id
    assert replacement["status"] == "PENDING_APPROVAL"
    assert response.json()["replacement_action"]["status"] == "PENDING_APPROVAL"


def test_bulk_action_approval_handles_selected_and_all_pending_items(client):
    with _session_for(client) as db:
        school_id = db.scalar(select(User.school_id).where(User.role == Role.PRINCIPAL))
        actions = [
            ActionQueue(
                school_id=school_id,
                action_type=ActionType.PTM_INVITE,
                recipient_name=f"Parent {index}",
                recipient_whatsapp="+923001234567",
                message_body=f"Meeting invitation {index}",
                status=ActionStatus.PENDING_APPROVAL,
            )
            for index in range(3)
        ]
        db.add_all(actions)
        db.commit()
        action_ids = [action.id for action in actions]

    headers = {"Authorization": f"Bearer {_token(client, 'PRINCIPAL')}"}
    selected = client.post(
        "/api/v1/actions/bulk-approve",
        json={"action_ids": action_ids[:2]},
        headers=headers,
    )
    assert selected.status_code == 200, selected.text
    assert selected.json()["approved_count"] == 2
    assert {item["id"] for item in selected.json()["actions"]} == set(action_ids[:2])
    assert all(item["delivery_status"] == "DELIVERED_SANDBOX" for item in selected.json()["actions"])

    all_pending = client.post("/api/v1/actions/bulk-approve", headers=headers)
    assert all_pending.status_code == 200, all_pending.text
    assert all_pending.json()["approved_count"] >= 3
    assert action_ids[2] in {item["id"] for item in all_pending.json()["actions"]}


def test_teacher_workspace_and_parent_dashboard_are_role_scoped(client):
    target_date = date.today()
    with _session_for(client) as db:
        teacher = db.scalar(select(User).where(User.email == "senior.teacher@campuspulse.pk"))
        profile = db.get(TeacherProfile, teacher.id)
        day = day_for_date(target_date)
        expected_workload = (
            db.scalar(
                select(func.count())
                .select_from(TimetableEntry)
                .where(
                    TimetableEntry.school_id == teacher.school_id,
                    TimetableEntry.teacher_id == teacher.id,
                    TimetableEntry.day_of_week == day,
                )
            )
            if day is not None
            else 0
        )
        parent = db.scalar(select(User).where(User.email == "parent@campuspulse.pk"))
        child = db.scalar(
            select(Student)
            .where(Student.parent_user_id == parent.id)
            .order_by(Student.id)
        )
        assert child is not None
        child_attendance = db.scalars(
            select(AttendanceRecord).where(AttendanceRecord.student_id == child.id)
        ).all()
        expected_attendance_percentage = round(
            100
            * sum(
                record.status.value in ("PRESENT", "LATE")
                for record in child_attendance
            )
            / len(child_attendance),
            1,
        ) if child_attendance else 0.0
        expected_fee_status = child.fee_status.value
        sent = ActionQueue(
            school_id=parent.school_id,
            action_type=ActionType.ABSENCE_ALERT,
            recipient_name=parent.full_name,
            recipient_whatsapp=child.parent_whatsapp_number,
            message_body="Sent absence update for the family dashboard",
            status=ActionStatus.SENT,
            sent_at=datetime.now(timezone.utc),
            delivery_status="DELIVERED_SANDBOX",
            delivery_provider="sandbox",
            provider_message_id="wamid.demo.parent-dashboard",
        )
        db.add(sent)
        db.commit()
        expected_student_ids = {
            student.id
            for student in db.scalars(
                select(Student).where(Student.parent_user_id == parent.id)
            ).all()
        }

    teacher_headers = {"Authorization": f"Bearer {_token(client, 'TEACHER')}"}
    workspace = client.get("/api/v1/teacher/my-workspace", headers=teacher_headers)
    assert workspace.status_code == 200, workspace.text
    assert workspace.json()["star_rating"] == profile.star_rating
    assert workspace.json()["workload_count"] == expected_workload
    assert all(item["teacher_id"] == teacher.id for item in workspace.json()["timetable"])
    assert workspace.json()["workload_count"] <= workspace.json()["max_daily_periods"]

    parent_headers = {"Authorization": f"Bearer {_token(client, 'PARENT')}"}
    dashboard = client.get("/api/v1/parent/my-dashboard", headers=parent_headers)
    assert dashboard.status_code == 200, dashboard.text
    assert {child["student_id"] for child in dashboard.json()["children"]} == expected_student_ids
    child_summary = next(
        item
        for item in dashboard.json()["children"]
        if item["student_id"] == child.id
    )
    assert child_summary["attendance_record_count"] == len(child_attendance)
    assert child_summary["attendance_percentage"] == expected_attendance_percentage
    assert child_summary["fee_status"] == expected_fee_status
    assert any(
        "Sent absence update" in item["message_body"]
        for item in dashboard.json()["recent_notifications"]
    )
    assert client.get(
        "/api/v1/teacher/my-workspace",
        headers=parent_headers,
    ).status_code == 403
    assert client.get(
        "/api/v1/parent/my-dashboard",
        headers=teacher_headers,
    ).status_code == 403


def test_action_queue_migration_adds_phase3_fields_without_losing_rows():
    engine = create_engine("sqlite://")
    try:
        with engine.begin() as connection:
            connection.exec_driver_sql(
                "CREATE TABLE attendance_records (id INTEGER PRIMARY KEY)"
            )
            connection.exec_driver_sql(
                "CREATE TABLE proxy_assignments (id INTEGER PRIMARY KEY)"
            )
            connection.exec_driver_sql(
                "CREATE TABLE action_queue ("
                "id INTEGER PRIMARY KEY, school_id INTEGER NOT NULL, "
                "action_type VARCHAR(32) NOT NULL, recipient_name VARCHAR(160) NOT NULL, "
                "recipient_whatsapp VARCHAR(20) NOT NULL, message_body VARCHAR(2000) NOT NULL, "
                "status VARCHAR(32) NOT NULL, created_at DATETIME NOT NULL)"
            )
            connection.exec_driver_sql(
                "INSERT INTO action_queue VALUES "
                "(1, 2, 'PTM_INVITE', 'Parent', '+923001234567', 'Draft', "
                "'PENDING_APPROVAL', '2026-12-03 10:00:00')"
            )
        _upgrade_action_queue_phase3_columns(engine)
        column_names = {
            column["name"] for column in inspect(engine).get_columns("action_queue")
        }
        assert {
            "sent_at",
            "delivery_provider",
            "delivery_status",
            "provider_message_id",
            "attendance_record_id",
            "proxy_assignment_id",
        }.issubset(column_names)
        with engine.connect() as connection:
            row = connection.exec_driver_sql(
                "SELECT id, message_body, status FROM action_queue"
            ).one()
        assert tuple(row) == (1, "Draft", "PENDING_APPROVAL")
    finally:
        engine.dispose()


def test_whatsapp_cloud_adapter_records_meta_message_receipt(monkeypatch):
    from backend.app.services import whatsapp_sender

    calls = {}

    class FakeResponse:
        def raise_for_status(self):
            return None

        def json(self):
            return {"messages": [{"id": "wamid.cloud.message-123"}]}

    def fake_post(url, *, headers, json, timeout):
        calls.update(url=url, headers=headers, payload=json, timeout=timeout)
        return FakeResponse()

    monkeypatch.setattr(whatsapp_sender, "WHATSAPP_API_TOKEN", "test-token")
    monkeypatch.setattr(whatsapp_sender, "WHATSAPP_PHONE_NUMBER_ID", "phone-id")
    monkeypatch.setattr(whatsapp_sender.httpx, "post", fake_post)

    receipt = whatsapp_sender.send_whatsapp_message(
        "+923001234567",
        "CampusPulse test message",
    )

    assert receipt.provider == "meta_cloud"
    assert receipt.status == "ACCEPTED"
    assert receipt.message_id == "wamid.cloud.message-123"
    assert calls["url"].endswith("/v22.0/phone-id/messages")
    assert calls["headers"]["Authorization"] == "Bearer test-token"
    assert calls["payload"]["to"] == "923001234567"
    assert calls["payload"]["text"]["body"] == "CampusPulse test message"
