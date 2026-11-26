"""Tests for log/error redaction helpers."""

from __future__ import annotations

import logging
import unittest

from _loader import load_module

redact = load_module("redact")


class TestRedact(unittest.TestCase):
    def test_mask_email_and_serial(self) -> None:
        self.assertEqual(redact.mask_email("eisi484@example.com"), "e***4@***.com")
        self.assertEqual(redact.mask_serial("250242ZZ26060850307"), "***************0307")

    def test_sanitize_text_scrubs_secrets(self) -> None:
        raw = (
            "Auth failed for eisi484@example.com with password='SuperSecret99' "
            "sessionSecret=abcdef123456 jwt=eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiIxIn0.sig123"
        )
        clean = redact.sanitize_text(raw)
        self.assertNotIn("eisi484@example.com", clean)
        self.assertNotIn("SuperSecret99", clean)
        self.assertNotIn("abcdef123456", clean)
        self.assertNotIn("eyJhbGci", clean)
        self.assertIn("***JWT***", clean)

    def test_sanitize_filter_scrubs_log_record(self) -> None:
        logger = redact.get_logger("test.redact.logger")
        record = logger.makeRecord(
            "test.redact.logger",
            logging.WARNING,
            __file__,
            1,
            "Failed for %s token=%s",
            ("user@domain.de", "eyJaaa.eyJbbb.ccc"),
            None,
        )
        logger.filters[0].filter(record)
        self.assertNotIn("user@domain.de", record.msg)
        self.assertNotIn("eyJaaa", record.msg)
