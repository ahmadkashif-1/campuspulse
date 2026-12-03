from pydantic import BaseModel


class PrincipalOverview(BaseModel):
    school_name: str
    student_count: int
    classroom_count: int
    attendance_record_count: int
    pending_action_count: int
