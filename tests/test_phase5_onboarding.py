from contextlib import contextmanager
from datetime import date

from sqlalchemy import create_engine, func, inspect, select

from backend.app.core.database import (
    _upgrade_school_branding_columns,
    get_db,
)
from backend.app.models import (
    ActionQueue,
    ActionType,
    ClassRoom,
    Role,
    School,
    Student,
    TeacherProfile,
    User,
    WhatsAppLanguage,
    Wing,
)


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


def _principal_headers(client) -> dict[str, str]:
    response = client.post("/api/v1/auth/demo-login", json={"role": "PRINCIPAL"})
    assert response.status_code == 200, response.text
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


def test_school_branding_update_persists_and_updates_language_default(client):
    headers = _principal_headers(client)
    initial = client.get("/api/v1/school/settings", headers=headers)
    assert initial.status_code == 200, initial.text
    assert initial.json()["default_whatsapp_lang"] == "ENGLISH"

    updated = client.put(
        "/api/v1/school/settings",
        headers=headers,
        json={
            "name": "Crescent Learning Academy",
            "city": "Lahore",
            "tagline": "Learning with purpose",
            "principal_name": "Amina Shah",
            "default_whatsapp_lang": "ROMAN_URDU",
            "logo_url": "https://school.example.invalid/brand.png",
        },
    )
    assert updated.status_code == 200, updated.text
    assert updated.json()["name"] == "Crescent Learning Academy"
    assert updated.json()["default_whatsapp_lang"] == "ROMAN_URDU"

    fetched = client.get("/api/v1/school/settings", headers=headers)
    assert fetched.status_code == 200
    assert fetched.json() == updated.json()
    teacher_login = client.post(
        "/api/v1/auth/demo-login",
        json={"role": "TEACHER"},
    )
    assert teacher_login.status_code == 200
    teacher_headers = {
        "Authorization": f"Bearer {teacher_login.json()['access_token']}"
    }
    assert client.put(
        "/api/v1/school/settings",
        headers=teacher_headers,
        json={
            "name": "Teacher Cannot Edit",
            "city": "Lahore",
        },
    ).status_code == 403
    assert client.put(
        "/api/v1/school/settings",
        headers=headers,
        json={
            "name": "Bad URL School",
            "city": "Lahore",
            "logo_url": "javascript:alert(1)",
        },
    ).status_code == 422


def test_student_and_teacher_csv_imports_are_idempotent_with_row_errors(client):
    headers = _principal_headers(client)
    student_template = client.get(
        "/api/v1/imports/templates/students",
        headers=headers,
    )
    teacher_template = client.get(
        "/api/v1/imports/templates/teachers",
        headers=headers,
    )
    assert student_template.status_code == 200
    assert "attachment; filename=\"students_template.csv\"" in student_template.headers["content-disposition"]
    assert student_template.text.splitlines()[0] == (
        "roll_number,full_name,grade_level,section,parent_name,parent_whatsapp,fee_status"
    )
    assert teacher_template.status_code == 200
    assert "attachment; filename=\"teachers_template.csv\"" in teacher_template.headers["content-disposition"]
    assert teacher_template.text.splitlines()[0] == (
        "employee_code,full_name,email,phone,primary_subject,secondary_subjects,"
        "wing_eligibility,star_rating,max_daily_periods"
    )

    students_csv = (
        "roll_number,full_name,grade_level,section,parent_name,parent_whatsapp,fee_status\n"
        "ONB-001,Sana Student,6,B,Nadia Parent,+923155550001,PAID\n"
        "ONB-BAD,Invalid Student,11,A,Other Parent,+923155550002,PENDING\n"
    )
    student_upload = client.post(
        "/api/v1/imports/students",
        headers=headers,
        files={"file": ("students.csv", students_csv.encode(), "text/csv")},
    )
    assert student_upload.status_code == 200, student_upload.text
    student_result = student_upload.json()
    assert (student_result["created"], student_result["updated"]) == (1, 0)
    assert student_result["errors"] == [
        {"row": 3, "message": "grade_level must be between 1 and 10"}
    ]

    repeated_student_csv = students_csv.splitlines()[0] + "\nONB-001,Sana Updated,6,B,Nadia Parent,+923155550001,OVERDUE\n"
    repeated_student_upload = client.post(
        "/api/v1/imports/students",
        headers=headers,
        files={"file": ("students.csv", repeated_student_csv.encode(), "text/csv")},
    )
    assert repeated_student_upload.status_code == 200, repeated_student_upload.text
    assert repeated_student_upload.json()["created"] == 0
    assert repeated_student_upload.json()["updated"] == 1

    teachers_csv = (
        "employee_code,full_name,email,phone,primary_subject,secondary_subjects,"
        "wing_eligibility,star_rating,max_daily_periods\n"
        "ONB-T-001,Rehan Teacher,rehan.teacher@example.invalid,+923155550003,"
        "Physics,\"Mathematics, Science\",SENIOR,4.6,6\n"
        "ONB-T-BAD,Bad Teacher,bad.teacher@example.invalid,+923155550004,"
        "Art,,BOTH,5.5,5\n"
    )
    teacher_upload = client.post(
        "/api/v1/imports/teachers",
        headers=headers,
        files={"file": ("teachers.csv", teachers_csv.encode(), "text/csv")},
    )
    assert teacher_upload.status_code == 200, teacher_upload.text
    teacher_result = teacher_upload.json()
    assert (teacher_result["created"], teacher_result["updated"]) == (1, 0)
    assert teacher_result["errors"] == [
        {"row": 3, "message": "star_rating must be between 1.0 and 5.0"}
    ]

    repeated_teacher_csv = teachers_csv.splitlines()[0] + (
        "\nONB-T-001,Rehan Updated,rehan.teacher@example.invalid,+923155550003,"
        "Physics,\"Mathematics, Science\",SENIOR,4.9,5\n"
    )
    repeated_teacher_upload = client.post(
        "/api/v1/imports/teachers",
        headers=headers,
        files={"file": ("teachers.csv", repeated_teacher_csv.encode(), "text/csv")},
    )
    assert repeated_teacher_upload.status_code == 200, repeated_teacher_upload.text
    assert repeated_teacher_upload.json()["created"] == 0
    assert repeated_teacher_upload.json()["updated"] == 1

    with _session_for(client) as db:
        school = db.scalar(select(School))
        student = db.scalar(
            select(Student).where(Student.roll_number == "ONB-001")
        )
        classroom = db.get(ClassRoom, student.classroom_id)
        teacher_profile = db.scalar(
            select(TeacherProfile).where(
                TeacherProfile.employee_code == "ONB-T-001"
            )
        )
        teacher_user = db.get(User, teacher_profile.user_id)
        assert school is not None
        assert student is not None and student.full_name == "Sana Updated"
        assert classroom is not None and classroom.wing == Wing.SENIOR
        assert teacher_profile is not None and teacher_profile.star_rating == 4.9
        assert teacher_user is not None and teacher_user.role == Role.TEACHER
        assert db.scalar(
            select(func.count())
            .select_from(User)
            .where(User.school_id == school.id, User.phone == "+923155550001")
        ) == 1
        assert db.scalar(
            select(func.count())
            .select_from(TeacherProfile)
            .where(TeacherProfile.employee_code == "ONB-T-001")
        ) == 1


def test_offline_whatsapp_drafts_cover_all_languages_and_school_default(
    client,
    monkeypatch,
):
    from backend.app.services import whatsapp_drafter

    monkeypatch.setattr(whatsapp_drafter, "GROQ_API_KEY", "")
    examples = {
        ActionType.ABSENCE_ALERT: {
            "parent_name": "Nadia",
            "student_name": "Areeba Malik",
            "grade_level": 6,
            "section": "B",
            "target_date": "2026-12-03",
            "school_name": "Crescent Learning Academy",
        },
        ActionType.PTM_INVITE: {
            "parent_name": "Nadia",
            "student_name": "Areeba Malik",
            "target_date": "2026-12-21",
            "time_window": "10:00 AM to 12:00 PM",
            "room_number": "C-06",
            "school_name": "Crescent Learning Academy",
        },
        ActionType.FEE_REMINDER: {
            "parent_name": "Nadia",
            "student_name": "Areeba Malik",
            "fee_status": "OVERDUE",
            "school_name": "Crescent Learning Academy",
        },
        ActionType.PROXY_NOTICE: {
            "teacher_name": "Rehan",
            "period_number": 3,
            "start_time": "09:20",
            "end_time": "10:00",
            "grade_level": 6,
            "section": "B",
            "room_number": "C-06",
            "subject_name": "Physics",
            "school_name": "Crescent Learning Academy",
        },
    }
    roman_markers = {
        ActionType.ABSENCE_ALERT: "ghair-hazir",
        ActionType.PTM_INVITE: "dawat",
        ActionType.FEE_REMINDER: "yaad dehani",
        ActionType.PROXY_NOTICE: "substitute period diya hai",
    }
    english_markers = {
        ActionType.ABSENCE_ALERT: "was marked absent",
        ActionType.PTM_INVITE: "parent-teacher meeting",
        ActionType.FEE_REMINDER: "fee installment is overdue",
        ActionType.PROXY_NOTICE: "substitute period",
    }

    for message_type, details in examples.items():
        english = whatsapp_drafter.draft_message(
            message_type,
            details,
            language=WhatsAppLanguage.ENGLISH,
        )
        roman = whatsapp_drafter.draft_message(
            message_type,
            details,
            language=WhatsAppLanguage.ROMAN_URDU,
        )
        bilingual = whatsapp_drafter.draft_message(
            message_type,
            details,
            language=WhatsAppLanguage.BILINGUAL,
        )
        assert english != roman != bilingual
        assert english_markers[message_type].casefold() in english.casefold()
        assert roman_markers[message_type].casefold() in roman.casefold()
        assert english in bilingual
        assert roman in bilingual
        assert "Crescent Learning Academy" in bilingual

    defaulted = whatsapp_drafter.draft_message(
        ActionType.FEE_REMINDER,
        {**examples[ActionType.FEE_REMINDER], "default_whatsapp_lang": "ROMAN_URDU"},
    )
    assert "yaad dehani" in defaulted

    headers = _principal_headers(client)
    settings_response = client.get("/api/v1/school/settings", headers=headers)
    settings_payload = settings_response.json()
    settings_payload["default_whatsapp_lang"] = "ROMAN_URDU"
    assert client.put(
        "/api/v1/school/settings",
        headers=headers,
        json=settings_payload,
    ).status_code == 200
    campaign = client.post(
        "/api/v1/campaigns/ptm",
        headers=headers,
        json={
            "target_date": date(2026, 12, 21).isoformat(),
            "time_window": "10:00 AM to 12:00 PM",
            "classroom_ids": [1],
        },
    )
    assert campaign.status_code == 200, campaign.text
    with _session_for(client) as db:
        action = db.get(ActionQueue, campaign.json()["action_ids"][0])
        assert action is not None
        assert "dawat" in action.message_body
        assert "Horizon International Academy" in action.message_body


def test_school_branding_startup_migration_is_safe_and_preserves_rows():
    engine = create_engine("sqlite://")
    try:
        with engine.begin() as connection:
            connection.exec_driver_sql(
                "CREATE TABLE schools ("
                "id INTEGER PRIMARY KEY, name VARCHAR(200) NOT NULL UNIQUE, "
                "city VARCHAR(100) NOT NULL, settings JSON NOT NULL, "
                "created_at DATETIME NOT NULL)"
            )
            connection.exec_driver_sql(
                "INSERT INTO schools (id, name, city, settings, created_at) "
                "VALUES (1, 'Legacy Academy', 'Lahore', '{}', '2026-12-03 08:00:00')"
            )

        _upgrade_school_branding_columns(engine)
        _upgrade_school_branding_columns(engine)
        columns = {
            column["name"] for column in inspect(engine).get_columns("schools")
        }
        assert {
            "tagline",
            "principal_name",
            "default_whatsapp_lang",
            "logo_url",
        }.issubset(columns)
        with engine.connect() as connection:
            row = connection.exec_driver_sql(
                "SELECT name, city, default_whatsapp_lang, tagline, logo_url "
                "FROM schools WHERE id = 1"
            ).one()
        assert tuple(row) == (
            "Legacy Academy",
            "Lahore",
            "ENGLISH",
            None,
            None,
        )
    finally:
        engine.dispose()
