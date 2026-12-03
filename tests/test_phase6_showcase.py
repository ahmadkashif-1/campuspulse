from contextlib import contextmanager
from datetime import date

from pptx import Presentation
from sqlalchemy import func, select

from backend.app.core.database import get_db
from backend.app.models import (
    AttendanceStatus,
    ClassRoom,
    FeeStatus,
    School,
    Student,
    TeacherAttendanceRecord,
    User,
    Wing,
)
from scripts.generate_pitch_deck import build_deck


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


def test_demo_reset_restores_international_showcase_and_is_principal_only(client):
    page = client.get("/")
    script = client.get("/static/app.js")
    assert page.status_code == 200
    assert 'id="reset-demo"' in page.text
    assert script.status_code == 200
    assert "/api/v1/demo/reset" in script.text

    with _session_for(client) as db:
        unrelated_school = School(name="Independent Academy", city="Harbor City")
        db.add(unrelated_school)
        db.flush()
        other_classroom = ClassRoom(
            school_id=unrelated_school.id,
            grade_level=1,
            section="A",
            wing=Wing.JUNIOR,
            room_number="IA-01",
        )
        db.add(other_classroom)
        db.flush()
        db.add(
            Student(
                school_id=unrelated_school.id,
                roll_number="IA-01-01",
                full_name="Taylor Morgan",
                classroom_id=other_classroom.id,
                parent_whatsapp_number="+1-555-010-1999",
                fee_status=FeeStatus.PAID,
            )
        )
        db.commit()
        unrelated_school_id = unrelated_school.id
        teacher = db.scalar(
            select(User).where(User.email == "senior.teacher@campuspulse.pk")
        )
        assert teacher is not None
        db.add(
            TeacherAttendanceRecord(
                school_id=teacher.school_id,
                teacher_id=teacher.id,
                date=date.today(),
                status=AttendanceStatus.ABSENT,
            )
        )
        db.commit()

    parent_headers = {"Authorization": f"Bearer {_demo_token(client, 'PARENT')}"}
    denied = client.post("/api/v1/demo/reset", headers=parent_headers)
    assert denied.status_code == 403

    principal_headers = {"Authorization": f"Bearer {_demo_token(client, 'PRINCIPAL')}"}
    response = client.post("/api/v1/demo/reset", headers=principal_headers)
    assert response.status_code == 200, response.text
    assert response.json() == {
        "message": "Demo data reset successfully",
        "school_name": "Horizon International Academy",
        "city": "Metro Campus",
        "student_count": 60,
        "teacher_count": 15,
    }

    refreshed_token = _demo_token(client, "PRINCIPAL")
    refreshed_headers = {"Authorization": f"Bearer {refreshed_token}"}
    settings = client.get("/api/v1/school/settings", headers=refreshed_headers)
    assert settings.status_code == 200
    assert settings.json()["tagline"] == "Autonomous Academic Operations & Parent Engagement OS"
    assert settings.json()["principal_name"] == "Dr. Eleanor Vance"
    assert settings.json()["default_whatsapp_lang"] == "ENGLISH"
    with _session_for(client) as db:
        assert db.get(School, unrelated_school_id) is not None
        assert db.scalar(
            select(func.count()).select_from(Student).where(Student.school_id == unrelated_school_id)
        ) == 1
        demo_school = db.scalar(
            select(School).where(School.name == "Horizon International Academy")
        )
        assert demo_school is not None
        assert db.scalar(
            select(func.count())
            .select_from(TeacherAttendanceRecord)
            .where(TeacherAttendanceRecord.school_id == demo_school.id)
        ) == 0


def test_pitch_deck_has_ten_slides_and_requested_core_copy(tmp_path):
    deck_path = build_deck(tmp_path / "CampusPulse_Executive_Pitch.pptx")
    presentation = Presentation(deck_path)
    assert len(presentation.slides) == 10
    for slide in presentation.slides:
        for shape in slide.shapes:
            assert shape.left >= 0
            assert shape.top >= 0
            assert shape.left + shape.width <= presentation.slide_width
            assert shape.top + shape.height <= presentation.slide_height

    slide_text = [
        "\n".join(shape.text for shape in slide.shapes if shape.has_text_frame)
        for slide in presentation.slides
    ]
    assert "CampusPulse AI" in slide_text[0]
    assert "Zero Unattended Classes" in slide_text[0]
    assert "The Daily Cost of Manual Operations" in slide_text[1]
    assert "The Principal Decides" in slide_text[5]
    assert "90%" in slide_text[7]
    assert "14 DAYS" in slide_text[8]
    assert "60-Second" in slide_text[9]
