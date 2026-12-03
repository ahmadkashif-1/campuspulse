from dataclasses import dataclass

from backend.app.models import TeacherProfile


@dataclass(frozen=True)
class TeacherCandidate:
    teacher_id: int
    match_score: float
    reason: str


def rank_substitute_candidates(
    candidates: list[TeacherProfile],
    subject_name: str,
    required_wing: str,
    excluded_teacher_ids: set[int] | None = None,
) -> list[TeacherCandidate]:
    excluded = excluded_teacher_ids or set()
    ranked: list[TeacherCandidate] = []
    for teacher in candidates:
        if not teacher.is_present_today or teacher.user_id in excluded:
            continue
        if teacher.wing_eligibility.value not in (required_wing, "BOTH"):
            continue
        subject_match = teacher.primary_subject.casefold() == subject_name.casefold()
        secondary_match = any(item.casefold() == subject_name.casefold() for item in teacher.secondary_subjects)
        score = teacher.star_rating + (2.0 if subject_match else 0.75 if secondary_match else 0.0)
        reason = "Subject match and availability" if subject_match else (
            "Secondary subject match and availability" if secondary_match else "Wing eligible and available"
        )
        ranked.append(TeacherCandidate(teacher.user_id, score, reason))
    return sorted(ranked, key=lambda candidate: (-candidate.match_score, candidate.teacher_id))
