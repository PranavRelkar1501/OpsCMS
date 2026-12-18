"""Login, and user management (admins create accounts; there's no self sign-up)."""

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.security import OAuth2PasswordRequestForm
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from cms.deps import CurrentUser, SessionDep, SettingsDep, require_role
from cms.models import Role, User
from cms.schemas import Token, UserCreate, UserOut
from cms.security import create_access_token, hash_password, verify_password

router = APIRouter(prefix="/api/v1", tags=["auth & users"])
Admin = Annotated[User, Depends(require_role(Role.ADMIN))]


@router.post("/auth/token")
async def login(
    form: Annotated[OAuth2PasswordRequestForm, Depends()],
    session: SessionDep,
    settings: SettingsDep,
) -> Token:
    """OAuth2 password flow: `username` is the email. Also powers the Authorize button in /docs."""
    user = await session.scalar(select(User).where(User.email == form.username.lower()))
    ok = verify_password(form.password, user.password_hash if user else None)
    if user is None or not ok or not user.is_active:
        # One message for every failure, so it doesn't reveal which emails exist.
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Incorrect email or password")
    token = create_access_token(
        user.id, settings.jwt_secret.get_secret_value(), settings.jwt_ttl_minutes
    )
    return Token(access_token=token)


@router.get("/users/me")
async def me(user: CurrentUser) -> UserOut:
    return UserOut.model_validate(user)


@router.post("/users", status_code=status.HTTP_201_CREATED)
async def create_user(body: UserCreate, session: SessionDep, _: Admin) -> UserOut:
    user = User(
        email=body.email.lower(), password_hash=hash_password(body.password), role=body.role
    )
    session.add(user)
    try:
        await session.commit()
    except IntegrityError:
        raise HTTPException(status.HTTP_409_CONFLICT, "Email already registered") from None
    return UserOut.model_validate(user)


@router.get("/users")
async def list_users(session: SessionDep, _: Admin) -> list[UserOut]:
    users = await session.scalars(select(User).order_by(User.created_at))
    return [UserOut.model_validate(u) for u in users]
