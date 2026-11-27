"""Local /ws/lan2lan client and MachineUI protocol helpers for De'Longhi machines.

Verified live against ECAM47080 (DLAWSAgent 1.0.9 / FWWiFi 1.1.25):
    - TLS WebSocket on port 443 at `/ws/lan2lan` (self-signed cert).
    - Requires `{"Message": "auth", "SerialNo": ..., "AuthToken": <JWT>}`
      (older firmwares expect uppercase `"AUTH"`).
    - Sending WS-level PING frames closes the socket on DLAWSAgent 1.0.9, so
      aiohttp heartbeats are disabled.
    - `MachineUI` requires `"AppId": "MCL"`, `"TurnOnOff"` (`1` = standby/off,
      `2` = power on), integer `"ConnectionId"`, and non-empty string `"RequestId"`.
      Replies arrive as `{"Message": "MachineUIResponse", "Response": "OK", ...}`.
"""

from __future__ import annotations

import asyncio
import ipaddress
import json
import secrets
import ssl
import string
from typing import Any

from .const import COMMAND_APP_ID, TURN_OFF, TURN_ON
from .redact import get_logger, sanitize_text

_LOGGER = get_logger(__name__)

LAN_WS_PORT = 443
LAN_WS_PATH = "/ws/lan2lan"
LAN_AUTH_MESSAGES: tuple[str, ...] = ("auth", "AUTH")
MSG_MACHINE_UI = "MachineUI"
MSG_MACHINE_UI_RESPONSE = "MachineUIResponse"

_VALID_TURN_MODES = frozenset({TURN_OFF, TURN_ON})
_ALNUM = string.ascii_letters + string.digits
_SSL_CTX: ssl.SSLContext | None = None


class LanError(Exception):
    """Base error for local LAN2LAN operations."""


class LanProtocolError(LanError):
    """Raised when a host address or frame violates the LAN2LAN protocol."""


class LanConnectionError(LanError):
    """Raised when establishing or authenticating LAN WS fails before command send."""


class LanAuthRejectedError(LanConnectionError):
    """Raised when the machine rejects the AUTH/auth handshake."""


class LanCommandRejectedError(LanError):
    """Raised when the machine explicitly rejects a MachineUI command."""


class LanUncertainOutcomeError(LanError):
    """Raised when a command was sent over LAN2LAN, but confirmation failed."""


def validate_lan_host(host: str) -> str:
    """Validate and normalize a private/link-local IP literal for LAN2LAN."""
    if not isinstance(host, str):
        raise LanProtocolError("LAN host must be a string")
    if any(ord(ch) < 0x20 for ch in host):
        raise LanProtocolError("LAN host contains control characters")
    cleaned = host.strip()
    if not cleaned:
        raise LanProtocolError("LAN host is empty or invalid")
    if cleaned.startswith("[") and cleaned.endswith("]"):
        cleaned = cleaned[1:-1]
    try:
        addr = ipaddress.ip_address(cleaned)
    except ValueError as err:
        raise LanProtocolError(f"LAN host must be an IP literal: {cleaned!r}") from err

    if addr.is_multicast or addr.is_unspecified or addr.is_loopback:
        raise LanProtocolError(f"Refusing non-device LAN IP: {addr}")
    if not (addr.is_private or addr.is_link_local):
        raise LanProtocolError(f"Refusing non-local IP for LAN2LAN: {addr}")
    return str(addr)


def build_lan_ws_url(host: str, port: int = LAN_WS_PORT) -> str:
    """Build `wss://<host>:<port>/ws/lan2lan`, bracketing IPv6 literals."""
    normalized = validate_lan_host(host)
    addr = ipaddress.ip_address(normalized)
    host_part = f"[{normalized}]" if addr.version == 6 else normalized
    return f"wss://{host_part}:{port}{LAN_WS_PATH}"


def generate_request_id(length: int = 8) -> str:
    """Return a short alphanumeric RequestId compatible with MCL / STM32."""
    return "".join(secrets.choice(_ALNUM) for _ in range(length))


def build_auth_frame(*, serial_number: str, jwt: str, message: str = "auth") -> str:
    """Serialize the `/ws/lan2lan` authentication frame."""
    if message not in LAN_AUTH_MESSAGES:
        raise LanProtocolError(f"Unsupported LAN auth message: {message!r}")
    if not serial_number or not jwt:
        raise LanProtocolError("Serial number and JWT are required for LAN auth")
    return json.dumps(
        {"Message": message, "SerialNo": serial_number, "AuthToken": jwt},
        separators=(",", ":"),
    )


def build_machine_ui_frame(
    *,
    turn_on_off: int,
    request_id: str,
    connection_id: int | None = None,
) -> str:
    """Serialize a `MachineUI` power command for LAN2LAN or AWS IoT MQTT."""
    if turn_on_off not in _VALID_TURN_MODES or isinstance(turn_on_off, bool):
        raise LanProtocolError(f"Invalid TurnOnOff mode: {turn_on_off!r}")
    if not isinstance(request_id, str) or not request_id:
        raise LanProtocolError("RequestId must be a non-empty string")

    body: dict[str, Any] = {
        "AppId": COMMAND_APP_ID,
        "Message": MSG_MACHINE_UI,
        "TurnOnOff": turn_on_off,
        "RequestId": request_id,
    }
    if connection_id is not None:
        if not isinstance(connection_id, int) or isinstance(connection_id, bool):
            raise LanProtocolError(f"Invalid ConnectionId: {connection_id!r}")
        body["ConnectionId"] = connection_id
    return json.dumps(body, separators=(",", ":"))


def parse_lan_message(raw: str | bytes) -> dict[str, Any]:
    """Decode one JSON object frame from `/ws/lan2lan`."""
    try:
        if isinstance(raw, bytes):
            raw = raw.decode("utf-8")
        data = json.loads(raw)
    except (UnicodeDecodeError, TypeError, ValueError, RecursionError) as err:
        raise LanProtocolError(f"Invalid JSON frame from LAN endpoint: {err}") from err
    if not isinstance(data, dict):
        raise LanProtocolError(f"Expected JSON object frame, got {type(data).__name__}")
    return data


def parse_auth_response(payload: dict[str, Any]) -> int:
    """Validate an `auth`/`AUTH` reply and return its integer ConnectionId."""
    response = payload.get("Response")
    if response != "OK":
        reason = payload.get("Reason") or payload.get("Error") or response
        raise LanAuthRejectedError(f"LAN auth rejected: {str(reason)[:120]}")
    conn_id = payload.get("ConnectionId")
    if not isinstance(conn_id, int) or isinstance(conn_id, bool):
        raise LanProtocolError("LAN auth OK response missing numeric ConnectionId")
    return conn_id


def parse_machine_ui_response(
    payload: dict[str, Any],
    *,
    expected_request_id: str,
    expected_turn_on_off: int | None = None,
) -> bool:
    """Inspect one frame for matching MachineUIResponse.

    Returns:
        True when the matching `MachineUIResponse` reports `Response == "OK"`.
        False when the frame is unrelated (different Message or RequestId).

    Raises:
        LanCommandRejectedError: When the matching reply indicates failure.
    """
    if payload.get("Message") != MSG_MACHINE_UI_RESPONSE:
        return False
    if str(payload.get("RequestId", "")) != expected_request_id:
        return False
    if expected_turn_on_off is not None and payload.get("TurnOnOff") not in (None, expected_turn_on_off):
        return False
    if payload.get("Response") != "OK":
        reason = payload.get("ErrorDescription") or payload.get("Reason") or payload.get("Response")
        raise LanCommandRejectedError(f"Machine rejected power command: {str(reason)[:120]}")
    return True


def _build_trust_all_ssl_context() -> ssl.SSLContext:
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    ctx.check_hostname = False
    ctx.verify_mode = ssl.CERT_NONE
    return ctx


async def _get_ssl_context() -> ssl.SSLContext:
    global _SSL_CTX
    if _SSL_CTX is None:
        _SSL_CTX = await asyncio.to_thread(_build_trust_all_ssl_context)
    return _SSL_CTX


def _auth_order(preferred_auth: str | None) -> tuple[str, ...]:
    if preferred_auth in LAN_AUTH_MESSAGES:
        other = [m for m in LAN_AUTH_MESSAGES if m != preferred_auth]
        return (preferred_auth, *other)
    return LAN_AUTH_MESSAGES


async def async_send_lan_machine_ui(
    session: Any,
    *,
    host: str,
    serial_number: str,
    jwt: str,
    turn_on_off: int,
    request_id: str,
    preferred_auth: str | None = None,
    timeout: float = 8.0,
) -> str:
    """Authenticate over `/ws/lan2lan`, send one MachineUI frame, await OK reply.

    Never sends WebSocket PING frames (`heartbeat=None`) and never retries a
    command after dispatch. Returns the `auth`/`AUTH` spelling that succeeded.
    """
    import aiohttp

    url = build_lan_ws_url(host)
    ssl_ctx = await _get_ssl_context()
    last_auth_err: LanAuthRejectedError | None = None

    for auth_msg in _auth_order(preferred_auth):
        ws = None
        try:
            ws = await asyncio.wait_for(
                session.ws_connect(
                    url,
                    ssl=ssl_ctx,
                    heartbeat=None,
                    timeout=aiohttp.ClientWSTimeout(ws_close=5.0),
                ),
                timeout=timeout,
            )
            await ws.send_str(build_auth_frame(serial_number=serial_number, jwt=jwt, message=auth_msg))
            auth_raw = await asyncio.wait_for(ws.receive(), timeout=timeout)
            if auth_raw.type not in (aiohttp.WSMsgType.TEXT, aiohttp.WSMsgType.BINARY):
                raise LanConnectionError(f"Unexpected LAN auth WS frame type: {auth_raw.type!r}")
            auth_payload = parse_lan_message(auth_raw.data)
            conn_id = parse_auth_response(auth_payload)

            cmd_frame = build_machine_ui_frame(
                turn_on_off=turn_on_off,
                request_id=request_id,
                connection_id=conn_id,
            )
            await ws.send_str(cmd_frame)

            # Command is now on the wire: any subsequent transport failure
            # must be treated as an uncertain physical outcome (never retry).
            try:
                loop = asyncio.get_running_loop()
                deadline = loop.time() + timeout
                while True:
                    remaining = deadline - loop.time()
                    if remaining <= 0:
                        raise LanUncertainOutcomeError(
                            "LAN power command sent, but MachineUIResponse timed out; check appliance before retrying."
                        )
                    msg = await asyncio.wait_for(ws.receive(), timeout=remaining)
                    if msg.type in (aiohttp.WSMsgType.CLOSE, aiohttp.WSMsgType.CLOSED, aiohttp.WSMsgType.CLOSING):
                        raise LanUncertainOutcomeError(
                            "LAN connection closed after sending power command; check appliance before retrying."
                        )
                    if msg.type not in (aiohttp.WSMsgType.TEXT, aiohttp.WSMsgType.BINARY):
                        continue
                    try:
                        reply = parse_lan_message(msg.data)
                    except LanProtocolError as err:
                        _LOGGER.debug("Ignoring malformed LAN frame while awaiting reply: %s", err)
                        continue
                    if parse_machine_ui_response(
                        reply,
                        expected_request_id=request_id,
                        expected_turn_on_off=turn_on_off,
                    ):
                        return auth_msg
            except (aiohttp.ClientError, TimeoutError, OSError) as err:
                raise LanUncertainOutcomeError(
                    sanitize_text(f"LAN reply failed after sending power command: {err}")
                ) from None

        except LanAuthRejectedError as err:
            last_auth_err = err
            continue
        except (LanProtocolError, LanConnectionError, LanCommandRejectedError, LanUncertainOutcomeError):
            raise
        except (aiohttp.ClientError, TimeoutError, OSError) as err:
            raise LanConnectionError(sanitize_text(f"LAN WebSocket connection failed: {err}")) from None
        finally:
            if ws is not None:
                try:
                    await ws.close()
                except Exception:  # noqa: BLE001
                    pass

    assert last_auth_err is not None
    raise last_auth_err
