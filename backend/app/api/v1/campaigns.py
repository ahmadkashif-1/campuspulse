from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from backend.app.core.database import get_db
from backend.app.core.dependencies import require_roles
from backend.app.models import Role, User
from backend.app.schemas.workflows import (
    CampaignResponse,
    FeeReminderCampaignRequest,
    PTMCampaignRequest,
)
from backend.app.services.campaign_service import generate_fee_reminders, generate_ptm_campaign

router = APIRouter(prefix="/campaigns", tags=["campaigns"])


@router.post("/ptm", response_model=CampaignResponse)
def create_ptm_campaign(
    payload: PTMCampaignRequest,
    user: User = Depends(require_roles(Role.PRINCIPAL)),
    db: Session = Depends(get_db),
) -> CampaignResponse:
    try:
        response = generate_ptm_campaign(
            db,
            school_id=user.school_id,
            target_date=payload.target_date,
            time_window=payload.time_window,
            classroom_ids=payload.classroom_ids,
            language=payload.language,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    db.commit()
    return response


@router.post("/fee-reminders", response_model=CampaignResponse)
def create_fee_reminder_campaign(
    payload: FeeReminderCampaignRequest,
    user: User = Depends(require_roles(Role.PRINCIPAL)),
    db: Session = Depends(get_db),
) -> CampaignResponse:
    try:
        response = generate_fee_reminders(
            db,
            school_id=user.school_id,
            classroom_ids=payload.classroom_ids,
            fee_statuses=payload.fee_statuses,
            language=payload.language,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    db.commit()
    return response
