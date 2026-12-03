from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.app.models import (
    ActionQueue,
    ActionStatus,
    AttendanceRecord,
    AttendanceStatus,
    ClassRoom,
    Student,
    User,
)
from backend.app.schemas.phase3 import (
    ParentChildSummary,
    ParentDashboardResponse,
    ParentNotification,
    StudentAttendanceHistory,
)


def get_parent_dashboard(
    db: Session, *, parent: User
) -> ParentDashboardResponse:
    children = db.execute(
        select(Student, ClassRoom)
        .join(ClassRoom, ClassRoom.id == Student.classroom_id)
        .where(
            Student.school_id == parent.school_id,
            Student.parent_user_id == parent.id,
            ClassRoom.school_id == parent.school_id,
        )
        .order_by(Student.full_name, Student.id)
    ).all()
    student_ids = [student.id for student, _ in children]
    attendance_by_student: dict[int, list[AttendanceRecord]] = {
        student_id: [] for student_id in student_ids
    }
    if student_ids:
        attendance_rows = db.scalars(
            select(AttendanceRecord)
            .where(
                AttendanceRecord.school_id == parent.school_id,
                AttendanceRecord.student_id.in_(student_ids),
            )
            .order_by(AttendanceRecord.date.desc(), AttendanceRecord.id.desc())
        ).all()
        for record in attendance_rows:
            attendance_by_student[record.student_id].append(record)

    child_summaries: list[ParentChildSummary] = []
    for student, classroom in children:
        history = attendance_by_student[student.id]
        attended_count = sum(
            record.status in (AttendanceStatus.PRESENT, AttendanceStatus.LATE)
            for record in history
        )
        percentage = round(100 * attended_count / len(history), 1) if history else 0.0
        child_summaries.append(
            ParentChildSummary(
                student_id=student.id,
                full_name=student.full_name,
                roll_number=student.roll_number,
                grade_level=classroom.grade_level,
                section=classroom.section,
                room_number=classroom.room_number,
                fee_status=student.fee_status,
                attendance_percentage=percentage,
                attendance_record_count=len(history),
                attendance_history=[
                    StudentAttendanceHistory(date=record.date, status=record.status)
                    for record in history[:30]
                ],
            )
        )

    recipient_numbers = {
        student.parent_whatsapp_number for student, _ in children
    }
    notifications: list[ParentNotification] = []
    if recipient_numbers:
        actions = db.scalars(
            select(ActionQueue)
            .where(
                ActionQueue.school_id == parent.school_id,
                ActionQueue.recipient_whatsapp.in_(recipient_numbers),
                ActionQueue.status == ActionStatus.SENT,
            )
            .order_by(ActionQueue.sent_at.desc(), ActionQueue.id.desc())
            .limit(20)
        ).all()
        notifications = [
            ParentNotification(
                action_id=action.id,
                action_type=action.action_type,
                message_body=action.message_body,
                sent_at=action.sent_at,
                delivery_provider=action.delivery_provider,
                delivery_status=action.delivery_status,
                provider_message_id=action.provider_message_id,
            )
            for action in actions
        ]
    return ParentDashboardResponse(
        children=child_summaries,
        recent_notifications=notifications,
    )
