from fastapi import Depends, HTTPException, status
from fastapi.security import OAuth2PasswordBearer
from sqlalchemy.orm import Session

from app.auth import decode_access_token
from app.database import get_db
from app.doctors import live_profile
from app.models import User, RoleEnum, DoctorProfile, DoctorStatusEnum

oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/auth/login")


def get_current_user(token: str = Depends(oauth2_scheme), db: Session = Depends(get_db)) -> User:
    credentials_exception = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Could not validate credentials",
        headers={"WWW-Authenticate": "Bearer"},
    )
    payload = decode_access_token(token)
    if payload is None:
        raise credentials_exception

    user_id = payload.get("sub")
    user = db.query(User).filter(User.id == int(user_id)).first()
    if user is None:
        raise credentials_exception
    return user


def require_role(*allowed_roles: RoleEnum):
    """Usage: Depends(require_role(RoleEnum.doctor)) on any protected route."""

    def role_checker(current_user: User = Depends(get_current_user)) -> User:
        if current_user.role not in allowed_roles:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"This action requires role: {[r.value for r in allowed_roles]}",
            )
        return current_user

    return role_checker


def require_verified_doctor(
    current_user: User = Depends(require_role(RoleEnum.doctor)),
    db: Session = Depends(get_db),
) -> User:
    """Extra gate on top of require_role — blocks doctors still pending NMC/admin approval."""
    profile = db.query(DoctorProfile).filter(DoctorProfile.user_id == current_user.id).first()
    if not profile or not live_profile(profile):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Your doctor account is not verified yet (or access was revoked).",
        )
    return current_user
