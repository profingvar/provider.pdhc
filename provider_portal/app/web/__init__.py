from flask import Blueprint, request

web_bp = Blueprint('web', __name__)


@web_bp.before_request
def _web_csrf_protect():
    """DEBT-63: every state-changing request to the session-authenticated web
    UI (accept, report, sync) must carry the session's CSRF token.

    Reuses pdhc_keyauth's token (same session key, hidden field
    `keyauth_csrf_token` or header `X-CSRF-Token`, constant-time compare), so
    templates render it with `{{ keyauth_csrf_token() }}`. Honours
    KEYAUTH_CSRF_ENABLED like the keyauth blueprint does. The JSON API under
    /api/v1 is API-key authenticated and is not affected.
    """
    if request.method in ('GET', 'HEAD', 'OPTIONS'):
        return None
    from pdhc_keyauth.security import validate_csrf
    validate_csrf()
    return None


from . import views  # noqa: E402, F401
