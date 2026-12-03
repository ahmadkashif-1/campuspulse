from contextlib import contextmanager
from datetime import date, timedelta

from sqlalchemy import func, select

from backend.app.core.database import get_db
from backend.app.models import TeacherAttendanceRecord, User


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


def _demo_token(client, role: str) -> str:
    response = client.post("/api/v1/auth/demo-login", json={"role": role})
    assert response.status_code == 200, response.text
    return response.json()["access_token"]


def _last_weekday_on_or_before(day: date) -> date:
    while day.weekday() >= 5:
        day -= timedelta(days=1)
    return day


def test_principal_can_view_monthly_student_and_teacher_attendance(client):
    page = client.get("/")
    assert 'id="tab-attendance-statistics"' in page.text
    assert 'id="attendance-stats-month"' in page.text

    principal_headers = {
        "Authorization": f"Bearer {_demo_token(client, 'PRINCIPAL')}"
    }
    month = date.today().strftime("%Y-%m")
    response = client.get(
        f"/api/v1/principal/attendance-statistics?month={month}",
        headers=principal_headers,
    )
    assert response.status_code == 200, response.text
    initial = response.json()
    assert initial["students"] == {
        "attendance_percentage": 75.0,
        "present_count": 6,
        "late_count": 3,
        "absent_count": 3,
        "recorded_student_days": 12,
    }
    assert initial["teachers"]["active_teacher_count"] == 15
    assert initial["teachers"]["absent_teacher_days"] == 0
    assert initial["teachers"]["attendance_percentage"] == 100.0

    with _session_for(client) as db:
        absent_teacher = db.scalar(
            select(User).where(User.email == "senior.teacher@campuspulse.pk")
        )
        assert absent_teacher is not None
        absent_teacher_id = absent_teacher.id

    target_date = _last_weekday_on_or_before(date.today())
    plan_request = {
        "target_date": target_date.isoformat(),
        "absent_teacher_id": absent_teacher_id,
    }
    marked_absent = client.post(
        "/api/v1/proxies/mark-teacher-absent",
        headers=principal_headers,
        json=plan_request,
    )
    assert marked_absent.status_code == 200, marked_absent.text

    absence_month = target_date.strftime("%Y-%m")
    updated = client.get(
        f"/api/v1/principal/attendance-statistics?month={absence_month}",
        headers=principal_headers,
    ).json()
    teacher_stats = updated["teachers"]
    expected_absent = (
        teacher_stats["active_teacher_count"] * teacher_stats["school_days_elapsed"]
    )
    assert teacher_stats["absent_teacher_days"] == 1
    assert teacher_stats["present_teacher_days"] == expected_absent - 1
    assert teacher_stats["attendance_percentage"] == round(
        100 * (expected_absent - 1) / expected_absent,
        1,
    )

    client.post(
        "/api/v1/proxies/mark-teacher-absent",
        headers=principal_headers,
        json=plan_request,
    )
    with _session_for(client) as db:
        assert db.scalar(
            select(func.count())
            .select_from(TeacherAttendanceRecord)
            .where(
                TeacherAttendanceRecord.teacher_id == absent_teacher_id,
                TeacherAttendanceRecord.date == target_date,
            )
        ) == 1


def test_monthly_attendance_statistics_are_principal_only_and_validate_month(client):
    teacher_headers = {"Authorization": f"Bearer {_demo_token(client, 'TEACHER')}"}
    denied = client.get(
        "/api/v1/principal/attendance-statistics",
        headers=teacher_headers,
    )
    assert denied.status_code == 403

    principal_headers = {
        "Authorization": f"Bearer {_demo_token(client, 'PRINCIPAL')}"
    }
    invalid_month = client.get(
        "/api/v1/principal/attendance-statistics?month=2026-13",
        headers=principal_headers,
    )
    assert invalid_month.status_code == 422
