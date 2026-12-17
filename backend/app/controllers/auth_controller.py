from fastapi import APIRouter, BackgroundTasks, Depends, Request, Response, status
from fastapi.security import OAuth2PasswordRequestForm
from sqlalchemy.orm import Session

from app.database import get_db
from app.deps import get_current_user, same_origin
from app.models.user import User
from app.schemas.user import (
    PasswordChangeIn, PasswordResetIn, PasswordResetRequestIn, ResendCodeIn, SignupOptionsOut, Token, UserCreate, UserOut,
    VerifyEmailIn,
)
from app.config import settings
from app import rate_limit
from app.security import CSRF_HEADER, DEVICE_COOKIE, DEVICE_TTL, SESSION_COOKIE, create_device_token, device_account
from app.services import auth_service

router = APIRouter(prefix="/api/auth", tags=["auth"])


@router.get("/signup-options", response_model=SignupOptionsOut)
def signup_options():
    # Public: the sign-up form renders roles, email domains and password rules from here.
    return SignupOptionsOut()


@router.post(
    "/register", response_model=UserOut, status_code=status.HTTP_201_CREATED, dependencies=[Depends(same_origin)]
)
def register(request: Request, data: UserCreate, db: Session = Depends(get_db)):
    return auth_service.register(db, data, _ip(request))


def _ip(request: Request) -> str:
    return request.client.host if request.client else "unknown"


# The sign-up's code from its email. Sent with its ID and password, so only who registered can verify.
@router.post("/verify-email", response_model=UserOut, dependencies=[Depends(same_origin)])
def verify_email(request: Request, data: VerifyEmailIn, db: Session = Depends(get_db)):
    return auth_service.verify_email(db, data.id_number, data.password, data.code, _ip(request))


@router.post("/verify-email/resend", status_code=status.HTTP_204_NO_CONTENT, dependencies=[Depends(same_origin)])
def resend_code(request: Request, data: ResendCodeIn, db: Session = Depends(get_db)):
    auth_service.resend_code(db, data.id_number, data.password, _ip(request))


@router.post("/login", response_model=Token, dependencies=[Depends(same_origin)])
def login(
    request: Request, response: Response, form: OAuth2PasswordRequestForm = Depends(), db: Session = Depends(get_db)
):
    # OAuth2 form uses "username"; we treat it as the 8-digit ID number.
    ip = _ip(request)
    device = device_account(request.cookies.get(DEVICE_COOKIE))
    if device and (retry := rate_limit.login_hit(ip, device, form.username)):
        raise rate_limit.too_many(retry)
    token = auth_service.login(db, form.username, form.password, ip, device)
    # Renewed on every login. HttpOnly and only sent to auth routes (login, password reset): page scripts never see it.
    response.set_cookie(
        DEVICE_COOKIE, create_device_token(form.username), max_age=int(DEVICE_TTL.total_seconds()),
        path="/api/auth", httponly=True, samesite="strict",
    )
    return _session(request, response, token)


def _session(request: Request, response: Response, token: str) -> Token:
    # The browser's session (security.SESSION_COOKIE). The app's own page (it sends CSRF_HEADER) gets only that
    # HttpOnly cookie, so no page script ever holds the token; Swagger and API clients get it in the body too.
    response.set_cookie(
        SESSION_COOKIE, token, max_age=settings.jwt_expire_minutes * 60, path="/api", httponly=True, samesite="strict"
    )
    return Token(access_token=None if request.headers.get(CSRF_HEADER) == "1" else token)


@router.put("/password", response_model=Token)
def change_password(
    request: Request, response: Response, data: PasswordChangeIn, user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    # Every other session ends; this browser gets a fresh one so it stays logged in.
    return _session(request, response, auth_service.change_password(db, user, data.current_password, data.new_password, _ip(request)))


@router.post("/password-reset", status_code=status.HTTP_204_NO_CONTENT, dependencies=[Depends(same_origin)])
def request_password_reset(
    request: Request, data: PasswordResetRequestIn, background: BackgroundTasks, db: Session = Depends(get_db)
):
    # After the reply is sent, so how long the reply takes can't tell which IDs have accounts.
    background.add_task(auth_service.request_password_reset, db, data.id_number, _ip(request))


@router.post("/password-reset/confirm", status_code=status.HTTP_204_NO_CONTENT, dependencies=[Depends(same_origin)])
def reset_password(request: Request, data: PasswordResetIn, db: Session = Depends(get_db)):
    device = device_account(request.cookies.get(DEVICE_COOKIE))
    auth_service.reset_password(db, data.id_number, data.code, data.new_password, _ip(request), device)


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
def logout(response: Response, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    # Ends every session of this person, not just this browser: a copied token stops working too.
    auth_service.logout_everywhere(db, user)
    response.delete_cookie(SESSION_COOKIE, path="/api", httponly=True, samesite="strict")


@router.get("/me", response_model=UserOut)
def me(user: User = Depends(get_current_user)):
    return user
