"""Tests for pure Gigya auth helpers."""

from __future__ import annotations

import base64
import json
import unittest

from _loader import load_module

load_module("const")
gigya_auth = load_module("gigya_auth")


def _make_jwt(claims: dict) -> str:
    header = base64.urlsafe_b64encode(json.dumps({"alg": "RS256"}).encode()).rstrip(b"=").decode()
    payload = base64.urlsafe_b64encode(json.dumps(claims).encode()).rstrip(b"=").decode()
    return f"{header}.{payload}.sig"


class TestGigyaAuth(unittest.TestCase):
    def test_build_login_and_jwt_app_request(self) -> None:
        params = gigya_auth.build_login_params(email="user@example.com", password="secret")
        self.assertEqual(params["loginID"], "user@example.com")
        self.assertEqual(params["targetEnv"], "mobile")
        self.assertEqual(params["sessionExpiration"], "7776000")
        self.assertNotIn("apiKey", params)

        query, body, headers = gigya_auth.build_jwt_app_request(
            session_token="tok123",
            session_secret="sec456",
            api_key="key789",
        )
        self.assertEqual(query, {"apiKey": "key789", "secret": "sec456"})
        self.assertEqual(body, {"expiration": "7776000"})
        self.assertEqual(headers, {"Authorization": "Bearer tok123"})

    def test_parse_login_response_extracts_secret_and_optional_jwt(self) -> None:
        tok, sec, jwt = gigya_auth.parse_login_response(
            {
                "errorCode": 0,
                "sessionInfo": {"sessionToken": "st", "sessionSecret": "ss"},
                "id_token": "jwt.val.sig",
            }
        )
        self.assertEqual((tok, sec, jwt), ("st", "ss", "jwt.val.sig"))

    def test_parse_login_response_missing_secret_raises(self) -> None:
        with self.assertRaises(gigya_auth.GigyaAuthError):
            gigya_auth.parse_login_response({"errorCode": 0, "sessionInfo": {"sessionToken": "st"}})

    def test_jwt_expiry(self) -> None:
        token = _make_jwt({"exp": 1900000000})
        self.assertEqual(gigya_auth.jwt_expiry(token), 1900000000)
        self.assertIsNone(gigya_auth.jwt_expiry("not-a-jwt"))
        self.assertIsNone(gigya_auth.jwt_expiry(_make_jwt({"exp": True})))

    def test_error_classification(self) -> None:
        wrong_pw = gigya_auth.GigyaAuthError("bad", error_code=403042)
        self.assertTrue(gigya_auth.is_credential_error(wrong_pw))
        self.assertTrue(gigya_auth.is_session_error(wrong_pw))

        expired = gigya_auth.GigyaAuthError("expired", error_code=403012)
        self.assertFalse(gigya_auth.is_credential_error(expired))
        self.assertTrue(gigya_auth.is_session_error(expired))

        rate_limit = gigya_auth.GigyaAuthError("slow down", error_code=429)
        self.assertTrue(gigya_auth.is_transient_error(rate_limit))
