from datetime import date

from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.app.models import (
    ActionQueue,
    ActionStatus,
    ActionType,
    ClassRoom,
    FeeStatus,
    Student,
    School,
    User,
    WhatsAppLanguage,
)
from backend.app.schemas.workflows import CampaignResponse
from backend.app.services.whatsapp_drafter import draft_fee_reminder, draft_ptm_invite


def _target_classrooms(
    db: Session, school_id: int, classroom_ids: list[int] | None
) -> list[ClassRoom]:
    statement = select(ClassRoom).where(ClassRoom.school_id == school_id).order_by(
        ClassRoom.grade_level, ClassRoom.section
    )
    if classroom_ids is not None:
        if len(classroom_ids) != len(set(classroom_ids)):
            raise ValueError("Classroom IDs must not contain duplicates")
        if not classroom_ids:
            return []
        statement = statement.where(ClassRoom.id.in_(classroom_ids))
    classrooms = db.scalars(statement).all()
    if classroom_ids is not None and len(classrooms) != len(classroom_ids):
        raise ValueError("One or more classrooms were not found in this school")
    return classrooms


def generate_ptm_campaign(
    db: Session,
    *,
    school_id: int,
    target_date: date,
    time_window: str,
    classroom_ids: list[int] | None = None,
    language: WhatsAppLanguage | str | None = None,
) -> CampaignResponse:
    school = db.get(School, school_id)
    if school is None:
        raise ValueError("School was not found")
    selected_language = language or school.default_whatsapp_lang
    classrooms = _target_classrooms(db, school_id, classroom_ids)
    class_by_id = {classroom.id: classroom for classroom in classrooms}
    students = db.scalars(
        select(Student)
        .where(
            Student.school_id == school_id,
            Student.classroom_id.in_(class_by_id),
        )
        .order_by(Student.roll_number)
    ).all() if class_by_id else []
    parent_ids = {student.parent_user_id for student in students if student.parent_user_id is not None}
    parents = {
        parent.id: parent
        for parent in db.scalars(
            select(User).where(User.id.in_(parent_ids), User.school_id == school_id)
        ).all()
    } if parent_ids else {}
    actions: list[ActionQueue] = []
    for student in students:
        classroom = class_by_id[student.classroom_id]
        parent = parents.get(student.parent_user_id) if student.parent_user_id else None
        parent_name = parent.full_name if parent else "Parent/Guardian"
        actions.append(
            ActionQueue(
                school_id=school_id,
                action_type=ActionType.PTM_INVITE,
                recipient_name=parent_name,
                recipient_whatsapp=student.parent_whatsapp_number,
                message_body=draft_ptm_invite(
                    parent_name=parent_name,
                    student_name=student.full_name,
                    target_date=target_date,
                    time_window=time_window,
                    room_number=classroom.room_number,
                    language=selected_language,
                    school_name=school.name,
                ),
                status=ActionStatus.PENDING_APPROVAL,
            )
        )
    db.add_all(actions)
    db.flush()
    return CampaignResponse(queued_count=len(actions), action_ids=[action.id for action in actions])


def generate_fee_reminders(
    db: Session,
    *,
    school_id: int,
    classroom_ids: list[int] | None = None,
    fee_statuses: list[FeeStatus] | None = None,
    language: WhatsAppLanguage | str | None = None,
) -> CampaignResponse:
    school = db.get(School, school_id)
    if school is None:
        raise ValueError("School was not found")
    selected_language = language or school.default_whatsapp_lang
    if fee_statuses is None:
        fee_statuses = [FeeStatus.PENDING, FeeStatus.OVERDUE]
    if not fee_statuses:
        raise ValueError("At least one fee status must be selected")
    classrooms = _target_classrooms(db, school_id, classroom_ids)
    class_ids = [classroom.id for classroom in classrooms]
    students = db.scalars(
        select(Student)
        .where(
            Student.school_id == school_id,
            Student.classroom_id.in_(class_ids),
            Student.fee_status.in_(fee_statuses),
        )
        .order_by(Student.roll_number)
    ).all() if class_ids else []
    parent_ids = {student.parent_user_id for student in students if student.parent_user_id is not None}
    parents = {
        parent.id: parent
        for parent in db.scalars(
            select(User).where(User.id.in_(parent_ids), User.school_id == school_id)
        ).all()
    } if parent_ids else {}
    actions: list[ActionQueue] = []
    for student in students:
        parent = parents.get(student.parent_user_id) if student.parent_user_id else None
        parent_name = parent.full_name if parent else "Parent/Guardian"
        actions.append(
            ActionQueue(
                school_id=school_id,
                action_type=ActionType.FEE_REMINDER,
                recipient_name=parent_name,
                recipient_whatsapp=student.parent_whatsapp_number,
                message_body=draft_fee_reminder(
                    parent_name=parent_name,
                    student_name=student.full_name,
                    fee_status=student.fee_status.value,
                    language=selected_language,
                    school_name=school.name,
                ),
                status=ActionStatus.PENDING_APPROVAL,
            )
        )
    db.add_all(actions)
    db.flush()
    return CampaignResponse(queued_count=len(actions), action_ids=[action.id for action in actions])
