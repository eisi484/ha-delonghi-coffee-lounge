"""Tests for DeLonghiAPI pool probing, passwordless JWT rotation, and /devices."""

from __future__ import annotations

import base64
import json
import time
import unittest
from unittest.mock import patch

from _loader import load_module

const = load_module("const")
load_module("redact")
load_module("gigya_auth")
api_mod = load_module("api")


def _jwt_with_exp(exp: int) -> str:
    header = base64.urlsafe_b64encode(b'{"alg":"RS256"}').rstrip(b"=").decode()
    payload = base64.urlsafe_b64encode(json.dumps({"exp": exp}).encode()).rstrip(b"=").decode()
    return f"{header}.{payload}.sig"


class _FakeResp:
    def __init__(self, status_code: int, payload: object) -> None:
        self.status_code = status_code
        self._payload = payload

    def json(self) -> object:
        return self._payload


class TestDeLonghiApi(unittest.TestCase):
    def test_from_password_probes_next_pool_on_403005(self) -> None:
        calls: list[dict] = []

        def fake_post(url, data=None, params=None, headers=None, timeout=None, allow_redirects=False):
            calls.append({"url": url, "params": params, "data": data})
            if params and params.get("apiKey") == const.GIGYA_API_KEYS["EU"]:
                return _FakeResp(200, {"errorCode": 403005, "errorMessage": "Unauthorized user"})
            return _FakeResp(
                200,
                {
                    "errorCode": 0,
                    "sessionInfo": {"sessionToken": "tok_us", "sessionSecret": "sec_us"},
                    "id_token": _jwt_with_exp(int(time.time()) + 3600),
                },
            )

        with patch.object(api_mod.requests, "post", side_effect=fake_post):
            client = api_mod.DeLonghiAPI.from_password("user@example.com", "pw")

        self.assertEqual(client.pool, "EU_US")
        self.assertEqual(client.session_token, "tok_us")
        self.assertEqual(client.session_secret, "sec_us")
        self.assertEqual(len(calls), 2)

    def test_from_password_short_circuits_on_wrong_password(self) -> None:
        calls = 0

        def fake_post(*args, **kwargs):
            nonlocal calls
            calls += 1
            return _FakeResp(200, {"errorCode": 403042, "errorMessage": "Invalid LoginID or Password"})

        with patch.object(api_mod.requests, "post", side_effect=fake_post):
            with self.assertRaises(api_mod.DeLonghiAuthError):
                api_mod.DeLonghiAPI.from_password("user@example.com", "wrong")

        self.assertEqual(calls, 1)

    def test_get_fresh_token_rotates_via_get_jwt_and_triggers_callback(self) -> None:
        stale_jwt = _jwt_with_exp(int(time.time()) - 10)
        fresh_jwt = _jwt_with_exp(int(time.time()) + 7200)
        seen_updates: list[str] = []

        client = api_mod.DeLonghiAPI(
            "user@example.com",
            pool="EU",
            session_token="st_1",
            session_secret="ss_1",
            jwt=stale_jwt,
            on_jwt_updated=seen_updates.append,
        )

        def fake_post(url, data=None, params=None, headers=None, timeout=None, allow_redirects=False):
            self.assertTrue(url.endswith("/accounts.getJWT"))
            self.assertEqual(params["secret"], "ss_1")
            self.assertEqual(headers["Authorization"], "Bearer st_1")
            return _FakeResp(200, {"errorCode": 0, "id_token": fresh_jwt})

        with patch.object(api_mod.requests, "post", side_effect=fake_post):
            token = client.get_fresh_token()

        self.assertEqual(token, fresh_jwt)
        self.assertEqual(seen_updates, [fresh_jwt])

    def test_get_devices_sends_source_header_and_retries_401(self) -> None:
        old_jwt = _jwt_with_exp(int(time.time()) + 3600)
        new_jwt = _jwt_with_exp(int(time.time()) + 7200)
        client = api_mod.DeLonghiAPI(
            "user@example.com",
            pool="EU",
            session_token="st_1",
            session_secret="ss_1",
            jwt=old_jwt,
        )
        get_headers: list[dict] = []

        def fake_get(url, headers=None, timeout=None, allow_redirects=False):
            get_headers.append(headers)
            if len(get_headers) == 1:
                return _FakeResp(401, {"message": "Unauthorized"})
            return _FakeResp(200, {"ownedByMe": [{"machineName": "thing1", "machineModel": "ECAM47080"}]})

        def fake_post(*args, **kwargs):
            return _FakeResp(200, {"errorCode": 0, "id_token": new_jwt})

        with (
            patch.object(api_mod.requests, "get", side_effect=fake_get),
            patch.object(api_mod.requests, "post", side_effect=fake_post),
        ):
            devices = client.get_devices()

        self.assertEqual(get_headers[0]["source"], "mycoffeelounge")
        self.assertEqual(get_headers[1]["Authorization"], f"Bearer {new_jwt}")
        self.assertEqual(len(api_mod.extract_owned_devices(devices)), 1)
