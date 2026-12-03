"""Shared FastAPI dependencies. Controllers use these to check the user."""

import hmac

from fastapi import Depends, HTTPException, Request, status
from fastapi.security import OAuth2PasswordBearer
from sqlalchemy.orm import Session

from app.database import get_db
from app.models.user import Role, User
from app.security import CSRF_HEADER, SESSION_COOKIE, decode_access_token, session_stamp

# auto_error off: the browser signs in with the session cookie instead. Kept so Swagger's Authorize button works.
oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/api/auth/login", auto_error=False)
SAFE_METHODS = {"GET", "HEAD", "OPTIONS"}


def user_for_token(db: Session, token: str) -> User | None:
    """The token's user, or None if the token is bad, expired, logged out or the account is unapproved."""
    claims = decode_access_token(token)
    user = db.get(User, claims[0]) if claims else None
    # Unapproved accounts never get tokens; checked again so a future un-approve path can't leak access.
    if user is None or not user.approved:
        return None
    return user if hmac.compare_digest(claims[1], session_stamp(user.password_hash, user.session_epoch)) else None


def get_current_user(
    request: Request, bearer: str | None = Depends(oauth2_scheme), db: Session = Depends(get_db)
) -> User:
    token = bearer or request.cookies.get(SESSION_COOKIE)
    if bearer is None and token and request.method not in SAFE_METHODS and request.headers.get(CSRF_HEADER) != "1":
        # Cookie-signed write without the header: possibly sent by another site (see security.CSRF_HEADER).
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Request refused: missing the ThesisFlow header")
    user = user_for_token(db, token) if token else None
    if user is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid or expired token")
    return user


def same_origin(request: Request) -> None:
    """For login and sign-up, which run before any session exists, so the CSRF header rule can't cover them.
    A page on another site (or another localhost port) could post a form here and sign the browser in to the
    attacker's account. Browsers say where a request came from; API clients send nothing and pass."""
    if request.headers.get("sec-fetch-site", "same-origin") not in ("same-origin", "none"):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Request refused: sent from another site")


def require_roles(*roles: Role):
    """Usage: user: User = Depends(require_roles(Role.coordinator))"""

    def checker(user: User = Depends(get_current_user)) -> User:
        if user.role not in roles:
            raise HTTPException(status.HTTP_403_FORBIDDEN, "Not allowed for your role")
        return user

    return checker
