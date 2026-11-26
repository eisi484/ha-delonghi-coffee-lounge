"""Pure helpers for Gigya (SAP CDC) login + passwordless JWT rotation.

Identity flow (My Coffee Lounge / Daedalus):
    POST /accounts.login   (apiKey in query, sessionExpiration=7776000)
        -> {sessionInfo: {sessionToken, sessionSecret}, id_token?: "<JWT>"}
    POST /accounts.getJWT  (apiKey + secret=sessionSecret in query,
                            Authorization: Bearer <sessionToken>)
        -> {id_token: "<JWT, 90-day TTL>"}

The JWT is passed as the AWS REST Bearer token and as the MQTT password
for the AWS IoT Core custom token authorizer (`dlg-prod-token-authorizer`).
"""

from __future__ import annotations

import base64
import json
from typing import Any, Final

from .const import GIGYA_API_KEYS, GIGYA_JWT_TTL_SECONDS, GIGYA_POOL_EU

GIGYA_API_KEY_DEFAULT: Final = GIGYA_API_KEYS[GIGYA_POOL_EU]
GIGYA_SESSION_EXPIRATION_SECONDS: Final = 7_776_000  # 90 days, app-aligned
GIGYA_LOGIN_INCLUDE: Final = "id_token,profile,data,preferences"

GIGYA_UNAUTHORIZED_USER_ERROR_CODE: Final = 403005

_CREDENTIAL_ERROR_CODES: Final = frozenset({403001, 403002, 403005, 403023, 403025, 403026, 403042})
_SESSION_ERROR_CODES: Final = frozenset({403012, 403035})
_TRANSIENT_ERROR_CODES: Final = frozenset({408, 429, 6005, 403048, 403120, 429000})


class GigyaAuthError(RuntimeError):
    """Raised when Gigya returns a non-zero errorCode or malformed payload."""

    def __init__(self, message: str, *, error_code: int = 0) -> None:
        super().__init__(message)
        self.error_code = error_code


def jwt_expiry(token: str) -> int | None:
    """Extract the `exp` UNIX timestamp claim from a JWT without verifying sig."""
    parts = token.split(".")
    if len(parts) != 3 or len(parts[1]) > 16_384:
        return None
    payload = parts[1]
    try:
        padded = payload + "=" * (-len(payload) % 4)
        claims = json.loads(base64.b64decode(padded, altchars=b"-_", validate=True))
    except (ValueError, RecursionError):
        return None
    expiry = claims.get("exp") if isinstance(claims, dict) else None
    return expiry if type(expiry) is int else None


def build_login_params(*, email: str, password: str) -> dict[str, str]:
    """Build POST form body for app-aligned `accounts.login` (apiKey goes in query)."""
    return {
        "loginID": email,
        "password": password,
        "targetEnv": "mobile",
        "sessionExpiration": str(GIGYA_SESSION_EXPIRATION_SECONDS),
        "include": GIGYA_LOGIN_INCLUDE,
    }


def build_login_query(*, api_key: str = GIGYA_API_KEY_DEFAULT) -> dict[str, str]:
    """Build query parameters for app-aligned `accounts.login`."""
    return {"apiKey": api_key}


def build_login_params_legacy(
    *,
    email: str,
    password: str,
    api_key: str = GIGYA_API_KEY_DEFAULT,
) -> dict[str, str]:
    """Legacy `accounts.login` form body with apiKey in body."""
    return {
        "loginID": email,
        "password": password,
        "apiKey": api_key,
        "targetEnv": "mobile",
        "include": "id_token",
        "sessionExpiration": str(GIGYA_SESSION_EXPIRATION_SECONDS),
    }


def check_gigya_error(payload: dict[str, Any]) -> None:
    """Raise GigyaAuthError if Gigya returned a non-zero errorCode."""
    error_code = payload.get("errorCode", 0)
    if error_code:
        try:
            code = int(error_code)
        except (TypeError, ValueError, OverflowError):
            code = -1
        if not code:
            return
        message = str(payload.get("errorMessage") or payload.get("errorDetails") or "unknown")[:120]
        raise GigyaAuthError(f"Gigya error {code}: {message}", error_code=code)


def parse_login_response(payload: dict[str, Any]) -> tuple[str, str, str | None]:
    """Extract (sessionToken, sessionSecret, id_token) from `accounts.login`."""
    check_gigya_error(payload)
    session = payload.get("sessionInfo")
    if not isinstance(session, dict):
        raise GigyaAuthError("Gigya login succeeded but sessionInfo is missing")
    session_token = session.get("sessionToken")
    session_secret = session.get("sessionSecret")
    if not isinstance(session_token, str) or not session_token:
        raise GigyaAuthError("Gigya login succeeded but sessionToken is empty")
    if not isinstance(session_secret, str) or not session_secret:
        raise GigyaAuthError("Gigya login succeeded but sessionSecret is empty")
    id_token = payload.get("id_token")
    if not isinstance(id_token, str) or not id_token:
        id_token = None
    return session_token, session_secret, id_token


def build_jwt_app_request(
    *,
    session_token: str,
    session_secret: str,
    api_key: str = GIGYA_API_KEY_DEFAULT,
    ttl_seconds: int = GIGYA_JWT_TTL_SECONDS,
) -> tuple[dict[str, str], dict[str, str], dict[str, str]]:
    """Build `(query, body, headers)` for app-aligned `accounts.getJWT`."""
    return (
        {"apiKey": api_key, "secret": session_secret},
        {"expiration": str(ttl_seconds)},
        {"Authorization": f"Bearer {session_token}"},
    )


def build_jwt_request_params(
    *,
    session_token: str,
    api_key: str = GIGYA_API_KEY_DEFAULT,
    ttl_seconds: int = GIGYA_JWT_TTL_SECONDS,
) -> dict[str, str]:
    """Legacy `accounts.getJWT` form body when no sessionSecret is available."""
    return {
        "apiKey": api_key,
        "oauth_token": session_token,
        "expiration": str(ttl_seconds),
    }


def parse_jwt_response(payload: dict[str, Any]) -> str:
    """Extract the JWT string from an `accounts.getJWT` response."""
    check_gigya_error(payload)
    token = payload.get("id_token")
    if not isinstance(token, str) or not token:
        raise GigyaAuthError("Gigya getJWT response contained no id_token")
    return token


def is_credential_error(exc: GigyaAuthError) -> bool:
    """True when Gigya explicitly rejected the account credentials."""
    return exc.error_code in _CREDENTIAL_ERROR_CODES


def is_session_error(exc: GigyaAuthError) -> bool:
    """True when Gigya explicitly rejected the session token/secret."""
    return is_credential_error(exc) or exc.error_code in _SESSION_ERROR_CODES


def is_transient_error(exc: GigyaAuthError) -> bool:
    """True for rate limits and transient server errors in Gigya payloads."""
    return exc.error_code in _TRANSIENT_ERROR_CODES or str(exc.error_code).startswith("5")
