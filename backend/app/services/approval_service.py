from datetime import datetime, timezone

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from backend.app.models import (
    ActionQueue,
    ActionStatus,
    ActionType,
    AttendanceRecord,
    ClassRoom,
    ProxyAssignment,
    ProxyStatus,
    School,
    TeacherProfile,
    TimeSlot,
    TimetableEntry,
    User,
)
from backend.app.services.schedule_service import day_for_date
from backend.app.services.whatsapp_drafter import draft_proxy_notice
from backend.app.services.whatsapp_sender import send_whatsapp_message


def _action(db: Session, *, school_id: int, action_id: int) -> ActionQueue:
    action = db.scalar(
        select(ActionQueue).where(
            ActionQueue.id == action_id,
            ActionQueue.school_id == school_id,
        )
    )
    if action is None:
        raise ValueError("Action item was not found in this school")
    return action


def _proxy(db: Session, *, school_id: int, proxy_id: int) -> ProxyAssignment:
    proxy = db.scalar(
        select(ProxyAssignment).where(
            ProxyAssignment.id == proxy_id,
            ProxyAssignment.school_id == school_id,
        )
    )
    if proxy is None:
        raise ValueError("Proxy assignment was not found in this school")
    return proxy


def approve_action_item(
    db: Session,
    *,
    school_id: int,
    action_id: int,
    message_body: str | None = None,
) -> ActionQueue:
    action = _action(db, school_id=school_id, action_id=action_id)
    if message_body is not None:
        message_body = message_body.strip()
        if not message_body:
            raise ValueError("Edited message body cannot be empty")
        if len(message_body) > 2000:
            raise ValueError("Message body cannot exceed 2000 characters")
        if action.status == ActionStatus.SENT and message_body != action.message_body:
            raise ValueError("A sent message cannot be edited")

    if action.status == ActionStatus.DISMISSED:
        raise ValueError("Dismissed action items cannot be approved")

    if message_body is not None:
        action.message_body = message_body

    if action.action_type == ActionType.PROXY_NOTICE and action.proxy_assignment_id is not None:
        proxy = _proxy(
            db,
            school_id=school_id,
            proxy_id=action.proxy_assignment_id,
        )
        if proxy.status == ProxyStatus.REJECTED:
            raise ValueError("A rejected proxy assignment cannot be approved")
        proxy.status = ProxyStatus.APPROVED

    if action.status != ActionStatus.SENT:
        receipt = send_whatsapp_message(action.recipient_whatsapp, action.message_body)
        action.status = ActionStatus.SENT
        action.sent_at = datetime.now(timezone.utc)
        action.delivery_provider = receipt.provider
        action.delivery_status = receipt.status
        action.provider_message_id = receipt.message_id

    if action.action_type == ActionType.ABSENCE_ALERT and action.attendance_record_id is not None:
        attendance = db.scalar(
            select(AttendanceRecord).where(
                AttendanceRecord.id == action.attendance_record_id,
                AttendanceRecord.school_id == school_id,
            )
        )
        if attendance is not None:
            attendance.whatsapp_notified = True
    db.flush()
    return action


def dismiss_action_item(
    db: Session, *, school_id: int, action_id: int
) -> ActionQueue:
    action = _action(db, school_id=school_id, action_id=action_id)
    if action.status == ActionStatus.SENT:
        raise ValueError("Sent action items cannot be dismissed")
    if action.status == ActionStatus.DISMISSED:
        return action
    action.status = ActionStatus.DISMISSED
    if action.action_type == ActionType.PROXY_NOTICE and action.proxy_assignment_id is not None:
        proxy = _proxy(db, school_id=school_id, proxy_id=action.proxy_assignment_id)
        if proxy.status == ProxyStatus.PENDING_APPROVAL:
            proxy.status = ProxyStatus.REJECTED
    db.flush()
    return action


def bulk_approve_actions(
    db: Session,
    *,
    school_id: int,
    action_ids: list[int] | None = None,
) -> list[ActionQueue]:
    if action_ids is not None and len(action_ids) != len(set(action_ids)):
        raise ValueError("Action IDs must not contain duplicates")
    statement = select(ActionQueue).where(ActionQueue.school_id == school_id)
    if action_ids is None:
        statement = statement.where(ActionQueue.status == ActionStatus.PENDING_APPROVAL)
    elif not action_ids:
        return []
    else:
        statement = statement.where(ActionQueue.id.in_(action_ids))
    actions = db.scalars(statement.order_by(ActionQueue.id)).all()
    if action_ids is not None and len(actions) != len(action_ids):
        raise ValueError("One or more action items were not found in this school")
    dismissed = [action.id for action in actions if action.status == ActionStatus.DISMISSED]
    if dismissed:
        raise ValueError(f"Dismissed action items cannot be approved: {dismissed}")
    return [
        approve_action_item(db, school_id=school_id, action_id=action.id)
        for action in actions
    ]


def _proxy_notice(
    db: Session,
    *,
    school_id: int,
    proxy: ProxyAssignment,
) -> ActionQueue:
    action = db.scalar(
        select(ActionQueue).where(
            ActionQueue.school_id == school_id,
            ActionQueue.proxy_assignment_id == proxy.id,
            ActionQueue.action_type == ActionType.PROXY_NOTICE,
        )
    )
    if action is not None:
        return action

    weekday = day_for_date(proxy.date)
    if weekday is None:
        raise ValueError("A proxy notice cannot be composed for a weekend timetable")
    context = db.execute(
        select(TimetableEntry, ClassRoom, TimeSlot, User)
        .join(ClassRoom, ClassRoom.id == TimetableEntry.classroom_id)
        .join(TimeSlot, TimeSlot.id == TimetableEntry.timeslot_id)
        .join(User, User.id == proxy.substitute_teacher_id)
        .where(
            TimetableEntry.school_id == school_id,
            TimetableEntry.day_of_week == weekday,
            TimetableEntry.teacher_id == proxy.original_teacher_id,
            TimetableEntry.classroom_id == proxy.classroom_id,
            TimetableEntry.timeslot_id == proxy.timeslot_id,
            ClassRoom.school_id == school_id,
            TimeSlot.school_id == school_id,
            User.school_id == school_id,
        )
    ).first()
    if context is None:
        raise ValueError("The scheduled class for this proxy assignment was not found")
    entry, classroom, timeslot, substitute = context
    school = db.get(School, school_id)
    if school is None:
        raise ValueError("School was not found")
    action = ActionQueue(
        school_id=school_id,
        action_type=ActionType.PROXY_NOTICE,
        recipient_name=substitute.full_name,
        recipient_whatsapp=substitute.phone or "",
        message_body=draft_proxy_notice(
            teacher_name=substitute.full_name,
            period_number=timeslot.period_number,
            start_time=timeslot.start_time.strftime("%H:%M"),
            end_time=timeslot.end_time.strftime("%H:%M"),
            grade_level=classroom.grade_level,
            section=classroom.section,
            room_number=classroom.room_number,
            subject_name=entry.subject_name,
            language=school.default_whatsapp_lang,
            school_name=school.name,
        ),
        status=ActionStatus.PENDING_APPROVAL,
        proxy_assignment_id=proxy.id,
    )
    db.add(action)
    db.flush()
    return action


def approve_proxy_assignment(
    db: Session, *, school_id: int, proxy_id: int
) -> tuple[ProxyAssignment, ActionQueue]:
    proxy = _proxy(db, school_id=school_id, proxy_id=proxy_id)
    if proxy.status == ProxyStatus.REJECTED:
        raise ValueError("Rejected proxy assignments cannot be approved")
    proxy.status = ProxyStatus.APPROVED
    action = _proxy_notice(db, school_id=school_id, proxy=proxy)
    action = approve_action_item(
        db,
        school_id=school_id,
        action_id=action.id,
    )
    db.flush()
    return proxy, action


def _assert_replacement_available(
    db: Session,
    *,
    school_id: int,
    proxy: ProxyAssignment,
    teacher_id: int,
) -> tuple[TeacherProfile, User]:
    profile, user = db.execute(
        select(TeacherProfile, User)
        .join(User, User.id == TeacherProfile.user_id)
        .where(
            TeacherProfile.user_id == teacher_id,
            User.school_id == school_id,
            User.is_active.is_(True),
            TeacherProfile.is_present_today.is_(True),
        )
    ).one_or_none() or (None, None)
    if profile is None or user is None:
        raise ValueError("Replacement teacher must be active, present, and in this school")
    if teacher_id in (proxy.original_teacher_id, proxy.substitute_teacher_id):
        raise ValueError("Replacement teacher must differ from the original and rejected substitute")

    weekday = day_for_date(proxy.date)
    scheduled_count = 0
    if weekday is not None:
        scheduled_count = db.scalar(
            select(func.count())
            .select_from(TimetableEntry)
            .where(
                TimetableEntry.school_id == school_id,
                TimetableEntry.day_of_week == weekday,
                TimetableEntry.teacher_id == teacher_id,
            )
        ) or 0
        slot_conflict = db.scalar(
            select(TimetableEntry.id).where(
                TimetableEntry.school_id == school_id,
                TimetableEntry.day_of_week == weekday,
                TimetableEntry.teacher_id == teacher_id,
                TimetableEntry.timeslot_id == proxy.timeslot_id,
            ).limit(1)
        )
        if slot_conflict is not None:
            raise ValueError("Replacement teacher already has a class in this period")

    active_proxies = db.scalars(
        select(ProxyAssignment).where(
            ProxyAssignment.school_id == school_id,
            ProxyAssignment.date == proxy.date,
            ProxyAssignment.substitute_teacher_id == teacher_id,
            ProxyAssignment.status.in_([ProxyStatus.PENDING_APPROVAL, ProxyStatus.APPROVED]),
        )
    ).all()
    if any(item.timeslot_id == proxy.timeslot_id for item in active_proxies):
        raise ValueError("Replacement teacher already has a proxy in this period")
    if scheduled_count + len(active_proxies) >= profile.max_daily_periods:
        raise ValueError("Replacement teacher has reached their daily period limit")
    return profile, user


def reject_proxy_assignment(
    db: Session,
    *,
    school_id: int,
    proxy_id: int,
    replacement_teacher_id: int | None = None,
) -> tuple[ProxyAssignment, ActionQueue | None, ProxyAssignment | None, ActionQueue | None]:
    proxy = _proxy(db, school_id=school_id, proxy_id=proxy_id)
    if proxy.status == ProxyStatus.APPROVED:
        raise ValueError("Approved proxy assignments cannot be rejected")
    if proxy.status == ProxyStatus.REJECTED:
        if replacement_teacher_id is not None:
            raise ValueError("A rejected proxy assignment cannot be reassigned again")
        old_action = db.scalar(
            select(ActionQueue).where(
                ActionQueue.school_id == school_id,
                ActionQueue.proxy_assignment_id == proxy.id,
                ActionQueue.action_type == ActionType.PROXY_NOTICE,
            )
        )
        return proxy, old_action, None, None

    old_action = db.scalar(
        select(ActionQueue).where(
            ActionQueue.school_id == school_id,
            ActionQueue.proxy_assignment_id == proxy.id,
            ActionQueue.action_type == ActionType.PROXY_NOTICE,
        )
    )
    if replacement_teacher_id is not None:
        profile, substitute = _assert_replacement_available(
            db,
            school_id=school_id,
            proxy=proxy,
            teacher_id=replacement_teacher_id,
        )
    else:
        profile = substitute = None

    proxy.status = ProxyStatus.REJECTED
    if old_action is not None and old_action.status == ActionStatus.PENDING_APPROVAL:
        old_action.status = ActionStatus.DISMISSED
    if replacement_teacher_id is None or profile is None or substitute is None:
        db.flush()
        return proxy, old_action, None, None

    replacement = ProxyAssignment(
        school_id=school_id,
        date=proxy.date,
        timeslot_id=proxy.timeslot_id,
        classroom_id=proxy.classroom_id,
        original_teacher_id=proxy.original_teacher_id,
        substitute_teacher_id=replacement_teacher_id,
        match_reason="Manual reassignment by Principal",
        status=ProxyStatus.PENDING_APPROVAL,
    )
    db.add(replacement)
    db.flush()
    weekday = day_for_date(proxy.date)
    if weekday is None:
        raise ValueError("A proxy notice cannot be composed for a weekend timetable")
    context = db.execute(
        select(TimetableEntry, ClassRoom, TimeSlot)
        .join(ClassRoom, ClassRoom.id == TimetableEntry.classroom_id)
        .join(TimeSlot, TimeSlot.id == TimetableEntry.timeslot_id)
        .where(
            TimetableEntry.school_id == school_id,
            TimetableEntry.day_of_week == weekday,
            TimetableEntry.teacher_id == proxy.original_teacher_id,
            TimetableEntry.classroom_id == proxy.classroom_id,
            TimetableEntry.timeslot_id == proxy.timeslot_id,
            ClassRoom.school_id == school_id,
            TimeSlot.school_id == school_id,
        )
    ).first()
    if context is None:
        raise ValueError("The scheduled class for this proxy assignment was not found")
    entry, classroom, timeslot = context
    school = db.get(School, school_id)
    if school is None:
        raise ValueError("School was not found")
    replacement_action = ActionQueue(
        school_id=school_id,
        action_type=ActionType.PROXY_NOTICE,
        recipient_name=substitute.full_name,
        recipient_whatsapp=substitute.phone or "",
        message_body=draft_proxy_notice(
            teacher_name=substitute.full_name,
            period_number=timeslot.period_number,
            start_time=timeslot.start_time.strftime("%H:%M"),
            end_time=timeslot.end_time.strftime("%H:%M"),
            grade_level=classroom.grade_level,
            section=classroom.section,
            room_number=classroom.room_number,
            subject_name=entry.subject_name,
            language=school.default_whatsapp_lang,
            school_name=school.name,
        ),
        status=ActionStatus.PENDING_APPROVAL,
        proxy_assignment_id=replacement.id,
    )
    db.add(replacement_action)
    db.flush()
    return proxy, old_action, replacement, replacement_action


def bulk_approve_proxies(
    db: Session, *, school_id: int, proxy_ids: list[int]
) -> list[tuple[ProxyAssignment, ActionQueue]]:
    if len(proxy_ids) != len(set(proxy_ids)):
        raise ValueError("Proxy IDs must not contain duplicates")
    if not proxy_ids:
        return []
    proxies = db.scalars(
        select(ProxyAssignment).where(
            ProxyAssignment.school_id == school_id,
            ProxyAssignment.id.in_(proxy_ids),
        )
    ).all()
    if len(proxies) != len(proxy_ids):
        raise ValueError("One or more proxy assignments were not found in this school")
    if any(proxy.status == ProxyStatus.REJECTED for proxy in proxies):
        raise ValueError("Rejected proxy assignments cannot be approved")
    return [
        approve_proxy_assignment(db, school_id=school_id, proxy_id=proxy_id)
        for proxy_id in proxy_ids
    ]
