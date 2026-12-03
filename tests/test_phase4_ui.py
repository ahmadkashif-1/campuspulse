from contextlib import contextmanager
from datetime import date, timedelta

from backend.app.core.database import get_db
from backend.app.models import Student, User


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


def test_role_ui_and_school_workflows_smoke(client):
    page = client.get("/")
    assert page.status_code == 200
    assert 'id="principal-view"' in page.text
    assert 'id="teacher-view"' in page.text
    assert 'id="parent-view"' in page.text
    assert 'id="branding-form"' in page.text
    assert 'id="student-import-form"' in page.text
    assert 'id="teacher-import-form"' in page.text
    assert 'id="tab-overview"' in page.text
    assert 'id="tab-attendance"' in page.text
    assert 'id="principal-attendance-classroom"' in page.text
    assert 'id="submit-principal-attendance"' in page.text
    assert 'id="attendance-trend-range"' in page.text
    assert 'id="export-attendance-trend"' in page.text
    assert 'value="ROMAN_URDU"' in page.text
    assert "Built by Ahmad Kashif" in page.text
    assert 'href="https://pk.linkedin.com/in/ahmad-kashif-dev1"' in page.text
    assert 'href="https://github.com/ahmadkashif-1/campuspulse"' in page.text
    assert "Want this deployed and customized for your school?" in page.text
    assert 'class="creator-promo"' in page.text
    assert "FREE DEMO EDITION" in page.text
    assert "stronger security and an enhanced frontend" in page.text

    script = client.get("/static/app.js")
    stylesheet = client.get("/static/style.css")
    assert script.status_code == 200
    assert "loadPrincipalWorkspace" in script.text
    assert "submitAttendance" in script.text
    assert stylesheet.status_code == 200

    principal_headers = {
        "Authorization": f"Bearer {_demo_token(client, 'PRINCIPAL')}"
    }
    center_response = client.get(
        f"/api/v1/principal/command-center?date={date.today().isoformat()}",
        headers=principal_headers,
    )
    assert center_response.status_code == 200, center_response.text
    center = center_response.json()
    assert center["school_name"] == "Horizon International Academy, Metro Campus"
    assert center["student_count"] >= 60
    assert center["total_teacher_count"] == 15
    assert center["classrooms"]

    teacher_headers = {
        "Authorization": f"Bearer {_demo_token(client, 'TEACHER')}"
    }
    workspace_response = client.get(
        "/api/v1/teacher/my-workspace",
        headers=teacher_headers,
    )
    assert workspace_response.status_code == 200, workspace_response.text
    workspace = workspace_response.json()
    assert workspace["full_name"]
    assert workspace["star_rating"] > 0

    classroom_id = (
        workspace["assigned_classrooms"][0]["classroom_id"]
        if workspace["assigned_classrooms"]
        else center["classrooms"][0]["classroom_id"]
    )
    target_date = date.today() + timedelta(days=1)
    roster_response = client.get(
        f"/api/v1/attendance/classroom/{classroom_id}?date={target_date.isoformat()}",
        headers=teacher_headers,
    )
    assert roster_response.status_code == 200, roster_response.text
    roster = roster_response.json()["students"]
    assert roster

    attendance_records = [
        {
            "student_id": student["student_id"],
            "status": "ABSENT" if index == 0 else "PRESENT",
        }
        for index, student in enumerate(roster)
    ]
    attendance_response = client.post(
        "/api/v1/attendance/bulk",
        headers=teacher_headers,
        json={
            "classroom_id": classroom_id,
            "target_date": target_date.isoformat(),
            "records": attendance_records,
        },
    )
    assert attendance_response.status_code == 200, attendance_response.text
    assert attendance_response.json()["alerts_queued"] == 1

    repeated_attendance = client.post(
        "/api/v1/attendance/bulk",
        headers=teacher_headers,
        json={
            "classroom_id": classroom_id,
            "target_date": target_date.isoformat(),
            "records": attendance_records,
        },
    )
    assert repeated_attendance.status_code == 200, repeated_attendance.text
    assert repeated_attendance.json()["created_count"] == 0
    assert repeated_attendance.json()["alerts_queued"] == 0

    absent_student_id = roster[0]["student_id"]
    with _session_for(client) as db:
        absent_student = db.get(Student, absent_student_id)
        assert absent_student is not None
        parent = db.get(User, absent_student.parent_user_id)
        assert parent is not None
        parent_email = parent.email

    pending_response = client.get(
        "/api/v1/actions?status=PENDING_APPROVAL&action_type=ABSENCE_ALERT",
        headers=principal_headers,
    )
    assert pending_response.status_code == 200, pending_response.text
    alert = next(
        item
        for item in pending_response.json()
        if item["recipient_whatsapp"] == absent_student.parent_whatsapp_number
    )
    edited_message = "CampusPulse: please let us know why your child was absent today."
    approval_response = client.post(
        f"/api/v1/actions/{alert['id']}/approve",
        headers=principal_headers,
        json={"message_body": edited_message},
    )
    assert approval_response.status_code == 200, approval_response.text
    assert approval_response.json()["status"] == "SENT"
    assert approval_response.json()["message_body"] == edited_message
    assert approval_response.json()["delivery_status"] == "DELIVERED_SANDBOX"

    parent_login = client.post(
        "/api/v1/auth/login",
        json={"email": parent_email, "password": "campuspulse-demo"},
    )
    assert parent_login.status_code == 200, parent_login.text
    parent_headers = {
        "Authorization": f"Bearer {parent_login.json()['access_token']}"
    }
    dashboard = client.get(
        "/api/v1/parent/my-dashboard",
        headers=parent_headers,
    )
    assert dashboard.status_code == 200, dashboard.text
    assert any(
        child["student_id"] == absent_student_id
        for child in dashboard.json()["children"]
    )
    assert any(
        notification["message_body"] == edited_message
        for notification in dashboard.json()["recent_notifications"]
    )

    assert client.get(
        "/api/v1/principal/command-center",
        headers=teacher_headers,
    ).status_code == 403
