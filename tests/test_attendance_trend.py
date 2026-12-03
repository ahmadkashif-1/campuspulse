from datetime import date, timedelta


def _demo_token(client, role: str) -> str:
    response = client.post("/api/v1/auth/demo-login", json={"role": role})
    assert response.status_code == 200, response.text
    return response.json()["access_token"]


def test_principal_can_view_daily_attendance_breakdown(client):
    headers = {
        "Authorization": f"Bearer {_demo_token(client, 'PRINCIPAL')}"
    }
    end_date = date.today()
    response = client.get(
        f"/api/v1/principal/attendance-trend?date={end_date.isoformat()}&days=7",
        headers=headers,
    )

    assert response.status_code == 200, response.text
    trend = response.json()
    assert trend["days"] == 7
    assert trend["start_date"] == (end_date - timedelta(days=6)).isoformat()
    assert trend["end_date"] == end_date.isoformat()
    assert len(trend["points"]) == 7
    assert trend["points"][-1] == {
        "date": end_date.isoformat(),
        "present_count": 6,
        "late_count": 3,
        "absent_count": 3,
        "recorded_student_days": 12,
        "attendance_percentage": 75.0,
    }
    assert trend["points"][0]["attendance_percentage"] is None


def test_attendance_trend_is_principal_only_and_limits_ranges(client):
    teacher_headers = {
        "Authorization": f"Bearer {_demo_token(client, 'TEACHER')}"
    }
    denied = client.get(
        "/api/v1/principal/attendance-trend?days=7",
        headers=teacher_headers,
    )
    assert denied.status_code == 403

    principal_headers = {
        "Authorization": f"Bearer {_demo_token(client, 'PRINCIPAL')}"
    }
    invalid_range = client.get(
        "/api/v1/principal/attendance-trend?days=10",
        headers=principal_headers,
    )
    assert invalid_range.status_code == 422
