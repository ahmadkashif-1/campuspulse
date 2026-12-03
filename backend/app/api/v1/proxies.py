from datetime import date

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.app.core.database import get_db
from backend.app.core.dependencies import require_roles
from backend.app.models import ProxyAssignment, ProxyStatus, Role, TeacherProfile, User
from backend.app.schemas.workflows import ProxyAssignmentRead, ProxyPlanRequest, ProxyPlanResponse
from backend.app.schemas.phase3 import ProxyDecisionResponse, ProxyRejectionRequest, ActionQueueRead
from backend.app.services.approval_service import (
    approve_proxy_assignment,
    reject_proxy_assignment,
)
from backend.app.services.proxy_engine import generate_proxy_plan

router = APIRouter(prefix="/proxies", tags=["proxies"])


@router.post("/mark-teacher-absent", response_model=ProxyPlanResponse)
def mark_teacher_absent(
    payload: ProxyPlanRequest,
    user: User = Depends(require_roles(Role.PRINCIPAL)),
    db: Session = Depends(get_db),
) -> ProxyPlanResponse:
    absent_teacher = db.get(User, payload.absent_teacher_id)
    if (
        absent_teacher is None
        or absent_teacher.school_id != user.school_id
        or db.get(TeacherProfile, payload.absent_teacher_id) is None
    ):
        raise HTTPException(status_code=404, detail="Teacher was not found in this school")
    try:
        result = generate_proxy_plan(db, payload.target_date, payload.absent_teacher_id)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    db.commit()
    return result


@router.get("", response_model=list[ProxyAssignmentRead])
def list_proxies(
    target_date: date | None = Query(default=None, alias="date"),
    status_filter: ProxyStatus | None = Query(default=None, alias="status"),
    user: User = Depends(require_roles(Role.PRINCIPAL, Role.TEACHER)),
    db: Session = Depends(get_db),
) -> list[ProxyAssignmentRead]:
    statement = select(ProxyAssignment).where(ProxyAssignment.school_id == user.school_id)
    if target_date is not None:
        statement = statement.where(ProxyAssignment.date == target_date)
    if status_filter is not None:
        statement = statement.where(ProxyAssignment.status == status_filter)
    assignments = db.scalars(
        statement.order_by(ProxyAssignment.date.desc(), ProxyAssignment.id.desc())
    ).all()
    return [ProxyAssignmentRead.model_validate(item) for item in assignments]


@router.post("/{proxy_id}/approve", response_model=ProxyDecisionResponse)
def approve_proxy(
    proxy_id: int,
    user: User = Depends(require_roles(Role.PRINCIPAL)),
    db: Session = Depends(get_db),
) -> ProxyDecisionResponse:
    try:
        proxy, action = approve_proxy_assignment(
            db,
            school_id=user.school_id,
            proxy_id=proxy_id,
        )
        db.commit()
    except (ValueError, RuntimeError) as exc:
        db.rollback()
        status_code = 404 if isinstance(exc, ValueError) and "not found" in str(exc).lower() else (
            502 if isinstance(exc, RuntimeError) else 409
        )
        raise HTTPException(status_code=status_code, detail=str(exc)) from exc
    return ProxyDecisionResponse(
        proxy=ProxyAssignmentRead.model_validate(proxy),
        action=ActionQueueRead.model_validate(action),
    )


@router.post("/{proxy_id}/reject", response_model=ProxyDecisionResponse)
def reject_proxy(
    proxy_id: int,
    payload: ProxyRejectionRequest | None = None,
    user: User = Depends(require_roles(Role.PRINCIPAL)),
    db: Session = Depends(get_db),
) -> ProxyDecisionResponse:
    try:
        proxy, action, replacement, replacement_action = reject_proxy_assignment(
            db,
            school_id=user.school_id,
            proxy_id=proxy_id,
            replacement_teacher_id=(
                payload.replacement_teacher_id if payload is not None else None
            ),
        )
        db.commit()
    except ValueError as exc:
        db.rollback()
        status_code = 404 if "not found" in str(exc).lower() else 409
        raise HTTPException(status_code=status_code, detail=str(exc)) from exc
    return ProxyDecisionResponse(
        proxy=ProxyAssignmentRead.model_validate(proxy),
        action=ActionQueueRead.model_validate(action) if action is not None else None,
        replacement_proxy=(
            ProxyAssignmentRead.model_validate(replacement)
            if replacement is not None
            else None
        ),
        replacement_action=(
            ActionQueueRead.model_validate(replacement_action)
            if replacement_action is not None
            else None
        ),
    )
