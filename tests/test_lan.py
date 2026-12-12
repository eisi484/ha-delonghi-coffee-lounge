"""Tests for LAN2LAN protocol framing, validation, and MachineUI control."""

from __future__ import annotations

import asyncio
from enum import IntEnum
import json
import sys
import types
import unittest
from unittest.mock import patch

from _loader import load_module

const = load_module("const")
load_module("redact")
lan = load_module("lan")


class _FakeWSMsgType(IntEnum):
    TEXT = 1
    BINARY = 2
    CLOSE = 8
    CLOSED = 257
    CLOSING = 258


class _FakeMsg:
    def __init__(self, msg_type: _FakeWSMsgType, data: str | bytes = "") -> None:
        self.type = msg_type
        self.data = data


class _FakeWS:
    def __init__(self, incoming: list[_FakeMsg], *, raise_on_recv: Exception | None = None) -> None:
        self._incoming = list(incoming)
        self._raise_on_recv = raise_on_recv
        self.sent: list[str] = []
        self.closed = False

    async def send_str(self, data: str) -> None:
        self.sent.append(data)

    async def receive(self) -> _FakeMsg:
        if self._incoming:
            return self._incoming.pop(0)
        if self._raise_on_recv is not None:
            raise self._raise_on_recv
        return _FakeMsg(_FakeWSMsgType.CLOSED)

    async def close(self) -> None:
        self.closed = True


class _FakeSession:
    def __init__(self, sockets: list[_FakeWS]) -> None:
        self._sockets = list(sockets)
        self.connect_calls: list[dict] = []

    async def ws_connect(self, url: str, **kwargs) -> _FakeWS:
        self.connect_calls.append({"url": url, **kwargs})
        return self._sockets.pop(0)


def _fake_aiohttp_module() -> types.ModuleType:
    mod = types.ModuleType("aiohttp")
    mod.WSMsgType = _FakeWSMsgType

    class ClientError(Exception):
        pass

    class ClientWSTimeout:
        def __init__(self, ws_close: float = 10.0) -> None:
            self.ws_close = ws_close

    mod.ClientError = ClientError
    mod.ClientWSTimeout = ClientWSTimeout
    return mod


class TestLanProtocol(unittest.TestCase):
    def test_validate_lan_host_allows_private_ips(self) -> None:
        self.assertEqual(lan.validate_lan_host(" 192.168.178.91 "), "192.168.178.91")
        self.assertEqual(lan.validate_lan_host("10.0.0.12"), "10.0.0.12")
        self.assertEqual(lan.validate_lan_host("[fd00::1]"), "fd00::1")
        self.assertEqual(lan.build_lan_ws_url("fd00::1"), "wss://[fd00::1]:443/ws/lan2lan")

    def test_validate_lan_host_rejects_public_loopback_and_hostnames(self) -> None:
        for bad in ("", "coffee.local", "8.8.8.8", "127.0.0.1", "224.0.0.1", "192.168.1.1\n"):
            with self.assertRaises(lan.LanProtocolError):
                lan.validate_lan_host(bad)

    def test_build_machine_ui_frame_lan_and_cloud(self) -> None:
        lan_body = json.loads(
            lan.build_machine_ui_frame(
                turn_on_off=const.TURN_OFF,
                request_id="off01",
                connection_id=3,
            )
        )
        self.assertEqual(
            lan_body,
            {
                "AppId": "MCL",
                "Message": "MachineUI",
                "TurnOnOff": 1,
                "RequestId": "off01",
                "ConnectionId": 3,
            },
        )

        cloud_body = json.loads(
            lan.build_machine_ui_frame(
                turn_on_off=const.TURN_ON,
                request_id="on001",
            )
        )
        self.assertEqual(
            cloud_body,
            {
                "AppId": "MCL",
                "Message": "MachineUI",
                "TurnOnOff": 2,
                "RequestId": "on001",
            },
        )

    def test_build_machine_ui_frame_rejects_invalid_inputs(self) -> None:
        for bad_mode in (0, 3, True, "2"):
            with self.assertRaises(lan.LanProtocolError):
                lan.build_machine_ui_frame(turn_on_off=bad_mode, request_id="abc")  # type: ignore[arg-type]
        for bad_id in ("", 123, None):
            with self.assertRaises(lan.LanProtocolError):
                lan.build_machine_ui_frame(turn_on_off=const.TURN_ON, request_id=bad_id)  # type: ignore[arg-type]

    def test_parse_auth_and_machine_ui_responses(self) -> None:
        self.assertEqual(lan.parse_auth_response({"Message": "auth", "Response": "OK", "ConnectionId": 2}), 2)
        with self.assertRaises(lan.LanAuthRejectedError):
            lan.parse_auth_response({"Message": "AUTH", "Response": "UNAUTHORIZED"})
        with self.assertRaises(lan.LanProtocolError):
            lan.parse_auth_response({"Message": "auth", "Response": "OK"})

        self.assertFalse(lan.parse_machine_ui_response({"Message": "Other"}, expected_request_id="on001"))
        self.assertFalse(
            lan.parse_machine_ui_response(
                {"Message": "MachineUIResponse", "RequestId": "other", "Response": "OK"},
                expected_request_id="on001",
            )
        )
        self.assertTrue(
            lan.parse_machine_ui_response(
                {"Message": "MachineUIResponse", "RequestId": "on001", "TurnOnOff": 2, "Response": "OK"},
                expected_request_id="on001",
                expected_turn_on_off=2,
            )
        )
        with self.assertRaises(lan.LanCommandRejectedError):
            lan.parse_machine_ui_response(
                {"Message": "MachineUIResponse", "RequestId": "on001", "Response": "KO", "ErrorDescription": "Busy"},
                expected_request_id="on001",
            )

    def test_async_send_lan_machine_ui_auth_fallback_and_uncertain_outcome(self) -> None:
        fake_aiohttp = _fake_aiohttp_module()

        async def _scenario_fallback() -> None:
            ws_reject_lower = _FakeWS(
                [_FakeMsg(_FakeWSMsgType.TEXT, json.dumps({"Message": "auth", "Response": "UNAUTHORIZED"}))]
            )
            ws_accept_upper = _FakeWS(
                [
                    _FakeMsg(_FakeWSMsgType.TEXT, json.dumps({"Message": "AUTH", "Response": "OK", "ConnectionId": 4})),
                    _FakeMsg(_FakeWSMsgType.TEXT, json.dumps({"Message": "Notice"})),
                    _FakeMsg(
                        _FakeWSMsgType.TEXT,
                        json.dumps({"Message": "MachineUIResponse", "RequestId": "req1", "TurnOnOff": 2, "Response": "OK"}),
                    ),
                ]
            )
            session = _FakeSession([ws_reject_lower, ws_accept_upper])
            used_auth = await lan.async_send_lan_machine_ui(
                session,
                host="192.168.178.91",
                serial_number="250242ZZ26060850307",
                jwt="jwt-token",
                turn_on_off=const.TURN_ON,
                request_id="req1",
            )
            self.assertEqual(used_auth, "AUTH")
            self.assertIsNone(session.connect_calls[0]["heartbeat"])
            self.assertEqual(json.loads(ws_reject_lower.sent[0])["Message"], "auth")
            self.assertEqual(json.loads(ws_accept_upper.sent[0])["Message"], "AUTH")
            self.assertEqual(json.loads(ws_accept_upper.sent[1])["ConnectionId"], 4)
            self.assertTrue(ws_reject_lower.closed and ws_accept_upper.closed)

        async def _scenario_uncertain_post_send() -> None:
            ws = _FakeWS(
                [
                    _FakeMsg(_FakeWSMsgType.TEXT, json.dumps({"Message": "auth", "Response": "OK", "ConnectionId": 1})),
                    _FakeMsg(_FakeWSMsgType.CLOSE),
                ]
            )
            session = _FakeSession([ws])
            with self.assertRaises(lan.LanUncertainOutcomeError):
                await lan.async_send_lan_machine_ui(
                    session,
                    host="192.168.178.91",
                    serial_number="250242ZZ26060850307",
                    jwt="jwt-token",
                    turn_on_off=const.TURN_OFF,
                    request_id="off01",
                )

        with patch.dict(sys.modules, {"aiohttp": fake_aiohttp}):
            asyncio.run(_scenario_fallback())
            asyncio.run(_scenario_uncertain_post_send())

    def test_build_and_parse_beverage_request_and_status_service(self) -> None:
        lan_frame = json.loads(
            lan.build_beverage_request_frame(
                recipe_id=1,
                request_id="esp01",
                beverage_parameters={"Water": 40, "Aroma": 4},
                connection_id=1,
            )
        )
        self.assertEqual(
            lan_frame,
            {
                "AppId": "MCL",
                "Message": "BeverageRequest",
                "RequestId": "esp01",
                "RecipeId": 1,
                "BeverageId": 1,
                "ProfileId": 1,
                "Custom": False,
                "Save": False,
                "StopStep": 0,
                "StopBrew": False,
                "beverageParameters": {"Water": 40, "Aroma": 4},
                "ConnectionId": 1,
            },
        )
        cloud_stop = json.loads(
            lan.build_beverage_request_frame(
                recipe_id=1,
                request_id="stop1",
                stop_brew=True,
                beverage_parameters={},
            )
        )
        self.assertNotIn("ConnectionId", cloud_stop)
        self.assertTrue(cloud_stop["StopBrew"])

        with self.assertRaises(lan.LanProtocolError):
            lan.build_beverage_request_frame(recipe_id=-1, request_id="bad")
        with self.assertRaises(lan.LanProtocolError):
            lan.build_beverage_request_frame(recipe_id=1, request_id="bad", beverage_parameters={"Water": True})  # type: ignore[dict-item]

        self.assertTrue(
            lan.parse_beverage_request_response(
                {"Message": "BeverageRequestResponse", "RequestId": "esp01", "Response": "OK"},
                expected_request_id="esp01",
            )
        )
        self.assertFalse(
            lan.parse_beverage_request_response(
                {"Message": "BeverageRequestResponse", "RequestId": "other", "Response": "OK"},
                expected_request_id="esp01",
            )
        )
        with self.assertRaises(lan.LanCommandRejectedError):
            lan.parse_beverage_request_response(
                {"Message": "BeverageRequestResponse", "RequestId": "stop1", "Response": "KO", "ErrorDescription": "generic alarm"},
                expected_request_id="stop1",
            )

        status = lan.parse_status_service(
            {"Message": "StatusService", "Response": json.dumps({"Status": "Busy", "StepDescr": "Grinding"})}
        )
        self.assertEqual(status, {"Status": "Busy", "StepDescr": "Grinding"})
        self.assertIsNone(lan.parse_status_service({"Message": "StatusService", "Response": "{bad-json"}))
        self.assertIsNone(lan.parse_status_service({"Message": "Other", "Response": "{}"}))

    def test_async_send_lan_beverage_request_forwards_status_service(self) -> None:
        fake_aiohttp = _fake_aiohttp_module()
        received_statuses: list[dict] = []

        async def _scenario() -> None:
            ws = _FakeWS(
                [
                    _FakeMsg(_FakeWSMsgType.TEXT, json.dumps({"Message": "auth", "Response": "OK", "ConnectionId": 2})),
                    _FakeMsg(
                        _FakeWSMsgType.TEXT,
                        json.dumps({"Message": "StatusService", "Response": json.dumps({"Status": "Busy", "StepDescr": "Grinding"})}),
                    ),
                    _FakeMsg(
                        _FakeWSMsgType.TEXT,
                        json.dumps({"Message": "BeverageRequestResponse", "RequestId": "esp02", "Response": "OK"}),
                    ),
                ]
            )
            session = _FakeSession([ws])
            used_auth = await lan.async_send_lan_beverage_request(
                session,
                host="192.168.1.50",
                serial_number="000000ZZ00000000001",
                jwt="jwt-token",
                recipe_id=1,
                request_id="esp02",
                beverage_parameters={"Water": 40, "Aroma": 4},
                on_status=received_statuses.append,
            )
            self.assertEqual(used_auth, "auth")
            self.assertEqual(received_statuses, [{"Status": "Busy", "StepDescr": "Grinding"}])
            self.assertTrue(ws.closed)

        with patch.dict(sys.modules, {"aiohttp": fake_aiohttp}):
            asyncio.run(_scenario())

    def test_persistent_lan2lan_client_streams_status_and_handles_commands(self) -> None:
        fake_aiohttp = _fake_aiohttp_module()

        class _StreamingWS:
            def __init__(self) -> None:
                self.queue: asyncio.Queue[_FakeMsg] = asyncio.Queue()
                self.sent: list[str] = []
                self.closed = False

            async def send_str(self, data: str) -> None:
                self.sent.append(data)

            async def receive(self) -> _FakeMsg:
                return await self.queue.get()

            async def close(self) -> None:
                self.closed = True

        async def _scenario() -> None:
            ws = _StreamingWS()
            ws.queue.put_nowait(
                _FakeMsg(_FakeWSMsgType.TEXT, json.dumps({"Message": "auth", "Response": "OK", "ConnectionId": 9}))
            )
            session = _FakeSession([ws])  # type: ignore[list-item]
            statuses: list[dict] = []

            async def _token(_force: bool) -> str:
                return "jwt-token"

            client = lan.Lan2LanClient(
                lambda: session,
                serial_number="000000ZZ00000000001",
                token_getter=_token,
                on_status=statuses.append,
            )

            # Not connected yet -> returns False cleanly for fallback
            self.assertFalse(
                await client.async_send_command(
                    request_id="early",
                    frame_builder=lambda cid: lan.build_machine_ui_frame(turn_on_off=2, request_id="early", connection_id=cid),
                    response_matcher=lambda r: lan.parse_machine_ui_response(r, expected_request_id="early"),
                )
            )

            client.update_host("192.168.1.50")
            for _ in range(20):
                if client.is_connected:
                    break
                await asyncio.sleep(0.01)
            self.assertTrue(client.is_connected)

            # Send command on persistent WS and push StatusService after response too
            async def _push_replies() -> None:
                while len(ws.sent) < 2:
                    await asyncio.sleep(0.005)
                ws.queue.put_nowait(
                    _FakeMsg(
                        _FakeWSMsgType.TEXT,
                        json.dumps({"Message": "StatusService", "Response": json.dumps({"Status": "Busy", "StepDescr": "Grinding"})}),
                    )
                )
                ws.queue.put_nowait(
                    _FakeMsg(
                        _FakeWSMsgType.TEXT,
                        json.dumps({"Message": "BeverageRequestResponse", "RequestId": "brew9", "Response": "OK"}),
                    )
                )

            pusher = asyncio.create_task(_push_replies())
            ok = await client.async_send_command(
                request_id="brew9",
                frame_builder=lambda cid: lan.build_beverage_request_frame(recipe_id=1, request_id="brew9", connection_id=cid),
                response_matcher=lambda r: lan.parse_beverage_request_response(r, expected_request_id="brew9"),
            )
            await pusher
            self.assertTrue(ok)
            self.assertEqual(json.loads(ws.sent[1])["ConnectionId"], 9)

            # Post-command StatusService continues streaming without reconnecting
            ws.queue.put_nowait(
                _FakeMsg(
                    _FakeWSMsgType.TEXT,
                    json.dumps({"Message": "StatusService", "Response": json.dumps({"Status": "Idle", "StepDescr": "Unknown"})}),
                )
            )
            for _ in range(20):
                if len(statuses) >= 2:
                    break
                await asyncio.sleep(0.01)
            self.assertEqual(
                statuses,
                [
                    {"Status": "Busy", "StepDescr": "Grinding"},
                    {"Status": "Idle", "StepDescr": "Unknown"},
                ],
            )

            # Socket close during in-flight command raises LanUncertainOutcomeError
            async def _drop_ws() -> None:
                while len(ws.sent) < 3:
                    await asyncio.sleep(0.005)
                ws.queue.put_nowait(_FakeMsg(_FakeWSMsgType.CLOSE))

            dropper = asyncio.create_task(_drop_ws())
            with self.assertRaises(lan.LanUncertainOutcomeError):
                await client.async_send_command(
                    request_id="drop1",
                    frame_builder=lambda cid: lan.build_machine_ui_frame(turn_on_off=1, request_id="drop1", connection_id=cid),
                    response_matcher=lambda r: lan.parse_machine_ui_response(r, expected_request_id="drop1"),
                )
            await dropper

            await client.async_stop()
            self.assertTrue(ws.closed)

        with patch.dict(sys.modules, {"aiohttp": fake_aiohttp}):
            asyncio.run(_scenario())

    def test_persistent_lan2lan_loop_survives_token_getter_errors_with_backoff(self) -> None:
        fake_aiohttp = _fake_aiohttp_module()

        class _StreamingWS:
            def __init__(self) -> None:
                self.queue: asyncio.Queue[_FakeMsg] = asyncio.Queue()
                self.sent: list[str] = []
                self.closed = False

            async def send_str(self, data: str) -> None:
                self.sent.append(data)

            async def receive(self) -> _FakeMsg:
                return await self.queue.get()

            async def close(self) -> None:
                self.closed = True

        attempts = 0
        sleeps: list[float] = []
        connected_event = asyncio.Event()

        async def _token_getter(_force: bool) -> str:
            nonlocal attempts
            attempts += 1
            if attempts == 1:
                raise RuntimeError("transient auth/api failure")
            if attempts == 2:
                raise ValueError("another failure")
            return "jwt-ok"

        orig_sleep = asyncio.sleep

        async def _fake_sleep(delay: float) -> None:
            sleeps.append(delay)
            await orig_sleep(0)

        async def _scenario() -> None:
            ws = _StreamingWS()
            ws.queue.put_nowait(
                _FakeMsg(_FakeWSMsgType.TEXT, json.dumps({"Message": "auth", "Response": "OK", "ConnectionId": 9}))
            )
            session = _FakeSession([ws])  # type: ignore[list-item]
            client = lan.Lan2LanClient(
                lambda: session,
                serial_number="SN1",
                token_getter=_token_getter,
                on_status=lambda _s: None,
            )
            orig_open = lan._open_and_authenticate_ws

            async def _wrapped_open(*args, **kwargs):
                res = await orig_open(*args, **kwargs)
                connected_event.set()
                return res

            with patch.object(lan, "_open_and_authenticate_ws", side_effect=_wrapped_open), patch.object(
                lan.asyncio, "sleep", side_effect=_fake_sleep
            ):
                client.update_host("192.168.1.50")
                await asyncio.wait_for(connected_event.wait(), timeout=1.0)
                await client.async_stop()

            self.assertEqual(attempts, 3)
            self.assertEqual(sleeps, [client._RECONNECT_INITIAL, client._RECONNECT_INITIAL * 2])

        with patch.dict(sys.modules, {"aiohttp": fake_aiohttp}):
            asyncio.run(_scenario())

    def test_persistent_lan2lan_false_response_matcher_raises_uncertain_outcome(self) -> None:
        fake_aiohttp = _fake_aiohttp_module()

        class _StreamingWS:
            def __init__(self) -> None:
                self.queue: asyncio.Queue[_FakeMsg] = asyncio.Queue()
                self.sent: list[str] = []
                self.closed = False

            async def send_str(self, data: str) -> None:
                self.sent.append(data)

            async def receive(self) -> _FakeMsg:
                return await self.queue.get()

            async def close(self) -> None:
                self.closed = True

        async def _scenario() -> None:
            ws = _StreamingWS()
            ws.queue.put_nowait(
                _FakeMsg(_FakeWSMsgType.TEXT, json.dumps({"Message": "auth", "Response": "OK", "ConnectionId": 4}))
            )
            session = _FakeSession([ws])  # type: ignore[list-item]

            async def _token(_force: bool) -> str:
                return "jwt"

            client = lan.Lan2LanClient(
                lambda: session,
                serial_number="SN1",
                token_getter=_token,
                on_status=lambda _s: None,
            )
            client.update_host("192.168.1.50")
            for _ in range(20):
                if client.is_connected:
                    break
                await asyncio.sleep(0.01)
            self.assertTrue(client.is_connected)

            async def _push_false_match() -> None:
                while len(ws.sent) < 2:
                    await asyncio.sleep(0.005)
                ws.queue.put_nowait(
                    _FakeMsg(
                        _FakeWSMsgType.TEXT,
                        json.dumps({"Message": "MachineUIResponse", "RequestId": "req-mismatch", "Response": "OK"}),
                    )
                )

            pusher = asyncio.create_task(_push_false_match())
            with self.assertRaises(lan.LanUncertainOutcomeError):
                await client.async_send_command(
                    request_id="req-mismatch",
                    frame_builder=lambda cid: lan.build_machine_ui_frame(
                        turn_on_off=2, request_id="req-mismatch", connection_id=cid
                    ),
                    response_matcher=lambda _r: False,
                )
            await pusher
            await client.async_stop()

        with patch.dict(sys.modules, {"aiohttp": fake_aiohttp}):
            asyncio.run(_scenario())

    def test_persistent_lan2lan_wait_connected_avoids_duplicate_connect(self) -> None:
        fake_aiohttp = _fake_aiohttp_module()

        class _StreamingWS:
            def __init__(self) -> None:
                self.queue: asyncio.Queue[_FakeMsg] = asyncio.Queue()
                self.sent: list[str] = []
                self.closed = False

            async def send_str(self, data: str) -> None:
                self.sent.append(data)

            async def receive(self) -> _FakeMsg:
                return await self.queue.get()

            async def close(self) -> None:
                self.closed = True

        async def _scenario() -> None:
            ws = _StreamingWS()
            ws.queue.put_nowait(
                _FakeMsg(_FakeWSMsgType.TEXT, json.dumps({"Message": "auth", "Response": "OK", "ConnectionId": 11}))
            )
            session = _FakeSession([ws])  # type: ignore[list-item]

            async def _slow_token(_force: bool) -> str:
                await asyncio.sleep(0.03)
                return "jwt"

            client = lan.Lan2LanClient(
                lambda: session,
                serial_number="SN1",
                token_getter=_slow_token,
                on_status=lambda _s: None,
            )
            self.assertFalse(await client.async_wait_connected(timeout=0.05))

            client.update_host("192.168.1.50")
            self.assertFalse(client.is_connected)
            self.assertTrue(await client.async_wait_connected(timeout=1.0))
            self.assertTrue(client.is_connected)
            await client.async_stop()

        with patch.dict(sys.modules, {"aiohttp": fake_aiohttp}):
            asyncio.run(_scenario())

    def test_persistent_lan2lan_wait_connected_returns_false_immediately_during_backoff(self) -> None:
        fake_aiohttp = _fake_aiohttp_module()
        backoff_entered = asyncio.Event()
        release_backoff = asyncio.Event()

        async def _fake_sleep(_delay: float) -> None:
            backoff_entered.set()
            await release_backoff.wait()

        async def _failing_token(_force: bool) -> str:
            raise RuntimeError("transient token error")

        async def _scenario() -> None:
            client = lan.Lan2LanClient(
                lambda: _FakeSession([]),
                serial_number="SN1",
                token_getter=_failing_token,
                on_status=lambda _s: None,
            )
            client.update_host("192.168.1.50")
            await backoff_entered.wait()

            # During backoff sleep, async_wait_connected must return False immediately without waiting
            start = asyncio.get_running_loop().time()
            self.assertFalse(await client.async_wait_connected(timeout=3.0))
            elapsed = asyncio.get_running_loop().time() - start
            self.assertLess(elapsed, 0.2)

            release_backoff.set()
            await client.async_stop()

        with (
            patch.dict(sys.modules, {"aiohttp": fake_aiohttp}),
            patch.object(lan.asyncio, "sleep", side_effect=_fake_sleep),
        ):
            asyncio.run(_scenario())

    def test_tofu_cert_pinning_saves_on_first_auth_and_blocks_mismatch_before_sending_jwt(self) -> None:
        import hashlib

        cert_a = b"fake-der-certificate-A"
        cert_b = b"fake-der-certificate-B"
        fp_a = hashlib.sha256(cert_a).hexdigest()

        class _FakeSSLObj:
            def __init__(self, der: bytes) -> None:
                self._der = der

            def getpeercert(self, binary_form: bool = False):
                return self._der if binary_form else {}

        class _CertWS(_FakeWS):
            def __init__(self, messages, der: bytes) -> None:
                super().__init__(messages)
                self._ssl = _FakeSSLObj(der)

            def get_extra_info(self, name: str):
                if name == "ssl_object":
                    return self._ssl
                return None

        fake_aiohttp = _fake_aiohttp_module()

        async def _scenario() -> None:
            # 1) First connect without pinned fingerprint -> records fp_a after auth succeeds
            ws1 = _CertWS(
                [
                    _FakeMsg(_FakeWSMsgType.TEXT, json.dumps({"Message": "auth", "Response": "OK", "ConnectionId": 1})),
                    _FakeMsg(_FakeWSMsgType.TEXT, json.dumps({"Message": "MachineUIResponse", "RequestId": "r1", "Response": "OK"})),
                ],
                cert_a,
            )
            recorded: list[str] = []
            await lan.async_send_lan_machine_ui(
                _FakeSession([ws1]),
                host="192.168.1.50",
                serial_number="SN1",
                jwt="secret-jwt",
                turn_on_off=2,
                request_id="r1",
                on_cert_fingerprint=recorded.append,
            )
            self.assertEqual(recorded, [fp_a])
            self.assertEqual(len(ws1.sent), 2)

            # 2) Matching pinned fingerprint -> succeeds
            ws2 = _CertWS(
                [
                    _FakeMsg(_FakeWSMsgType.TEXT, json.dumps({"Message": "auth", "Response": "OK", "ConnectionId": 2})),
                    _FakeMsg(_FakeWSMsgType.TEXT, json.dumps({"Message": "MachineUIResponse", "RequestId": "r2", "Response": "OK"})),
                ],
                cert_a,
            )
            await lan.async_send_lan_machine_ui(
                _FakeSession([ws2]),
                host="192.168.1.50",
                serial_number="SN1",
                jwt="secret-jwt",
                turn_on_off=1,
                request_id="r2",
                expected_cert_sha256=fp_a,
            )
            self.assertEqual(len(ws2.sent), 2)

            # 3) Mismatched cert -> closes WS, sends NOTHING (no JWT leak), raises LanCertMismatchError
            ws3 = _CertWS([], cert_b)
            mismatches: list[str | None] = []
            with self.assertRaises(lan.LanCertMismatchError):
                await lan.async_send_lan_machine_ui(
                    _FakeSession([ws3]),
                    host="192.168.1.50",
                    serial_number="SN1",
                    jwt="secret-jwt",
                    turn_on_off=2,
                    request_id="r3",
                    expected_cert_sha256=fp_a,
                    on_cert_mismatch=mismatches.append,
                )
            self.assertEqual(ws3.sent, [])
            self.assertTrue(ws3.closed)
            self.assertEqual(len(mismatches), 1)
            self.assertEqual(mismatches[0], hashlib.sha256(cert_b).hexdigest())

        with patch.dict(sys.modules, {"aiohttp": fake_aiohttp}):
            asyncio.run(_scenario())
