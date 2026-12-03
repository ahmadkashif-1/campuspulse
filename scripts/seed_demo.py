from datetime import date, time
from functools import lru_cache
from pathlib import Path
import sys

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from backend.app.core.database import SessionLocal, create_schema, engine
from backend.app.core.security import hash_password
from backend.app.models import (
    ActionQueue,
    ActionStatus,
    ActionType,
    AttendanceRecord,
    AttendanceStatus,
    ClassRoom,
    DayOfWeek,
    FeeStatus,
    ProxyAssignment,
    Role,
    School,
    Student,
    TeacherAttendanceRecord,
    TeacherProfile,
    TimeSlot,
    TimetableEntry,
    User,
    Wing,
)

SCHOOL_NAME = "Horizon International Academy"
CITY = "Metro Campus"
TAGLINE = "Autonomous Academic Operations & Parent Engagement OS"
PRINCIPAL_NAME = "Dr. Eleanor Vance"
DEMO_PRINCIPAL_EMAIL = "principal@campuspulse.pk"
DEMO_PASSWORD = "campuspulse-demo"

TEACHERS = [
    ("Prof. Arthur Pendelton", "Mathematics", ["General Science"], Wing.JUNIOR, 4.9),
    ("Ms. Clara Sterling", "English", ["Literature"], Wing.JUNIOR, 4.7),
    ("Dr. Hannah Brooks", "Science", ["Biology"], Wing.JUNIOR, 4.5),
    ("Mr. Oliver Bennett", "General Studies", ["Mathematics"], Wing.JUNIOR, 4.2),
    ("Ms. Evelyn Hart", "Literature", ["English"], Wing.JUNIOR, 4.8),
    ("Mr. Julian Vance", "Mathematics", ["Physics"], Wing.SENIOR, 4.9),
    ("Ms. Amelia Hayes", "English", ["Literature"], Wing.SENIOR, 4.7),
    ("Dr. Theodore Morgan", "Physics", ["Mathematics"], Wing.SENIOR, 4.4),
    ("Dr. Sophia Reynolds", "Chemistry", ["Biology"], Wing.SENIOR, 4.6),
    ("Mr. William Foster", "History", ["Geography"], Wing.SENIOR, 3.8),
    ("Ms. Victoria Clarke", "Computer Science", ["Mathematics"], Wing.BOTH, 4.8),
    ("Dr. Benjamin Collins", "Biology", ["General Science"], Wing.BOTH, 4.5),
    ("Mr. Lucas Campbell", "Mathematics", ["Physics"], Wing.BOTH, 4.3),
    ("Ms. Grace Parker", "Art", ["General Studies"], Wing.BOTH, 4.1),
    ("Coach Daniel Brooks", "Physical Education", ["Health"], Wing.BOTH, 4.6),
]

FIRST_NAMES = [
    "Liam", "Sophia", "Noah", "Olivia", "Ethan", "Isabella", "Lucas", "Mia",
    "Mason", "Amelia", "James", "Charlotte", "Aiden", "Harper", "Elijah", "Evelyn",
    "Henry", "Abigail", "Benjamin", "Ella", "Alexander", "Scarlett", "Daniel", "Grace",
]
FAMILY_NAMES = [
    "Carter", "Bennett", "Brooks", "Vance", "Sterling", "Hayes", "Morgan", "Reynolds",
    "Foster", "Clarke", "Collins", "Campbell", "Parker", "Hart", "Wilson", "Reed",
    "Mitchell", "Turner", "Cooper", "Bailey", "Howard", "Ward", "Murphy", "Cook",
    "Rogers", "Peterson", "Gray", "James", "Watson", "Price",
]
PARENT_NAMES = [
    "Dr. Amelia Carter", "Mr. Julian Brooks", "Ms. Olivia Bennett", "Mr. Ethan Wilson",
    "Ms. Grace Parker", "Dr. Daniel Reed", "Ms. Charlotte Hayes", "Mr. Thomas Foster",
    "Dr. Victoria Clarke", "Ms. Evelyn Morgan",
]
WEEKDAYS = [
    DayOfWeek.MONDAY,
    DayOfWeek.TUESDAY,
    DayOfWeek.WEDNESDAY,
    DayOfWeek.THURSDAY,
    DayOfWeek.FRIDAY,
]
SLOT_TIMES = [
    (time(8, 0), time(8, 40)),
    (time(8, 40), time(9, 20)),
    (time(9, 20), time(10, 0)),
    (time(10, 0), time(10, 20)),
    (time(10, 20), time(11, 0)),
    (time(11, 0), time(11, 40)),
    (time(11, 40), time(12, 20)),
    (time(12, 20), time(13, 0)),
]
SUBJECTS_BY_TEACHER = {index: teacher[1] for index, teacher in enumerate(TEACHERS)}


@lru_cache(maxsize=1)
def _demo_password_hash() -> str:
    return hash_password(DEMO_PASSWORD)


def _get_or_add_user(
    db: Session,
    *,
    email: str,
    full_name: str,
    role: Role,
    school_id: int,
    phone: str,
) -> User:
    user = db.scalar(select(User).where(User.email == email))
    if user is None:
        user = User(
            email=email,
            full_name=full_name,
            role=role,
            school_id=school_id,
            phone=phone,
            hashed_password=_demo_password_hash(),
            is_active=True,
        )
        db.add(user)
        db.flush()
    else:
        user.full_name = full_name
        user.role = role
        user.school_id = school_id
        user.phone = phone
        user.is_active = True
    return user


def seed_database(db: Session) -> None:
    school = db.scalar(select(School).where(School.name == SCHOOL_NAME))
    if school is None:
        principal = db.scalar(select(User).where(User.email == DEMO_PRINCIPAL_EMAIL))
        school = db.get(School, principal.school_id) if principal is not None else None
        if school is None:
            school = School(name=SCHOOL_NAME, city=CITY, settings={})
            db.add(school)
            db.flush()
        else:
            school.name = SCHOOL_NAME
    school.city = CITY
    school.tagline = TAGLINE
    school.principal_name = PRINCIPAL_NAME
    school.default_whatsapp_lang = "ENGLISH"
    school.settings = {
        **(school.settings or {}),
        "timezone": "UTC",
        "academic_year": "2026-2027",
    }
    school_id = school.id

    _get_or_add_user(
        db,
        email=DEMO_PRINCIPAL_EMAIL,
        full_name=PRINCIPAL_NAME,
        role=Role.PRINCIPAL,
        school_id=school_id,
        phone="+1-555-010-1000",
    )

    teacher_users: list[User] = []
    for index, (name, subject, secondary, wing, rating) in enumerate(TEACHERS):
        teacher = _get_or_add_user(
            db,
            email="senior.teacher@campuspulse.pk" if index == 5 else f"teacher{index + 1:02d}@campuspulse.pk",
            full_name=name,
            role=Role.TEACHER,
            school_id=school_id,
            phone=f"+1-555-020-{index + 1:04d}",
        )
        teacher_users.append(teacher)
        profile = db.get(TeacherProfile, teacher.id)
        if profile is None:
            profile = TeacherProfile(
                user_id=teacher.id,
                employee_code=f"AN-{index + 1:03d}",
                primary_subject=subject,
                secondary_subjects=secondary,
                wing_eligibility=wing,
                star_rating=rating,
                max_daily_periods=6,
                is_present_today=True,
            )
            db.add(profile)
        else:
            profile.employee_code = f"BA-{index + 1:03d}"
            profile.primary_subject = subject
            profile.secondary_subjects = secondary
            profile.wing_eligibility = wing
            profile.star_rating = rating
            profile.max_daily_periods = 6

    classrooms: dict[int, ClassRoom] = {}
    parent_users: dict[int, User] = {}
    for grade in range(1, 11):
        room = db.scalar(
            select(ClassRoom).where(
                ClassRoom.school_id == school_id,
                ClassRoom.grade_level == grade,
                ClassRoom.section == "A",
            )
        )
        if room is None:
            room = ClassRoom(
                school_id=school_id,
                grade_level=grade,
                section="A",
                wing=Wing.JUNIOR if grade <= 5 else Wing.SENIOR,
                room_number=f"B-{grade:02d}",
            )
            db.add(room)
            db.flush()
        else:
            room.wing = Wing.JUNIOR if grade <= 5 else Wing.SENIOR
            room.room_number = f"B-{grade:02d}"
        classrooms[grade] = room
        parent_user = _get_or_add_user(
            db,
            email="parent@campuspulse.pk" if grade == 1 else f"parent.grade{grade}@campuspulse.pk",
            full_name=PARENT_NAMES[grade - 1],
            role=Role.PARENT,
            school_id=school_id,
            phone=f"+1-555-010-{1000 + grade:04d}",
        )
        parent_users[grade] = parent_user

    time_slots: dict[int, TimeSlot] = {}
    for period, (start, end) in enumerate(SLOT_TIMES, start=1):
        slot = db.scalar(
            select(TimeSlot).where(TimeSlot.school_id == school_id, TimeSlot.period_number == period)
        )
        if slot is None:
            slot = TimeSlot(
                school_id=school_id,
                period_number=period,
                start_time=start,
                end_time=end,
                is_break=period == 4,
            )
            db.add(slot)
            db.flush()
        else:
            slot.start_time = start
            slot.end_time = end
            slot.is_break = period == 4
        time_slots[period] = slot

    for grade, room in classrooms.items():
        parent = parent_users[grade]
        for seat in range(6):
            student_index = (grade - 1) * 6 + seat
            roll_number = f"{grade:02d}A-{seat + 1:02d}"
            student = db.scalar(
                select(Student).where(Student.school_id == school_id, Student.roll_number == roll_number)
            )
            if student is None:
                student = Student(
                    school_id=school_id,
                    roll_number=roll_number,
                    full_name=f"{FIRST_NAMES[student_index % len(FIRST_NAMES)]} {FAMILY_NAMES[(student_index * 7) % len(FAMILY_NAMES)]}",
                    classroom_id=room.id,
                    parent_user_id=parent.id,
                    parent_whatsapp_number=parent.phone or "",
                    fee_status=(FeeStatus.PAID, FeeStatus.PENDING, FeeStatus.OVERDUE)[student_index % 3],
                )
                db.add(student)
            else:
                student.full_name = (
                    f"{FIRST_NAMES[student_index % len(FIRST_NAMES)]} "
                    f"{FAMILY_NAMES[(student_index * 7) % len(FAMILY_NAMES)]}"
                )
                student.classroom_id = room.id
                student.parent_user_id = parent.id
                student.parent_whatsapp_number = parent.phone or ""
                student.fee_status = (FeeStatus.PAID, FeeStatus.PENDING, FeeStatus.OVERDUE)[student_index % 3]

    db.flush()
    teacher_by_index = {index: teacher_users[index] for index in range(len(teacher_users))}
    for grade, room in classrooms.items():
        wing_offset = grade - 1 if grade <= 5 else grade - 6
        pool = [0, 1, 2, 3, 4, 10, 14] if grade <= 5 else [5, 6, 7, 8, 9, 11, 12]
        for day_index, weekday in enumerate(WEEKDAYS):
            for period in (1, 2, 3, 5, 6, 7, 8):
                teacher_index = pool[(wing_offset + period + day_index * 2) % len(pool)]
                teacher = teacher_by_index[teacher_index]
                existing = db.scalar(
                    select(TimetableEntry).where(
                        TimetableEntry.school_id == school_id,
                        TimetableEntry.day_of_week == weekday,
                        TimetableEntry.timeslot_id == time_slots[period].id,
                        TimetableEntry.classroom_id == room.id,
                    )
                )
                if existing is None:
                    db.add(
                        TimetableEntry(
                            school_id=school_id,
                            day_of_week=weekday,
                            timeslot_id=time_slots[period].id,
                            classroom_id=room.id,
                            subject_name=SUBJECTS_BY_TEACHER[teacher_index],
                            teacher_id=teacher.id,
                        )
                    )
                else:
                    existing.subject_name = SUBJECTS_BY_TEACHER[teacher_index]
                    existing.teacher_id = teacher.id

    db.flush()
    today = date.today()
    sample_students = db.scalars(
        select(Student).where(Student.school_id == school_id).order_by(Student.roll_number).limit(12)
    ).all()
    for index, student in enumerate(sample_students):
        attendance = db.scalar(
            select(AttendanceRecord).where(
                AttendanceRecord.school_id == school_id,
                AttendanceRecord.date == today,
                AttendanceRecord.student_id == student.id,
            )
        )
        if attendance is None:
            teacher = teacher_users[index % len(teacher_users)]
            db.add(
                AttendanceRecord(
                    school_id=school_id,
                    date=today,
                    student_id=student.id,
                    status=(AttendanceStatus.PRESENT, AttendanceStatus.PRESENT, AttendanceStatus.LATE, AttendanceStatus.ABSENT)[index % 4],
                    marked_by_teacher_id=teacher.id,
                    whatsapp_notified=index % 4 == 3,
                )
            )

    if db.scalar(select(ActionQueue.id).where(ActionQueue.school_id == school_id).limit(1)) is None:
        db.add_all(
            [
                ActionQueue(
                    school_id=school_id,
                    action_type=ActionType.FEE_REMINDER,
                    recipient_name=PARENT_NAMES[1],
                    recipient_whatsapp=parent_users[1].phone or "",
                    message_body="Hello Julian, a friendly reminder that the school fee installment is pending. Please contact the school office if you need assistance.",
                    status=ActionStatus.PENDING_APPROVAL,
                ),
                ActionQueue(
                    school_id=school_id,
                    action_type=ActionType.PTM_INVITE,
                    recipient_name=PARENT_NAMES[2],
                    recipient_whatsapp=parent_users[2].phone or "",
                    message_body="Hello Olivia, you are invited to meet your child's teacher at the upcoming parent-teacher meeting.",
                    status=ActionStatus.PENDING_APPROVAL,
                ),
            ]
        )
    db.commit()


def reset_demo_database(db: Session) -> School:
    principal = db.scalar(select(User).where(User.email == DEMO_PRINCIPAL_EMAIL))
    if principal is not None:
        school_ids = [principal.school_id]
    else:
        school_id = db.scalar(select(School.id).where(School.name == SCHOOL_NAME))
        school_ids = [school_id] if school_id is not None else []

    if school_ids:
        tenant_user_ids = select(User.id).where(User.school_id.in_(school_ids))
        db.execute(delete(ActionQueue).where(ActionQueue.school_id.in_(school_ids)))
        db.execute(delete(AttendanceRecord).where(AttendanceRecord.school_id.in_(school_ids)))
        db.execute(
            delete(TeacherAttendanceRecord).where(
                TeacherAttendanceRecord.school_id.in_(school_ids)
            )
        )
        db.execute(delete(ProxyAssignment).where(ProxyAssignment.school_id.in_(school_ids)))
        db.execute(delete(TimetableEntry).where(TimetableEntry.school_id.in_(school_ids)))
        db.execute(delete(Student).where(Student.school_id.in_(school_ids)))
        db.execute(delete(ClassRoom).where(ClassRoom.school_id.in_(school_ids)))
        db.execute(delete(TimeSlot).where(TimeSlot.school_id.in_(school_ids)))
        db.execute(delete(TeacherProfile).where(TeacherProfile.user_id.in_(tenant_user_ids)))
        db.execute(delete(User).where(User.id.in_(tenant_user_ids)))
        db.execute(delete(School).where(School.id.in_(school_ids)))
        db.commit()

    seed_database(db)
    school = db.scalar(select(School).where(School.name == SCHOOL_NAME))
    if school is None:
        raise RuntimeError("Demo school reset did not create the showcase school")
    return school


def main() -> None:
    create_schema(engine)
    with SessionLocal() as db:
        reset_demo_database(db)
    print(f"Reset demo school: {SCHOOL_NAME}, {CITY}")


if __name__ == "__main__":
    main()
