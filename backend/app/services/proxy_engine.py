from datetime import date

from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.app.models import (
    ActionQueue,
    ActionStatus,
    ActionType,
    AttendanceStatus,
    ClassRoom,
    DayOfWeek,
    ProxyAssignment,
    ProxyStatus,
    School,
    TeacherAttendanceRecord,
    TeacherProfile,
    TimeSlot,
    TimetableEntry,
    User,
)
from backend.app.schemas.workflows import (
    ProxyCandidateScore,
    ProxyPeriodResult,
    ProxyPlanResponse,
)
from backend.app.services.whatsapp_drafter import draft_proxy_notice


def _weekday(target_date: date) -> DayOfWeek | None:
    weekdays = (
        DayOfWeek.MONDAY,
        DayOfWeek.TUESDAY,
        DayOfWeek.WEDNESDAY,
        DayOfWeek.THURSDAY,
        DayOfWeek.FRIDAY,
    )
    return weekdays[target_date.weekday()] if target_date.weekday() < len(weekdays) else None


def _is_wing_match(teacher: TeacherProfile, classroom: ClassRoom) -> bool:
    return teacher.wing_eligibility.value in (classroom.wing.value, "BOTH")


def generate_proxy_plan(db: Session, target_date: date, absent_teacher_id: int) -> ProxyPlanResponse:
    absent_profile = db.get(TeacherProfile, absent_teacher_id)
    if absent_profile is None:
        raise ValueError("Teacher profile was not found")
    absent_user = db.get(User, absent_teacher_id)
    if absent_user is None or not absent_user.is_active:
        raise ValueError("Teacher is inactive or was not found")
    school_id = absent_user.school_id
    school = db.get(School, school_id)
    if school is None:
        raise ValueError("School was not found")
    absent_profile.is_present_today = False
    attendance_record = db.scalar(
        select(TeacherAttendanceRecord).where(
            TeacherAttendanceRecord.school_id == school_id,
            TeacherAttendanceRecord.teacher_id == absent_teacher_id,
            TeacherAttendanceRecord.date == target_date,
        )
    )
    if attendance_record is None:
        db.add(
            TeacherAttendanceRecord(
                school_id=school_id,
                teacher_id=absent_teacher_id,
                date=target_date,
                status=AttendanceStatus.ABSENT,
            )
        )
    else:
        attendance_record.status = AttendanceStatus.ABSENT

    weekday = _weekday(target_date)
    if weekday is None:
        db.flush()
        return ProxyPlanResponse(
            target_date=target_date,
            absent_teacher_id=absent_teacher_id,
            periods=[],
            covered_count=0,
            uncovered_count=0,
        )

    scheduled_entries = db.scalars(
        select(TimetableEntry)
        .where(
            TimetableEntry.school_id == school_id,
            TimetableEntry.day_of_week == weekday,
            TimetableEntry.teacher_id == absent_teacher_id,
        )
        .order_by(TimetableEntry.timeslot_id, TimetableEntry.classroom_id)
    ).all()
    if not scheduled_entries:
        db.flush()
        return ProxyPlanResponse(
            target_date=target_date,
            absent_teacher_id=absent_teacher_id,
            periods=[],
            covered_count=0,
            uncovered_count=0,
        )

    teacher_rows = db.execute(
        select(TeacherProfile, User)
        .join(User, User.id == TeacherProfile.user_id)
        .where(
            User.school_id == school_id,
            User.is_active.is_(True),
            TeacherProfile.is_present_today.is_(True),
        )
    ).all()
    profiles = {profile.user_id: (profile, user) for profile, user in teacher_rows}
    profiles.pop(absent_teacher_id, None)

    day_entries = db.scalars(
        select(TimetableEntry).where(
            TimetableEntry.school_id == school_id,
            TimetableEntry.day_of_week == weekday,
        )
    ).all()
    daily_loads: dict[int, int] = {}
    occupied_slots: set[tuple[int, int]] = set()
    for entry in day_entries:
        daily_loads[entry.teacher_id] = daily_loads.get(entry.teacher_id, 0) + 1
        occupied_slots.add((entry.teacher_id, entry.timeslot_id))
    proxy_entries = db.scalars(
        select(ProxyAssignment).where(
            ProxyAssignment.school_id == school_id,
            ProxyAssignment.date == target_date,
            ProxyAssignment.status.in_([ProxyStatus.PENDING_APPROVAL, ProxyStatus.APPROVED]),
        )
    ).all()
    for proxy in proxy_entries:
        daily_loads[proxy.substitute_teacher_id] = daily_loads.get(proxy.substitute_teacher_id, 0) + 1
        occupied_slots.add((proxy.substitute_teacher_id, proxy.timeslot_id))

    rooms = {
        room.id: room
        for room in db.scalars(
            select(ClassRoom).where(ClassRoom.school_id == school_id)
        ).all()
    }
    timeslots = {
        slot.id: slot
        for slot in db.scalars(
            select(TimeSlot).where(TimeSlot.school_id == school_id)
        ).all()
    }
    results: list[ProxyPeriodResult] = []

    for entry in scheduled_entries:
        classroom = rooms.get(entry.classroom_id)
        slot = timeslots.get(entry.timeslot_id)
        if classroom is None or slot is None:
            results.append(
                ProxyPeriodResult(
                    timeslot_id=entry.timeslot_id,
                    period_number=0,
                    classroom_id=entry.classroom_id,
                    grade_level=0,
                    section="?",
                    room_number="?",
                    subject_name=entry.subject_name,
                    assignment_id=None,
                    substitute_teacher_id=None,
                    match_reason=None,
                    status=None,
                    uncovered_reason="Classroom or time slot data is missing",
                    candidate_scores=[],
                )
            )
            continue

        existing = db.scalar(
            select(ProxyAssignment).where(
                ProxyAssignment.school_id == school_id,
                ProxyAssignment.date == target_date,
                ProxyAssignment.original_teacher_id == absent_teacher_id,
                ProxyAssignment.timeslot_id == entry.timeslot_id,
                ProxyAssignment.classroom_id == entry.classroom_id,
                ProxyAssignment.status.in_([ProxyStatus.PENDING_APPROVAL, ProxyStatus.APPROVED]),
            )
        )
        if existing is not None:
            results.append(
                ProxyPeriodResult(
                    timeslot_id=entry.timeslot_id,
                    period_number=slot.period_number,
                    classroom_id=classroom.id,
                    grade_level=classroom.grade_level,
                    section=classroom.section,
                    room_number=classroom.room_number,
                    subject_name=entry.subject_name,
                    assignment_id=existing.id,
                    substitute_teacher_id=existing.substitute_teacher_id,
                    match_reason=existing.match_reason,
                    status=existing.status,
                    uncovered_reason=None,
                    candidate_scores=[],
                )
            )
            continue

        preliminary: list[tuple[TeacherProfile, User, float, list[str], bool, bool]] = []
        for profile, user in profiles.values():
            used = daily_loads.get(profile.user_id, 0)
            subject = entry.subject_name.strip().casefold()
            primary_match = profile.primary_subject.strip().casefold() == subject
            secondary_match = any(item.strip().casefold() == subject for item in profile.secondary_subjects)
            wing_match = _is_wing_match(profile, classroom)
            score = (
                (50 if primary_match else 30 if secondary_match else 0)
                + (40 if wing_match else -100)
                + profile.star_rating * 10
                - 5 * used
            )
            reasons = [
                f"+{50 if primary_match else 30 if secondary_match else 0} subject points"
                if primary_match or secondary_match
                else "0 subject points",
                "+40 wing points" if wing_match else "-100 wing mismatch points",
                f"+{profile.star_rating * 10:.0f} star-rating points",
                f"-{5 * used} workload points ({used}/{profile.max_daily_periods} periods used)",
            ]
            has_slot_conflict = (profile.user_id, entry.timeslot_id) in occupied_slots
            at_capacity = used >= profile.max_daily_periods
            if has_slot_conflict:
                reasons.append("Unavailable: already teaching or assigned in this period")
            if at_capacity:
                reasons.append("Unavailable: daily period limit reached")
            base_eligible = not has_slot_conflict and not at_capacity
            preliminary.append((profile, user, score, reasons, base_eligible, wing_match))

        matching_wing_available = any(
            eligible and wing_match
            for _, _, _, _, eligible, wing_match in preliminary
        )
        senior_mismatch_blocked = classroom.grade_level in (9, 10) and matching_wing_available
        candidates: list[ProxyCandidateScore] = []
        for profile, user, score, reasons, base_eligible, wing_match in preliminary:
            eligible = base_eligible and not (
                senior_mismatch_blocked and not wing_match
            )
            if senior_mismatch_blocked and not wing_match and base_eligible:
                reasons.append("Unavailable: senior-grade wing mismatch while a wing-matched teacher is available")
            candidates.append(
                ProxyCandidateScore(
                    teacher_id=profile.user_id,
                    teacher_name=user.full_name,
                    primary_subject=profile.primary_subject,
                    score=round(score, 2),
                    eligible=eligible,
                    periods_used=daily_loads.get(profile.user_id, 0),
                    max_daily_periods=profile.max_daily_periods,
                    explanation=reasons,
                )
            )
        candidates.sort(key=lambda candidate: (-candidate.score, candidate.teacher_id))
        winner = next((candidate for candidate in candidates if candidate.eligible), None)
        if winner is None:
            results.append(
                ProxyPeriodResult(
                    timeslot_id=entry.timeslot_id,
                    period_number=slot.period_number,
                    classroom_id=classroom.id,
                    grade_level=classroom.grade_level,
                    section=classroom.section,
                    room_number=classroom.room_number,
                    subject_name=entry.subject_name,
                    assignment_id=None,
                    substitute_teacher_id=None,
                    match_reason=None,
                    status=None,
                    uncovered_reason="No active, present teacher is available without a timetable conflict or daily-load violation",
                    candidate_scores=candidates,
                )
            )
            continue

        profile, teacher_user = profiles[winner.teacher_id]
        used_before_assignment = daily_loads.get(winner.teacher_id, 0)
        wing_label = classroom.wing.value.title()
        match_reason = (
            f"{profile.star_rating:.1f}★ {wing_label} {profile.primary_subject} Specialist "
            f"• Free in Period {slot.period_number} "
            f"• {used_before_assignment}/{profile.max_daily_periods} periods used"
        )
        assignment = ProxyAssignment(
            school_id=school_id,
            date=target_date,
            timeslot_id=slot.id,
            classroom_id=classroom.id,
            original_teacher_id=absent_teacher_id,
            substitute_teacher_id=winner.teacher_id,
            match_reason=match_reason,
            status=ProxyStatus.PENDING_APPROVAL,
        )
        db.add(assignment)
        db.flush()
        db.add(
            ActionQueue(
                school_id=school_id,
                action_type=ActionType.PROXY_NOTICE,
                recipient_name=teacher_user.full_name,
                recipient_whatsapp=teacher_user.phone or "",
                message_body=draft_proxy_notice(
                    teacher_name=teacher_user.full_name,
                    period_number=slot.period_number,
                    start_time=slot.start_time.strftime("%H:%M"),
                    end_time=slot.end_time.strftime("%H:%M"),
                    grade_level=classroom.grade_level,
                    section=classroom.section,
                    room_number=classroom.room_number,
                    subject_name=entry.subject_name,
                    language=school.default_whatsapp_lang,
                    school_name=school.name,
                ),
                status=ActionStatus.PENDING_APPROVAL,
                proxy_assignment_id=assignment.id,
            )
        )
        daily_loads[winner.teacher_id] = used_before_assignment + 1
        occupied_slots.add((winner.teacher_id, slot.id))
        results.append(
            ProxyPeriodResult(
                timeslot_id=slot.id,
                period_number=slot.period_number,
                classroom_id=classroom.id,
                grade_level=classroom.grade_level,
                section=classroom.section,
                room_number=classroom.room_number,
                subject_name=entry.subject_name,
                assignment_id=assignment.id,
                substitute_teacher_id=winner.teacher_id,
                match_reason=match_reason,
                status=ProxyStatus.PENDING_APPROVAL,
                uncovered_reason=None,
                candidate_scores=candidates,
            )
        )

    db.flush()
    covered = sum(1 for result in results if result.assignment_id is not None)
    return ProxyPlanResponse(
        target_date=target_date,
        absent_teacher_id=absent_teacher_id,
        periods=results,
        covered_count=covered,
        uncovered_count=len(results) - covered,
    )
