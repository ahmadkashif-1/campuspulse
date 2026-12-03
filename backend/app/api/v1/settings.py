from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from backend.app.core.database import get_db
from backend.app.core.dependencies import get_current_user, require_roles
from backend.app.models import Role, School, User
from backend.app.schemas.onboarding import SchoolBrandingResponse, SchoolBrandingUpdate

router = APIRouter(prefix="/school", tags=["school settings"])


def _branding(school: School) -> SchoolBrandingResponse:
    return SchoolBrandingResponse(
        school_id=school.id,
        name=school.name,
        city=school.city,
        tagline=school.tagline,
        principal_name=school.principal_name,
        default_whatsapp_lang=school.default_whatsapp_lang,
        logo_url=school.logo_url,
    )


@router.get("/settings", response_model=SchoolBrandingResponse)
def get_school_settings(
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> SchoolBrandingResponse:
    school = db.get(School, user.school_id)
    if school is None:
        raise HTTPException(status_code=404, detail="School was not found")
    return _branding(school)


@router.put("/settings", response_model=SchoolBrandingResponse)
def update_school_settings(
    payload: SchoolBrandingUpdate,
    user: User = Depends(require_roles(Role.PRINCIPAL)),
    db: Session = Depends(get_db),
) -> SchoolBrandingResponse:
    school = db.get(School, user.school_id)
    if school is None:
        raise HTTPException(status_code=404, detail="School was not found")

    school.name = payload.name
    school.city = payload.city
    school.tagline = payload.tagline
    school.principal_name = payload.principal_name
    school.default_whatsapp_lang = payload.default_whatsapp_lang.value
    school.logo_url = payload.logo_url
    try:
        db.flush()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(
            status_code=409,
            detail="A school with this name already exists",
        ) from exc
    response = _branding(school)
    db.commit()
    return response
