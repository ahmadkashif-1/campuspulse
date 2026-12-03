from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.app.core.database import get_db
from backend.app.core.dependencies import require_roles
from backend.app.models import ActionQueue, ActionStatus, ActionType, Role, User
from backend.app.schemas.phase3 import (
    ActionApprovalRequest,
    ActionQueueRead,
    BulkActionApprovalRequest,
    BulkActionApprovalResponse,
)
from backend.app.services.approval_service import (
    approve_action_item,
    bulk_approve_actions,
    dismiss_action_item,
)

router = APIRouter(prefix="/actions", tags=["actions"])


def _http_error(exc: Exception) -> HTTPException:
    if isinstance(exc, ValueError) and "not found" in str(exc).lower():
        return HTTPException(status_code=404, detail=str(exc))
    if isinstance(exc, (ValueError, RuntimeError)):
        return HTTPException(
            status_code=502 if isinstance(exc, RuntimeError) else 409,
            detail=str(exc),
        )
    return HTTPException(status_code=500, detail="Action processing failed")


@router.get("", response_model=list[ActionQueueRead])
def list_actions(
    status_filter: ActionStatus | None = Query(default=None, alias="status"),
    action_type: ActionType | None = None,
    limit: int = Query(default=100, ge=1, le=500),
    user: User = Depends(require_roles(Role.PRINCIPAL, Role.TEACHER)),
    db: Session = Depends(get_db),
) -> list[ActionQueueRead]:
    statement = select(ActionQueue).where(ActionQueue.school_id == user.school_id)
    if user.role == Role.TEACHER:
        statement = statement.where(
            ActionQueue.action_type == ActionType.PROXY_NOTICE,
            ActionQueue.recipient_whatsapp == (user.phone or ""),
        )
    if status_filter is not None:
        statement = statement.where(ActionQueue.status == status_filter)
    if action_type is not None:
        statement = statement.where(ActionQueue.action_type == action_type)
    actions = db.scalars(
        statement.order_by(ActionQueue.created_at.desc(), ActionQueue.id.desc()).limit(limit)
    ).all()
    return [ActionQueueRead.model_validate(action) for action in actions]


@router.post("/{action_id}/approve", response_model=ActionQueueRead)
def approve_action(
    action_id: int,
    payload: ActionApprovalRequest | None = None,
    user: User = Depends(require_roles(Role.PRINCIPAL)),
    db: Session = Depends(get_db),
) -> ActionQueueRead:
    try:
        action = approve_action_item(
            db,
            school_id=user.school_id,
            action_id=action_id,
            message_body=payload.message_body if payload else None,
        )
        db.commit()
    except (ValueError, RuntimeError) as exc:
        db.rollback()
        raise _http_error(exc) from exc
    return ActionQueueRead.model_validate(action)


@router.post("/{action_id}/dismiss", response_model=ActionQueueRead)
def dismiss_action(
    action_id: int,
    user: User = Depends(require_roles(Role.PRINCIPAL)),
    db: Session = Depends(get_db),
) -> ActionQueueRead:
    try:
        action = dismiss_action_item(
            db,
            school_id=user.school_id,
            action_id=action_id,
        )
        db.commit()
    except ValueError as exc:
        db.rollback()
        raise _http_error(exc) from exc
    return ActionQueueRead.model_validate(action)


@router.post("/bulk-approve", response_model=BulkActionApprovalResponse)
def bulk_approve(
    payload: BulkActionApprovalRequest | None = None,
    user: User = Depends(require_roles(Role.PRINCIPAL)),
    db: Session = Depends(get_db),
) -> BulkActionApprovalResponse:
    try:
        actions = bulk_approve_actions(
            db,
            school_id=user.school_id,
            action_ids=payload.action_ids if payload else None,
        )
        db.commit()
    except (ValueError, RuntimeError) as exc:
        db.rollback()
        raise _http_error(exc) from exc
    return BulkActionApprovalResponse(
        approved_count=len(actions),
        actions=[ActionQueueRead.model_validate(action) for action in actions],
    )
