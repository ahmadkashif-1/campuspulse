from datetime import date

from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.app.models import (
    ActionQueue,
    ActionStatus,
    ActionType,
    AttendanceRecord,
    AttendanceStatus,
    ClassRoom,
    School,
    Student,
    User,
)
from backend.app.schemas.workflows import AttendanceRecordRead, BulkAttendanceResponse
from backend.app.services.whatsapp_drafter import draft_absence_alert


def submit_class_attendance(
    db: Session,
    *,
    school_id: int,
    classroom_id: int,
    target_date: date,
    submitted_by_teacher_id: int | None,
    records: list[tuple[int, AttendanceStatus]],
) -> BulkAttendanceResponse:
    classroom = db.scalar(
        select(ClassRoom).where(ClassRoom.id == classroom_id, ClassRoom.school_id == school_id)
    )
    if classroom is None:
        raise ValueError("Classroom was not found in this school")
    school = db.get(School, school_id)
    if school is None:
        raise ValueError("School was not found")
    students = db.scalars(
        select(Student)
        .where(Student.classroom_id == classroom_id, Student.school_id == school_id)
        .order_by(Student.roll_number)
    ).all()
    student_map = {student.id: student for student in students}
    submitted_ids = {student_id for student_id, _ in records}
    if submitted_ids != set(student_map):
        raise ValueError("Attendance submission must include every student in the classroom exactly once")

    parent_ids = {student.parent_user_id for student in students if student.parent_user_id is not None}
    parent_users = {
        user.id: user
        for user in db.scalars(
            select(User).where(User.id.in_(parent_ids), User.school_id == school_id)
        ).all()
    } if parent_ids else {}
    existing_records = {
        record.student_id: record
        for record in db.scalars(
            select(AttendanceRecord).where(
                AttendanceRecord.school_id == school_id,
                AttendanceRecord.date == target_date,
                AttendanceRecord.student_id.in_(submitted_ids),
            )
        ).all()
    }

    created_count = 0
    updated_count = 0
    alerts_queued = 0
    result_records: list[AttendanceRecordRead] = []
    for student_id, status in records:
        student = student_map[student_id]
        record = existing_records.get(student_id)
        if record is None:
            record = AttendanceRecord(
                school_id=school_id,
                date=target_date,
                student_id=student_id,
                status=status,
                marked_by_teacher_id=submitted_by_teacher_id,
                whatsapp_notified=False,
            )
            db.add(record)
            existing_records[student_id] = record
            created_count += 1
        else:
            record.status = status
            record.marked_by_teacher_id = submitted_by_teacher_id
            updated_count += 1

        if status == AttendanceStatus.ABSENT and not record.whatsapp_notified:
            db.flush()
            existing_alert = db.scalar(
                select(ActionQueue.id)
                .where(
                    ActionQueue.school_id == school_id,
                    ActionQueue.attendance_record_id == record.id,
                    ActionQueue.action_type == ActionType.ABSENCE_ALERT,
                    ActionQueue.status.in_(
                        [ActionStatus.PENDING_APPROVAL, ActionStatus.SENT]
                    ),
                )
                .limit(1)
            )
            if existing_alert is not None:
                result_records.append(
                    AttendanceRecordRead(
                        student_id=student.id,
                        roll_number=student.roll_number,
                        full_name=student.full_name,
                        status=record.status,
                        whatsapp_notified=record.whatsapp_notified,
                    )
                )
                continue
            parent = parent_users.get(student.parent_user_id) if student.parent_user_id else None
            parent_name = parent.full_name if parent else "Parent/Guardian"
            action = ActionQueue(
                school_id=school_id,
                action_type=ActionType.ABSENCE_ALERT,
                recipient_name=parent_name,
                recipient_whatsapp=student.parent_whatsapp_number,
                message_body=draft_absence_alert(
                    parent_name=parent_name,
                    student_name=student.full_name,
                    grade_level=classroom.grade_level,
                    section=classroom.section,
                    target_date=target_date,
                    language=school.default_whatsapp_lang,
                    school_name=school.name,
                ),
                status=ActionStatus.PENDING_APPROVAL,
                attendance_record_id=record.id,
            )
            db.add(action)
            alerts_queued += 1

        result_records.append(
            AttendanceRecordRead(
                student_id=student.id,
                roll_number=student.roll_number,
                full_name=student.full_name,
                status=record.status,
                whatsapp_notified=record.whatsapp_notified,
            )
        )
    db.flush()
    return BulkAttendanceResponse(
        classroom_id=classroom_id,
        target_date=target_date,
        created_count=created_count,
        updated_count=updated_count,
        alerts_queued=alerts_queued,
        records=result_records,
    )


def attendance_roster(
    db: Session, *, school_id: int, classroom_id: int, target_date: date
) -> tuple[ClassRoom, list[AttendanceRecordRead]]:
    classroom = db.scalar(
        select(ClassRoom).where(ClassRoom.id == classroom_id, ClassRoom.school_id == school_id)
    )
    if classroom is None:
        raise ValueError("Classroom was not found in this school")
    students = db.scalars(
        select(Student)
        .where(Student.classroom_id == classroom_id, Student.school_id == school_id)
        .order_by(Student.roll_number)
    ).all()
    attendance = {
        item.student_id: item
        for item in db.scalars(
            select(AttendanceRecord).where(
                AttendanceRecord.school_id == school_id,
                AttendanceRecord.date == target_date,
                AttendanceRecord.student_id.in_([student.id for student in students]),
            )
        ).all()
    } if students else {}
    roster = [
        AttendanceRecordRead(
            student_id=student.id,
            roll_number=student.roll_number,
            full_name=student.full_name,
            status=attendance[student.id].status if student.id in attendance else None,
            whatsapp_notified=attendance[student.id].whatsapp_notified if student.id in attendance else False,
        )
        for student in students
    ]
    return classroom, roster
