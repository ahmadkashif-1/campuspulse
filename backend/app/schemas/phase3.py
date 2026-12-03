from datetime import date, datetime, time

from pydantic import BaseModel, ConfigDict, Field, model_validator

from backend.app.models import ActionStatus, ActionType, AttendanceStatus, FeeStatus
from backend.app.schemas.workflows import ProxyAssignmentRead


class ActionQueueRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    action_type: ActionType
    recipient_name: str
    recipient_whatsapp: str
    message_body: str
    status: ActionStatus
    created_at: datetime
    sent_at: datetime | None
    delivery_provider: str | None
    delivery_status: str | None
    provider_message_id: str | None
    attendance_record_id: int | None
    proxy_assignment_id: int | None


class ActionApprovalRequest(BaseModel):
    message_body: str | None = Field(default=None, min_length=1, max_length=2000)


class BulkActionApprovalRequest(BaseModel):
    action_ids: list[int] | None = None

    @model_validator(mode="after")
    def reject_duplicate_ids(self) -> "BulkActionApprovalRequest":
        if self.action_ids is not None and len(self.action_ids) != len(set(self.action_ids)):
            raise ValueError("Action IDs must not contain duplicates")
        if self.action_ids is not None and any(action_id < 1 for action_id in self.action_ids):
            raise ValueError("Action IDs must be positive")
        return self


class BulkActionApprovalResponse(BaseModel):
    approved_count: int
    actions: list[ActionQueueRead]


class ProxyRejectionRequest(BaseModel):
    replacement_teacher_id: int | None = Field(default=None, gt=0)


class ProxyDecisionResponse(BaseModel):
    proxy: ProxyAssignmentRead
    action: ActionQueueRead | None = None
    replacement_proxy: ProxyAssignmentRead | None = None
    replacement_action: ActionQueueRead | None = None


class LiveTimetableItem(BaseModel):
    date: date
    day_of_week: str
    period_number: int
    timeslot_id: int
    start_time: time
    end_time: time
    classroom_id: int
    grade_level: int
    section: str
    room_number: str
    subject_name: str
    teacher_id: int
    teacher_name: str
    is_proxy: bool
    original_teacher_id: int | None = None
    original_teacher_name: str | None = None
    proxy_assignment_id: int | None = None


class LiveTimetableResponse(BaseModel):
    date: date
    day_of_week: str | None
    entries: list[LiveTimetableItem]


class AssignedClassroom(BaseModel):
    classroom_id: int
    grade_level: int
    section: str
    room_number: str
    proxy_periods: int


class TeacherWorkspaceResponse(BaseModel):
    date: date
    teacher_id: int
    full_name: str
    primary_subject: str
    star_rating: float
    max_daily_periods: int
    workload_count: int
    timetable: list[LiveTimetableItem]
    assigned_classrooms: list[AssignedClassroom]


class StudentAttendanceHistory(BaseModel):
    date: date
    status: AttendanceStatus


class ParentChildSummary(BaseModel):
    student_id: int
    full_name: str
    roll_number: str
    grade_level: int
    section: str
    room_number: str
    fee_status: FeeStatus
    attendance_percentage: float
    attendance_record_count: int
    attendance_history: list[StudentAttendanceHistory]


class ParentNotification(BaseModel):
    action_id: int
    action_type: ActionType
    message_body: str
    sent_at: datetime | None
    delivery_provider: str | None
    delivery_status: str | None
    provider_message_id: str | None


class ParentDashboardResponse(BaseModel):
    children: list[ParentChildSummary]
    recent_notifications: list[ParentNotification]
