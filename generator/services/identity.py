import uuid
from dataclasses import dataclass

from generator.models import UserPreferences

VISITOR_COOKIE_NAME = "fmc_visitor_id"
SESSION_COOKIE_NAME = "fmc_session_id"
# Maximum standard browser persistent cookie lifetime (400 days), refreshed on visits
VISITOR_COOKIE_MAX_AGE = 400 * 24 * 60 * 60


@dataclass
class VisitorContext:
    preferences: UserPreferences
    browser_session_id: str
    set_visitor_cookie: bool
    set_session_cookie: bool
    is_secure: bool = False


def _parse_uuid(raw_value: str):
    if not raw_value:
        return None
    try:
        return uuid.UUID(str(raw_value).strip())
    except (ValueError, AttributeError, TypeError):
        return None


def resolve_visitor_context(request) -> VisitorContext:
    """Resolve persistent anonymous user preferences and browser-session token."""
    raw_visitor = request.COOKIES.get(VISITOR_COOKIE_NAME, "")
    parsed_visitor = _parse_uuid(raw_visitor)

    if parsed_visitor is not None:
        preferences, _ = UserPreferences.objects.get_or_create(visitor_id=parsed_visitor)
    else:
        preferences = UserPreferences.objects.create()

    # Always refresh persistent cookie expiration so anonymous history lasts indefinitely
    set_visitor_cookie = True

    raw_session = (request.COOKIES.get(SESSION_COOKIE_NAME) or "").strip()
    if raw_session and len(raw_session) <= 64 and raw_session.isalnum():
        browser_session_id = raw_session
        set_session_cookie = False
    else:
        browser_session_id = uuid.uuid4().hex
        set_session_cookie = True

    return VisitorContext(
        preferences=preferences,
        browser_session_id=browser_session_id,
        set_visitor_cookie=set_visitor_cookie,
        set_session_cookie=set_session_cookie,
        is_secure=bool(request.is_secure()),
    )


def attach_identity_cookies(response, ctx: VisitorContext):
    """Persist sliding long-lived visitor cookie and session-scoped browser session cookie."""
    if ctx.set_visitor_cookie:
        response.set_cookie(
            VISITOR_COOKIE_NAME,
            str(ctx.preferences.visitor_id),
            max_age=VISITOR_COOKIE_MAX_AGE,
            httponly=True,
            secure=ctx.is_secure,
            samesite="Lax",
        )
    if ctx.set_session_cookie:
        response.set_cookie(
            SESSION_COOKIE_NAME,
            ctx.browser_session_id,
            max_age=None,
            expires=None,
            httponly=True,
            secure=ctx.is_secure,
            samesite="Lax",
        )
    return response
