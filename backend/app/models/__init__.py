from datetime import date as DateType
from datetime import datetime, time, timezone

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    Enum as SqlEnum,
    Float,
    ForeignKey,
    Integer,
    JSON,
    String,
    Time,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column

from backend.app.models.base import Base
from backend.app.models.enums import (
    ActionStatus,
    ActionType,
    AttendanceStatus,
    DayOfWeek,
    FeeStatus,
    ProxyStatus,
    Role,
    Wing,
    WhatsAppLanguage,
)


def _enum(enum_class):
    return SqlEnum(enum_class, native_enum=False, validate_strings=True, create_constraint=True)


class School(Base):
    __tablename__ = "schools"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(200), nullable=False, unique=True)
    city: Mapped[str] = mapped_column(String(100), nullable=False)
    settings: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    tagline: Mapped[str | None] = mapped_column(String(300))
    principal_name: Mapped[str | None] = mapped_column(String(160))
    default_whatsapp_lang: Mapped[str] = mapped_column(
        String(20),
        nullable=False,
        default=WhatsAppLanguage.ENGLISH.value,
        server_default=WhatsAppLanguage.ENGLISH.value,
    )
    logo_url: Mapped[str | None] = mapped_column(String(500))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), nullable=False)


class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    school_id: Mapped[int] = mapped_column(ForeignKey("schools.id", ondelete="CASCADE"), nullable=False, index=True)
    full_name: Mapped[str] = mapped_column(String(160), nullable=False)
    email: Mapped[str] = mapped_column(String(254), nullable=False, unique=True, index=True)
    phone: Mapped[str | None] = mapped_column(String(20))
    hashed_password: Mapped[str] = mapped_column(String(256), nullable=False)
    role: Mapped[Role] = mapped_column(_enum(Role), nullable=False, index=True)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)


class TeacherProfile(Base):
    __tablename__ = "teacher_profiles"

    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    employee_code: Mapped[str] = mapped_column(String(30), nullable=False, unique=True)
    primary_subject: Mapped[str] = mapped_column(String(80), nullable=False)
    secondary_subjects: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    wing_eligibility: Mapped[Wing] = mapped_column(_enum(Wing), nullable=False)
    star_rating: Mapped[float] = mapped_column(Float, nullable=False)
    max_daily_periods: Mapped[int] = mapped_column(Integer, nullable=False, default=6)
    is_present_today: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    __table_args__ = (
        CheckConstraint("star_rating >= 1.0 AND star_rating <= 5.0", name="ck_teacher_rating_range"),
        CheckConstraint("max_daily_periods BETWEEN 1 AND 8", name="ck_teacher_max_daily_periods"),
    )


class ClassRoom(Base):
    __tablename__ = "classrooms"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    school_id: Mapped[int] = mapped_column(ForeignKey("schools.id", ondelete="CASCADE"), nullable=False, index=True)
    grade_level: Mapped[int] = mapped_column(Integer, nullable=False)
    section: Mapped[str] = mapped_column(String(5), nullable=False)
    wing: Mapped[Wing] = mapped_column(_enum(Wing), nullable=False)
    room_number: Mapped[str] = mapped_column(String(20), nullable=False)
    __table_args__ = (
        UniqueConstraint("school_id", "grade_level", "section", name="uq_classroom_grade_section"),
        UniqueConstraint("school_id", "room_number", name="uq_classroom_room_number"),
        CheckConstraint("grade_level BETWEEN 1 AND 10", name="ck_classroom_grade_range"),
    )


class Student(Base):
    __tablename__ = "students"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    school_id: Mapped[int] = mapped_column(ForeignKey("schools.id", ondelete="CASCADE"), nullable=False, index=True)
    roll_number: Mapped[str] = mapped_column(String(30), nullable=False)
    full_name: Mapped[str] = mapped_column(String(160), nullable=False)
    classroom_id: Mapped[int] = mapped_column(ForeignKey("classrooms.id", ondelete="CASCADE"), nullable=False, index=True)
    parent_user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), index=True)
    parent_whatsapp_number: Mapped[str] = mapped_column(String(20), nullable=False)
    fee_status: Mapped[FeeStatus] = mapped_column(_enum(FeeStatus), nullable=False, default=FeeStatus.PENDING)
    __table_args__ = (UniqueConstraint("school_id", "roll_number", name="uq_student_school_roll_number"),)


class TimeSlot(Base):
    __tablename__ = "time_slots"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    school_id: Mapped[int] = mapped_column(ForeignKey("schools.id", ondelete="CASCADE"), nullable=False, index=True)
    period_number: Mapped[int] = mapped_column(Integer, nullable=False)
    start_time: Mapped[time] = mapped_column(Time, nullable=False)
    end_time: Mapped[time] = mapped_column(Time, nullable=False)
    is_break: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    __table_args__ = (
        UniqueConstraint("school_id", "period_number", name="uq_timeslot_school_period"),
        CheckConstraint("period_number BETWEEN 1 AND 8", name="ck_timeslot_period_range"),
        CheckConstraint("start_time < end_time", name="ck_timeslot_time_order"),
    )


class TimetableEntry(Base):
    __tablename__ = "timetable_entries"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    school_id: Mapped[int] = mapped_column(ForeignKey("schools.id", ondelete="CASCADE"), nullable=False, index=True)
    day_of_week: Mapped[DayOfWeek] = mapped_column(_enum(DayOfWeek), nullable=False)
    timeslot_id: Mapped[int] = mapped_column(ForeignKey("time_slots.id", ondelete="CASCADE"), nullable=False)
    classroom_id: Mapped[int] = mapped_column(ForeignKey("classrooms.id", ondelete="CASCADE"), nullable=False)
    subject_name: Mapped[str] = mapped_column(String(80), nullable=False)
    teacher_id: Mapped[int] = mapped_column(ForeignKey("teacher_profiles.user_id", ondelete="RESTRICT"), nullable=False)
    __table_args__ = (
        UniqueConstraint("school_id", "day_of_week", "timeslot_id", "classroom_id", name="uq_timetable_classroom_slot"),
        UniqueConstraint("school_id", "day_of_week", "timeslot_id", "teacher_id", name="uq_timetable_teacher_slot"),
    )


class AttendanceRecord(Base):
    __tablename__ = "attendance_records"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    school_id: Mapped[int] = mapped_column(ForeignKey("schools.id", ondelete="CASCADE"), nullable=False, index=True)
    date: Mapped[DateType] = mapped_column(Date, nullable=False)
    student_id: Mapped[int] = mapped_column(ForeignKey("students.id", ondelete="CASCADE"), nullable=False, index=True)
    status: Mapped[AttendanceStatus] = mapped_column(_enum(AttendanceStatus), nullable=False)
    marked_by_teacher_id: Mapped[int | None] = mapped_column(
        ForeignKey("teacher_profiles.user_id", ondelete="RESTRICT")
    )
    whatsapp_notified: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    __table_args__ = (
        UniqueConstraint("school_id", "date", "student_id", name="uq_attendance_student_day"),
    )


class TeacherAttendanceRecord(Base):
    __tablename__ = "teacher_attendance_records"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    school_id: Mapped[int] = mapped_column(ForeignKey("schools.id", ondelete="CASCADE"), nullable=False, index=True)
    teacher_id: Mapped[int] = mapped_column(
        ForeignKey("teacher_profiles.user_id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    date: Mapped[DateType] = mapped_column(Date, nullable=False)
    status: Mapped[AttendanceStatus] = mapped_column(_enum(AttendanceStatus), nullable=False)
    __table_args__ = (
        UniqueConstraint("school_id", "teacher_id", "date", name="uq_teacher_attendance_teacher_day"),
    )


class ProxyAssignment(Base):
    __tablename__ = "proxy_assignments"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    school_id: Mapped[int] = mapped_column(ForeignKey("schools.id", ondelete="CASCADE"), nullable=False, index=True)
    date: Mapped[DateType] = mapped_column(Date, nullable=False)
    timeslot_id: Mapped[int] = mapped_column(ForeignKey("time_slots.id", ondelete="CASCADE"), nullable=False)
    classroom_id: Mapped[int] = mapped_column(ForeignKey("classrooms.id", ondelete="CASCADE"), nullable=False)
    original_teacher_id: Mapped[int] = mapped_column(ForeignKey("teacher_profiles.user_id", ondelete="RESTRICT"), nullable=False)
    substitute_teacher_id: Mapped[int] = mapped_column(ForeignKey("teacher_profiles.user_id", ondelete="RESTRICT"), nullable=False)
    match_reason: Mapped[str] = mapped_column(String(500), nullable=False)
    status: Mapped[ProxyStatus] = mapped_column(_enum(ProxyStatus), nullable=False, default=ProxyStatus.PENDING_APPROVAL)


class ActionQueue(Base):
    __tablename__ = "action_queue"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    school_id: Mapped[int] = mapped_column(ForeignKey("schools.id", ondelete="CASCADE"), nullable=False, index=True)
    action_type: Mapped[ActionType] = mapped_column(_enum(ActionType), nullable=False)
    recipient_name: Mapped[str] = mapped_column(String(160), nullable=False)
    recipient_whatsapp: Mapped[str] = mapped_column(String(20), nullable=False)
    message_body: Mapped[str] = mapped_column(String(2000), nullable=False)
    status: Mapped[ActionStatus] = mapped_column(_enum(ActionStatus), nullable=False, default=ActionStatus.PENDING_APPROVAL, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), nullable=False)
    sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    delivery_provider: Mapped[str | None] = mapped_column(String(30))
    delivery_status: Mapped[str | None] = mapped_column(String(40))
    provider_message_id: Mapped[str | None] = mapped_column(String(255))
    attendance_record_id: Mapped[int | None] = mapped_column(
        ForeignKey("attendance_records.id", ondelete="SET NULL"), index=True
    )
    proxy_assignment_id: Mapped[int | None] = mapped_column(
        ForeignKey("proxy_assignments.id", ondelete="SET NULL"), unique=True
    )


__all__ = [
    "ActionQueue",
    "ActionStatus",
    "ActionType",
    "AttendanceRecord",
    "AttendanceStatus",
    "Base",
    "ClassRoom",
    "DayOfWeek",
    "FeeStatus",
    "ProxyAssignment",
    "ProxyStatus",
    "Role",
    "School",
    "Student",
    "TeacherProfile",
    "TeacherAttendanceRecord",
    "TimeSlot",
    "TimetableEntry",
    "User",
    "Wing",
    "WhatsAppLanguage",
]
