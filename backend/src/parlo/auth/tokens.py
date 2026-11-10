import uuid
from datetime import timedelta
from typing import Any

from itsdangerous import BadData, URLSafeTimedSerializer

COOKIE_NAME = "parlo_session"
OWNER_MAX_AGE = timedelta(days=30)
VISITOR_MAX_AGE = timedelta(hours=24)

_SALT = "parlo-session"


def _serializer(secret_key: str) -> URLSafeTimedSerializer:
    return URLSafeTimedSerializer(secret_key, salt=_SALT)


def max_age_for(kind: str) -> int:
    return int((OWNER_MAX_AGE if kind == "owner" else VISITOR_MAX_AGE).total_seconds())


def make_owner_token(secret_key: str) -> str:
    return _serializer(secret_key).dumps({"kind": "owner"})


def make_visitor_token(secret_key: str, visitor_id: uuid.UUID) -> str:
    return _serializer(secret_key).dumps({"kind": "visitor", "visitor_id": str(visitor_id)})


def load_token(secret_key: str, token: str) -> dict[str, Any] | None:
    """Return the payload, or None if the signature is bad or the token outlived its kind."""
    s = _serializer(secret_key)
    try:
        # The longest validity first to learn the kind; the kind then fixes the real max_age.
        payload = s.loads(token, max_age=max_age_for("owner"))
        if not isinstance(payload, dict):
            return None
        if payload.get("kind") == "visitor":
            payload = s.loads(token, max_age=max_age_for("visitor"))
        elif payload.get("kind") != "owner":
            return None
    except BadData:
        return None
    return dict(payload)
