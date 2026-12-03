from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.app.core.database import get_db
from backend.app.core.dependencies import get_current_user
from backend.app.core.security import create_access_token, verify_password
from backend.app.models import Role, User
from backend.app.schemas.auth import DemoLoginRequest, LoginRequest, TokenResponse, UserSummary

router = APIRouter(prefix="/auth", tags=["authentication"])

DEMO_EMAILS = {
    Role.PRINCIPAL: "principal@campuspulse.pk",
    Role.TEACHER: "senior.teacher@campuspulse.pk",
    Role.PARENT: "parent@campuspulse.pk",
}


def _token_response(user: User) -> TokenResponse:
    return TokenResponse(access_token=create_access_token(str(user.id)), user=UserSummary.model_validate(user))


@router.post("/login", response_model=TokenResponse)
def login(payload: LoginRequest, db: Session = Depends(get_db)) -> TokenResponse:
    user = db.scalar(select(User).where(User.email == payload.email))
    if user is None or not user.is_active or not verify_password(payload.password, user.hashed_password):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid email or password")
    return _token_response(user)


@router.post("/demo-login", response_model=TokenResponse)
def demo_login(payload: DemoLoginRequest, db: Session = Depends(get_db)) -> TokenResponse:
    user = db.scalar(select(User).where(User.email == DEMO_EMAILS[payload.role]))
    if user is None or not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Demo accounts are not seeded. Run `python scripts/seed_demo.py` first.",
        )
    return _token_response(user)


@router.get("/me", response_model=UserSummary)
def read_current_user(user: User = Depends(get_current_user)) -> UserSummary:
    return UserSummary.model_validate(user)
