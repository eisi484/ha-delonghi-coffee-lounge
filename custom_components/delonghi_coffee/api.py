"""Synchronous REST client for De'Longhi Coffee Lounge (Gigya + AWS REST).

Designed to run inside Home Assistant executor jobs without storing the
user's password: after the initial `accounts.login`, the client retains only
`session_token` and `session_secret` and mints/rotates 90-day JWTs via
`accounts.getJWT`.
"""

from __future__ import annotations

import threading
import time
from collections.abc import Callable
from typing import Any

import requests

from .const import (
    AWS_REST_SOURCE_HEADER,
    AWS_REST_URL,
    DEFAULT_GIGYA_POOL,
    GIGYA_API_KEYS,
    GIGYA_JWT_REFRESH_MARGIN_SECONDS,
    GIGYA_JWT_TTL_SECONDS,
    GIGYA_URL,
)
from .gigya_auth import (
    GIGYA_UNAUTHORIZED_USER_ERROR_CODE,
    GigyaAuthError,
    build_jwt_app_request,
    build_jwt_request_params,
    build_login_params,
    build_login_params_legacy,
    build_login_query,
    is_credential_error,
    is_session_error,
    is_transient_error,
    jwt_expiry,
    parse_jwt_response,
    parse_login_response,
)
from .redact import get_logger, mask_email, sanitize_text

_LOGGER = get_logger(__name__)

REQUEST_TIMEOUT = 15


class DeLonghiAuthError(Exception):
    """Gigya login or session refresh failed (bad credentials / expired session)."""

    def __init__(self, message: str, *, error_code: int | None = None) -> None:
        super().__init__(message)
        self.error_code = error_code


class DeLonghiApiError(Exception):
    """Transient communication or server error against Gigya or AWS REST."""


def extract_owned_devices(raw: Any) -> list[dict[str, Any]]:
    """Pull validated owned-device records out of the AWS REST /devices response."""
    if not isinstance(raw, dict):
        return []
    devices = raw.get("ownedByMe")
    if not isinstance(devices, list):
        return []
    return [d for d in devices if isinstance(d, dict) and isinstance(d.get("machineName"), str) and d.get("machineName")]


class DeLonghiAPI:
    """Thread-safe Gigya + AWS REST client using passwordless JWT rotation."""

    def __init__(
        self,
        email: str,
        *,
        pool: str = DEFAULT_GIGYA_POOL,
        session_token: str | None = None,
        session_secret: str | None = None,
        jwt: str | None = None,
        on_jwt_updated: Callable[[str], None] | None = None,
    ) -> None:
        self.email = email
        self.pool = pool if pool in GIGYA_API_KEYS else DEFAULT_GIGYA_POOL
        self.session_token = session_token
        self.session_secret = session_secret
        self._jwt = jwt
        self._jwt_fallback_expiry: float = (
            (time.time() + GIGYA_JWT_TTL_SECONDS) if jwt else 0.0
        )
        self._on_jwt_updated = on_jwt_updated
        self._token_lock = threading.Lock()

    @property
    def _api_key(self) -> str:
        return GIGYA_API_KEYS.get(self.pool, GIGYA_API_KEYS[DEFAULT_GIGYA_POOL])

    @property
    def jwt(self) -> str | None:
        return self._jwt

    def set_jwt_callback(self, callback: Callable[[str], None] | None) -> None:
        """Register a callback invoked whenever a fresh JWT is minted."""
        self._on_jwt_updated = callback

    # -- construction ------------------------------------------------------

    @classmethod
    def from_password(
        cls,
        email: str,
        password: str,
        preferred_pool: str = DEFAULT_GIGYA_POOL,
    ) -> DeLonghiAPI:
        """Authenticate once with email + password, probing pools on 403005."""
        session_token, session_secret, id_token, resolved_pool = cls._login_probing_pools(
            email, password, preferred_pool
        )
        api_key = GIGYA_API_KEYS[resolved_pool]
        if not id_token:
            id_token = cls._gigya_get_jwt(
                session_token=session_token,
                api_key=api_key,
                session_secret=session_secret,
            )
        return cls(
            email,
            pool=resolved_pool,
            session_token=session_token,
            session_secret=session_secret,
            jwt=id_token,
        )

    # -- Gigya -------------------------------------------------------------

    @classmethod
    def _login_probing_pools(
        cls,
        email: str,
        password: str,
        preferred_pool: str,
    ) -> tuple[str, str, str | None, str]:
        """Try `accounts.login` across pools (preferred first) on 403005."""
        start_pool = preferred_pool if preferred_pool in GIGYA_API_KEYS else DEFAULT_GIGYA_POOL
        pools_ordered = [start_pool] + [p for p in GIGYA_API_KEYS if p != start_pool]
        last_err: DeLonghiAuthError | None = None

        for pool in pools_ordered:
            try:
                session_token, session_secret, id_token = cls._gigya_login(
                    email, password, GIGYA_API_KEYS[pool]
                )
                if pool != start_pool:
                    _LOGGER.info(
                        "De'Longhi: preferred pool %s returned 403005, succeeded with pool %s",
                        start_pool,
                        pool,
                    )
                return session_token, session_secret, id_token, pool
            except DeLonghiAuthError as err:
                last_err = err
                if err.error_code != GIGYA_UNAUTHORIZED_USER_ERROR_CODE:
                    raise
                _LOGGER.debug("De'Longhi: pool %s -> 403005, probing next pool", pool)

        raise DeLonghiAuthError(
            f"all_pools: every Gigya pool rejected {mask_email(email)}",
            error_code=GIGYA_UNAUTHORIZED_USER_ERROR_CODE,
        ) from last_err

    @classmethod
    def _gigya_login(
        cls,
        email: str,
        password: str,
        api_key: str,
    ) -> tuple[str, str, str | None]:
        """Perform Gigya login: app-aligned first, legacy format fallback."""
        try:
            payload = cls._post_gigya(
                "/accounts.login",
                data=build_login_params(email=email, password=password),
                params=build_login_query(api_key=api_key),
            )
            return parse_login_response(payload)
        except GigyaAuthError as err:
            msg = sanitize_text(err)
            if is_transient_error(err):
                raise DeLonghiApiError(msg) from None
            if is_credential_error(err):
                raise DeLonghiAuthError(msg, error_code=err.error_code) from None
            _LOGGER.debug("De'Longhi: app-aligned login rejected (%s), retrying legacy format", msg)

        try:
            payload = cls._post_gigya(
                "/accounts.login",
                data=build_login_params_legacy(email=email, password=password, api_key=api_key),
            )
            return parse_login_response(payload)
        except GigyaAuthError as err:
            msg = sanitize_text(err)
            if is_credential_error(err):
                raise DeLonghiAuthError(msg, error_code=err.error_code) from None
            raise DeLonghiApiError(msg) from None

    @classmethod
    def _gigya_get_jwt(
        cls,
        *,
        session_token: str,
        api_key: str,
        session_secret: str | None = None,
    ) -> str:
        """Mint a fresh JWT from an existing Gigya session."""
        if session_secret:
            try:
                query, body, headers = build_jwt_app_request(
                    session_token=session_token,
                    session_secret=session_secret,
                    api_key=api_key,
                )
                payload = cls._post_gigya("/accounts.getJWT", data=body, params=query, headers=headers)
                return parse_jwt_response(payload)
            except GigyaAuthError as err:
                msg = sanitize_text(err)
                if is_transient_error(err):
                    raise DeLonghiApiError(msg) from None
                if is_session_error(err):
                    raise DeLonghiAuthError(msg, error_code=err.error_code) from None
                _LOGGER.debug("De'Longhi: app-aligned getJWT rejected (%s), retrying legacy format", msg)

        try:
            payload = cls._post_gigya(
                "/accounts.getJWT",
                data=build_jwt_request_params(session_token=session_token, api_key=api_key),
            )
            return parse_jwt_response(payload)
        except GigyaAuthError as err:
            msg = sanitize_text(err)
            if is_session_error(err):
                raise DeLonghiAuthError(msg, error_code=err.error_code) from None
            raise DeLonghiApiError(msg) from None

    @staticmethod
    def _post_gigya(
        path: str,
        *,
        data: dict[str, str],
        params: dict[str, str] | None = None,
        headers: dict[str, str] | None = None,
    ) -> dict[str, Any]:
        try:
            resp = requests.post(
                f"{GIGYA_URL}{path}",
                data=data,
                params=params,
                headers=headers,
                timeout=REQUEST_TIMEOUT,
                allow_redirects=False,
            )
        except requests.RequestException as err:
            raise DeLonghiApiError(f"Network error calling Gigya {path}: {sanitize_text(err)}") from None
        if 300 <= resp.status_code < 400:
            raise DeLonghiApiError(f"Unexpected redirect from Gigya {path}")
        if resp.status_code in {408, 429} or resp.status_code >= 500:
            raise DeLonghiApiError(f"Gigya {path} failed with HTTP {resp.status_code}")
        try:
            payload = resp.json()
        except ValueError as err:
            raise DeLonghiApiError(f"Invalid Gigya {path} response: {sanitize_text(err)}") from None
        if not isinstance(payload, dict):
            raise DeLonghiApiError(f"Gigya {path} returned unexpected JSON type")
        return payload

    def _is_jwt_valid(self) -> bool:
        if not self._jwt:
            return False
        exp = jwt_expiry(self._jwt)
        deadline = exp if exp is not None else self._jwt_fallback_expiry
        return time.time() + GIGYA_JWT_REFRESH_MARGIN_SECONDS < deadline

    def _refresh_jwt_locked(self) -> str:
        if not self.session_token:
            raise DeLonghiAuthError("No Gigya session token available; reauthentication required")
        new_jwt = self._gigya_get_jwt(
            session_token=self.session_token,
            api_key=self._api_key,
            session_secret=self.session_secret,
        )
        self._jwt = new_jwt
        self._jwt_fallback_expiry = time.time() + GIGYA_JWT_TTL_SECONDS
        if self._on_jwt_updated is not None:
            self._on_jwt_updated(new_jwt)
        return new_jwt

    def get_fresh_token(self, *, force_refresh: bool = False) -> str:
        """Return a valid JWT, rotating via `accounts.getJWT` if missing/expiring/forced."""
        with self._token_lock:
            if not force_refresh and self._is_jwt_valid():
                assert self._jwt is not None
                return self._jwt
            return self._refresh_jwt_locked()

    # -- AWS REST ----------------------------------------------------------

    def get_devices(self) -> dict[str, Any]:
        """Return the raw AWS REST /devices response for this account."""
        token = self.get_fresh_token()
        resp = self._get_devices_raw(token)
        if resp.status_code in {401, 403}:
            token = self.get_fresh_token(force_refresh=True)
            resp = self._get_devices_raw(token)

        if resp.status_code in {401, 403}:
            raise DeLonghiAuthError(f"AWS /devices rejected token (HTTP {resp.status_code})")
        if resp.status_code != 200:
            raise DeLonghiApiError(f"GET /devices returned HTTP {resp.status_code}")
        try:
            payload = resp.json()
        except ValueError as err:
            raise DeLonghiApiError(f"Invalid /devices response: {sanitize_text(err)}") from None
        if not isinstance(payload, dict):
            raise DeLonghiApiError("/devices returned unexpected payload shape")
        return payload

    @staticmethod
    def _get_devices_raw(token: str) -> requests.Response:
        try:
            return requests.get(
                f"{AWS_REST_URL}/devices",
                headers={
                    "Authorization": f"Bearer {token}",
                    "source": AWS_REST_SOURCE_HEADER,
                },
                timeout=REQUEST_TIMEOUT,
                allow_redirects=False,
            )
        except requests.RequestException as err:
            raise DeLonghiApiError(f"Network error fetching devices: {sanitize_text(err)}") from None
