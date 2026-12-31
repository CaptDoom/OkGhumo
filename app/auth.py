from fastapi import HTTPException, Request

from .db import get_session, delete_session


def current_user(request: Request):
    sid = request.cookies.get("session_id")
    sess = get_session(sid)
    if not sess:
        raise HTTPException(status_code=401, detail="Not authenticated")
    return sess["user"]


def require_role(request: Request, role):
    user = current_user(request)
    if user["role"] != role and user["role"] != "admin":
        raise HTTPException(status_code=403, detail="Forbidden")
    return user


def user_vendor_id(user):
    return user.get("vendor_id")