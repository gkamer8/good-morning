"""Admin interface routes for Morning Drive."""

from fastapi import APIRouter, Form, Request
from fastapi.responses import RedirectResponse

from src.api.template_config import templates

from .auth import (
    add_session,
    generate_session_token,
    get_session_token,
    is_authenticated,
    remove_session,
    verify_admin_password,
)
from .health import router as health_router
from .invites import router as invites_router
from .music import router as music_router
from .previews import router as previews_router
from .scheduler import router as scheduler_router
from .users import router as users_router


# Main admin router
router = APIRouter()


@router.get("/")
async def admin_index(request: Request):
    """Admin index - redirect to login or music page."""
    if is_authenticated(request):
        return RedirectResponse(url="/admin/music", status_code=302)
    return RedirectResponse(url="/admin/login", status_code=302)


@router.get("/login")
async def admin_login_page(request: Request, error: str = None):
    """Admin login page."""
    return templates.TemplateResponse(
        request,
        "admin/login.html",
        {"error": error, "is_authenticated": False},
    )


@router.post("/login")
async def admin_login(password: str = Form(...)):
    """Handle admin login."""
    if verify_admin_password(password):
        token = generate_session_token()
        add_session(token)
        response = RedirectResponse(url="/admin/music", status_code=302)
        response.set_cookie(
            key="admin_session",
            value=token,
            httponly=True,
            max_age=86400,  # 24 hours
            samesite="lax"
        )
        return response
    return RedirectResponse(url="/admin/login?error=Invalid+password", status_code=302)


@router.get("/logout")
async def admin_logout(request: Request):
    """Handle admin logout."""
    token = get_session_token(request)
    if token:
        remove_session(token)
    response = RedirectResponse(url="/admin/login", status_code=302)
    response.delete_cookie("admin_session")
    return response


# Include sub-routers
router.include_router(health_router)
router.include_router(invites_router)
router.include_router(music_router)
router.include_router(previews_router)
router.include_router(scheduler_router)
router.include_router(users_router)
