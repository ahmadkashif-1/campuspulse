import csv
import math
import re
import secrets
from io import StringIO

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from backend.app.core.security import hash_password
from backend.app.models import (
    ClassRoom,
    FeeStatus,
    Role,
    School,
    Student,
    TeacherProfile,
    User,
    Wing,
)
from backend.app.schemas.onboarding import ImportRowError, ImportSummary

_STUDENT_COLUMNS = (
    "roll_number",
    "full_name",
    "grade_level",
    "section",
    "parent_name",
    "parent_whatsapp",
    "fee_status",
)
_TEACHER_COLUMNS = (
    "employee_code",
    "full_name",
    "email",
    "phone",
    "primary_subject",
    "secondary_subjects",
    "wing_eligibility",
    "star_rating",
    "max_daily_periods",
)
_PHONE_PATTERN = re.compile(r"^\+?[1-9]\d{6,14}$")
_EMAIL_PATTERN = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def _read_csv(
    csv_text: str,
    required_columns: tuple[str, ...],
) -> tuple[list[tuple[int, dict[str, str | None]]], list[ImportRowError]]:
    reader = csv.DictReader(StringIO(csv_text), strict=True)
    if reader.fieldnames is None:
        return [], [ImportRowError(row=1, message="CSV header row is required")]

    normalized_headers = [header.strip().lower() for header in reader.fieldnames]
    if len(normalized_headers) != len(set(normalized_headers)):
        return [], [ImportRowError(row=1, message="CSV contains duplicate column names")]
    reader.fieldnames = normalized_headers
    missing_columns = sorted(set(required_columns) - set(normalized_headers))
    if missing_columns:
        return [], [
            ImportRowError(
                row=1,
                message=f"Missing required columns: {', '.join(missing_columns)}",
            )
        ]

    rows: list[tuple[int, dict[str, str | None]]] = []
    errors: list[ImportRowError] = []
    try:
        for row in reader:
            row_number = reader.line_num
            if not any((value or "").strip() for value in row.values() if value is not None):
                continue
            if None in row:
                errors.append(
                    ImportRowError(
                        row=row_number,
                        message="Row has more values than the CSV header",
                    )
                )
                continue
            rows.append((row_number, row))
    except csv.Error as exc:
        errors.append(
            ImportRowError(
                row=max(reader.line_num, 2),
                message=f"Invalid CSV syntax: {exc}",
            )
        )
    return rows, errors


def _required(row: dict[str, str | None], column: str) -> str:
    value = (row.get(column) or "").strip()
    if not value:
        raise ValueError(f"{column} is required")
    return value


def _phone(value: str, column: str) -> str:
    normalized = re.sub(r"[\s().-]", "", value)
    if not _PHONE_PATTERN.fullmatch(normalized):
        raise ValueError(f"{column} must be a valid international phone number")
    if len(normalized) > 20:
        raise ValueError(f"{column} must be at most 20 characters")
    return normalized


def _import_password() -> str:
    return hash_password(secrets.token_urlsafe(32))


def _classroom(
    db: Session,
    *,
    school_id: int,
    grade_level: int,
    section: str,
) -> ClassRoom:
    classroom = db.scalar(
        select(ClassRoom).where(
            ClassRoom.school_id == school_id,
            ClassRoom.grade_level == grade_level,
            ClassRoom.section == section,
        )
    )
    if classroom is not None:
        return classroom

    wing = Wing.JUNIOR if grade_level <= 5 else Wing.SENIOR
    room_number = f"IMP-{grade_level}-{section}"
    suffix = 1
    while db.scalar(
        select(ClassRoom.id).where(
            ClassRoom.school_id == school_id,
            ClassRoom.room_number == room_number,
        )
    ) is not None:
        suffix += 1
        room_number = f"IMP-{grade_level}-{section}-{suffix}"
    classroom = ClassRoom(
        school_id=school_id,
        grade_level=grade_level,
        section=section,
        wing=wing,
        room_number=room_number,
    )
    db.add(classroom)
    db.flush()
    return classroom


def _parent_user(
    db: Session,
    *,
    school_id: int,
    parent_name: str,
    whatsapp: str,
) -> User:
    parent = db.scalar(
        select(User)
        .where(
            User.school_id == school_id,
            User.role == Role.PARENT,
            User.phone == whatsapp,
        )
        .order_by(User.id)
    )
    if parent is not None:
        parent.full_name = parent_name
        return parent

    digits = re.sub(r"\D", "", whatsapp)
    email = f"imported-parent-{school_id}-{digits}@campuspulse.invalid"
    email_owner = db.scalar(select(User).where(User.email == email))
    if email_owner is not None:
        if email_owner.school_id != school_id or email_owner.role != Role.PARENT:
            raise ValueError("Parent phone is associated with a conflicting account")
        parent = email_owner
        parent.full_name = parent_name
        parent.phone = whatsapp
        return parent

    parent = User(
        school_id=school_id,
        full_name=parent_name,
        email=email,
        phone=whatsapp,
        hashed_password=_import_password(),
        role=Role.PARENT,
        is_active=True,
    )
    db.add(parent)
    db.flush()
    return parent


def import_students_csv(
    db: Session,
    *,
    school_id: int,
    csv_text: str,
) -> ImportSummary:
    if db.get(School, school_id) is None:
        raise ValueError("School was not found")
    rows, errors = _read_csv(csv_text, _STUDENT_COLUMNS)
    created = 0
    updated = 0

    for row_number, row in rows:
        try:
            with db.begin_nested():
                roll_number = _required(row, "roll_number")
                full_name = _required(row, "full_name")
                parent_name = _required(row, "parent_name")
                if len(roll_number) > 30 or len(full_name) > 160 or len(parent_name) > 160:
                    raise ValueError("Name or roll number exceeds the supported length")
                try:
                    grade_level = int(_required(row, "grade_level"))
                except ValueError as exc:
                    raise ValueError("grade_level must be an integer from 1 to 10") from exc
                if not 1 <= grade_level <= 10:
                    raise ValueError("grade_level must be between 1 and 10")
                section = _required(row, "section").upper()
                if len(section) > 5:
                    raise ValueError("section must be at most 5 characters")
                parent_whatsapp = _phone(
                    _required(row, "parent_whatsapp"),
                    "parent_whatsapp",
                )
                fee_status_value = (row.get("fee_status") or "PENDING").strip().upper()
                try:
                    fee_status = FeeStatus(fee_status_value)
                except ValueError as exc:
                    raise ValueError(
                        "fee_status must be PAID, PENDING, or OVERDUE"
                    ) from exc

                classroom = _classroom(
                    db,
                    school_id=school_id,
                    grade_level=grade_level,
                    section=section,
                )
                parent = _parent_user(
                    db,
                    school_id=school_id,
                    parent_name=parent_name,
                    whatsapp=parent_whatsapp,
                )
                student = db.scalar(
                    select(Student).where(
                        Student.school_id == school_id,
                        Student.roll_number == roll_number,
                    )
                )
                if student is None:
                    student = Student(
                        school_id=school_id,
                        roll_number=roll_number,
                        full_name=full_name,
                        classroom_id=classroom.id,
                        parent_user_id=parent.id,
                        parent_whatsapp_number=parent_whatsapp,
                        fee_status=fee_status,
                    )
                    db.add(student)
                    was_created = True
                else:
                    student.full_name = full_name
                    student.classroom_id = classroom.id
                    student.parent_user_id = parent.id
                    student.parent_whatsapp_number = parent_whatsapp
                    student.fee_status = fee_status
                    was_created = False
                db.flush()
            created += int(was_created)
            updated += int(not was_created)
        except ValueError as exc:
            errors.append(ImportRowError(row=row_number, message=str(exc)))
        except IntegrityError:
            errors.append(
                ImportRowError(
                    row=row_number,
                    message="Row conflicts with existing school data",
                )
            )

    return ImportSummary(created=created, updated=updated, errors=errors)


def import_teachers_csv(
    db: Session,
    *,
    school_id: int,
    csv_text: str,
) -> ImportSummary:
    if db.get(School, school_id) is None:
        raise ValueError("School was not found")
    rows, errors = _read_csv(csv_text, _TEACHER_COLUMNS)
    created = 0
    updated = 0

    for row_number, row in rows:
        try:
            with db.begin_nested():
                employee_code = _required(row, "employee_code").upper()
                full_name = _required(row, "full_name")
                email = _required(row, "email").lower()
                primary_subject = _required(row, "primary_subject")
                if (
                    len(employee_code) > 30
                    or len(full_name) > 160
                    or len(email) > 254
                    or len(primary_subject) > 80
                ):
                    raise ValueError("A field exceeds its supported length")
                if not _EMAIL_PATTERN.fullmatch(email):
                    raise ValueError("email must be a valid email address")
                phone_value = (row.get("phone") or "").strip()
                phone = _phone(phone_value, "phone") if phone_value else None
                secondary_subjects = [
                    subject.strip()
                    for subject in (row.get("secondary_subjects") or "").split(",")
                    if subject.strip()
                ]
                if any(len(subject) > 80 for subject in secondary_subjects):
                    raise ValueError("secondary_subjects entries must be at most 80 characters")
                try:
                    wing = Wing(_required(row, "wing_eligibility").upper())
                except ValueError as exc:
                    raise ValueError(
                        "wing_eligibility must be JUNIOR, SENIOR, or BOTH"
                    ) from exc
                try:
                    star_rating = float(_required(row, "star_rating"))
                except ValueError as exc:
                    raise ValueError("star_rating must be a number from 1.0 to 5.0") from exc
                if not math.isfinite(star_rating) or not 1.0 <= star_rating <= 5.0:
                    raise ValueError("star_rating must be between 1.0 and 5.0")
                try:
                    max_daily_periods = int(_required(row, "max_daily_periods"))
                except ValueError as exc:
                    raise ValueError(
                        "max_daily_periods must be an integer from 1 to 8"
                    ) from exc
                if not 1 <= max_daily_periods <= 8:
                    raise ValueError("max_daily_periods must be between 1 and 8")

                profile = db.scalar(
                    select(TeacherProfile).where(
                        TeacherProfile.employee_code == employee_code
                    )
                )
                if profile is not None:
                    user = db.get(User, profile.user_id)
                    if (
                        user is None
                        or user.school_id != school_id
                        or user.role != Role.TEACHER
                    ):
                        raise ValueError(
                            "employee_code is already assigned outside this school"
                        )
                    was_created = False
                else:
                    user = db.scalar(select(User).where(User.email == email))
                    if user is not None:
                        if user.school_id != school_id or user.role != Role.TEACHER:
                            raise ValueError(
                                "email is already assigned to a different account"
                            )
                        existing_profile = db.get(TeacherProfile, user.id)
                        if existing_profile is not None:
                            raise ValueError(
                                "email belongs to a teacher with a different employee_code"
                            )
                        was_created = False
                    else:
                        user = User(
                            school_id=school_id,
                            full_name=full_name,
                            email=email,
                            phone=phone,
                            hashed_password=_import_password(),
                            role=Role.TEACHER,
                            is_active=True,
                        )
                        db.add(user)
                        db.flush()
                        was_created = True
                    profile = TeacherProfile(
                        user_id=user.id,
                        employee_code=employee_code,
                        primary_subject=primary_subject,
                        secondary_subjects=secondary_subjects,
                        wing_eligibility=wing,
                        star_rating=star_rating,
                        max_daily_periods=max_daily_periods,
                    )
                    db.add(profile)

                user.full_name = full_name
                user.email = email
                user.phone = phone
                profile.primary_subject = primary_subject
                profile.secondary_subjects = secondary_subjects
                profile.wing_eligibility = wing
                profile.star_rating = star_rating
                profile.max_daily_periods = max_daily_periods
                db.flush()
            created += int(was_created)
            updated += int(not was_created)
        except ValueError as exc:
            errors.append(ImportRowError(row=row_number, message=str(exc)))
        except IntegrityError:
            errors.append(
                ImportRowError(
                    row=row_number,
                    message="Row conflicts with existing school data",
                )
            )

    return ImportSummary(created=created, updated=updated, errors=errors)


STUDENTS_TEMPLATE = (
    "roll_number,full_name,grade_level,section,parent_name,parent_whatsapp,fee_status\n"
    "DEMO-001,Example Student,1,A,Example Parent,+923001234567,PENDING\n"
)

TEACHERS_TEMPLATE = (
    "employee_code,full_name,email,phone,primary_subject,secondary_subjects,"
    "wing_eligibility,star_rating,max_daily_periods\n"
    "DEMO-T001,Example Teacher,teacher@example.invalid,+923001234568,"
    "Mathematics,\"Physics, General Science\",JUNIOR,4.5,6\n"
)
