from datetime import date

from pydantic import BaseModel, ConfigDict, Field, model_validator

from backend.app.models import (
    ActionStatus,
    AttendanceStatus,
    FeeStatus,
    ProxyStatus,
    WhatsAppLanguage,
)


class ProxyPlanRequest(BaseModel):
    target_date: date
    absent_teacher_id: int = Field(gt=0)


class ProxyCandidateScore(BaseModel):
    teacher_id: int
    teacher_name: str
    primary_subject: str
    score: float
    eligible: bool
    periods_used: int
    max_daily_periods: int
    explanation: list[str]


class ProxyPeriodResult(BaseModel):
    timeslot_id: int
    period_number: int
    classroom_id: int
    grade_level: int
    section: str
    room_number: str
    subject_name: str
    assignment_id: int | None
    substitute_teacher_id: int | None
    match_reason: str | None
    status: ProxyStatus | None
    uncovered_reason: str | None
    candidate_scores: list[ProxyCandidateScore]


class ProxyPlanResponse(BaseModel):
    target_date: date
    absent_teacher_id: int
    periods: list[ProxyPeriodResult]
    covered_count: int
    uncovered_count: int


class ProxyAssignmentRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    school_id: int
    date: date
    timeslot_id: int
    classroom_id: int
    original_teacher_id: int
    substitute_teacher_id: int
    match_reason: str
    status: ProxyStatus


class AttendanceSubmission(BaseModel):
    student_id: int = Field(gt=0)
    status: AttendanceStatus


class BulkAttendanceRequest(BaseModel):
    classroom_id: int = Field(gt=0)
    target_date: date
    records: list[AttendanceSubmission] = Field(min_length=1)

    @model_validator(mode="after")
    def reject_duplicate_students(self) -> "BulkAttendanceRequest":
        ids = [record.student_id for record in self.records]
        if len(ids) != len(set(ids)):
            raise ValueError("Each student may appear only once in an attendance submission")
        return self


class AttendanceRecordRead(BaseModel):
    student_id: int
    roll_number: str
    full_name: str
    status: AttendanceStatus | None
    whatsapp_notified: bool


class BulkAttendanceResponse(BaseModel):
    classroom_id: int
    target_date: date
    created_count: int
    updated_count: int
    alerts_queued: int
    records: list[AttendanceRecordRead]


class ClassroomAttendanceResponse(BaseModel):
    classroom_id: int
    target_date: date
    grade_level: int
    section: str
    room_number: str
    students: list[AttendanceRecordRead]


class PTMCampaignRequest(BaseModel):
    target_date: date
    time_window: str = Field(min_length=1, max_length=100)
    classroom_ids: list[int] | None = None
    language: WhatsAppLanguage | None = None


class FeeReminderCampaignRequest(BaseModel):
    classroom_ids: list[int] | None = None
    fee_statuses: list[FeeStatus] = Field(
        default_factory=lambda: [FeeStatus.PENDING, FeeStatus.OVERDUE]
    )
    language: WhatsAppLanguage | None = None


class CampaignResponse(BaseModel):
    queued_count: int
    action_ids: list[int]
    status: ActionStatus = ActionStatus.PENDING_APPROVAL
