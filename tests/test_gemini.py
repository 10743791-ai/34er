"""Tests for the optional Gemini client without making network requests."""
import json
import unittest
from unittest.mock import patch
from urllib.error import HTTPError

from bloxbot_gemini import (
    GeminiAPIError,
    MAX_SOURCE_BYTES,
    _NoRedirect,
    propose_change,
)


class FakeResponse:
    def __init__(self, payload):
        self.payload = json.dumps({
            "candidates": [{
                "content": {"parts": [{"text": json.dumps(payload)}]},
            }],
        }).encode("utf-8")

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        return False

    def read(self, limit):
        return self.payload[:limit]


class RawResponse:
    def __init__(self, payload):
        self.payload = json.dumps(payload).encode("utf-8")

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        return False

    def read(self, limit):
        return self.payload[:limit]


class GeminiClientTests(unittest.TestCase):
    def test_request_sends_source_in_json_and_keeps_key_out_of_url(self):
        response = FakeResponse({
            "summary": "Add a guard.",
            "proposal": "if ready then\n    task.wait()\nend\n",
        })
        with patch("bloxbot_gemini.build_opener") as build_opener:
            build_opener.return_value.open.return_value = response
            result = propose_change(
                "print('hello')",
                "Add a readiness guard.",
                api_key="test-api-key",
            )

        self.assertEqual(result["summary"], "Add a guard.")
        self.assertIn("task.wait()", result["proposal"])
        build_opener.assert_called_once_with(_NoRedirect)
        request = build_opener.return_value.open.call_args.args[0]
        self.assertNotIn("test-api-key", request.full_url)
        self.assertEqual(request.get_header("X-goog-api-key"), "test-api-key")
        payload = json.loads(request.data.decode("utf-8"))
        self.assertIn("print('hello')", payload["contents"][0]["parts"][0]["text"])
        self.assertIn("Preserve unrelated behavior", payload["contents"][0]["parts"][0]["text"])
        generation = payload["generationConfig"]
        self.assertEqual(generation["candidateCount"], 1)
        self.assertEqual(generation["temperature"], 0.1)
        self.assertEqual(generation["topP"], 0.9)

    def test_missing_key_fails_before_network_request(self):
        with patch("bloxbot_gemini.build_opener") as build_opener:
            with patch.dict("os.environ", {"GEMINI_API_KEY": ""}):
                with self.assertRaisesRegex(GeminiAPIError, "GEMINI_API_KEY"):
                    propose_change("print('x')", "Improve this script.")
        build_opener.assert_not_called()

    def test_large_script_is_rejected_before_network_request(self):
        with patch("bloxbot_gemini.build_opener") as build_opener:
            with self.assertRaisesRegex(ValueError, "64 KB"):
                propose_change("x" * (MAX_SOURCE_BYTES + 1), "Improve this script.", "key")
        build_opener.assert_not_called()

    def test_whitespace_source_is_rejected_before_network_request(self):
        with patch("bloxbot_gemini.build_opener") as build_opener:
            with self.assertRaisesRegex(ValueError, "no esté vacío"):
                propose_change("   \n\t", "Improve this script.", "key")
        build_opener.assert_not_called()

    def test_invalid_instruction_unicode_is_rejected_before_network_request(self):
        with patch("bloxbot_gemini.build_opener") as build_opener:
            with self.assertRaisesRegex(ValueError, "Unicode no válidos"):
                propose_change("print('x')", "\ud800", "key")
        build_opener.assert_not_called()

    def test_non_string_api_key_is_rejected_before_network_request(self):
        with patch("bloxbot_gemini.build_opener") as build_opener:
            with patch.dict("os.environ", {"GEMINI_API_KEY": ""}):
                with self.assertRaisesRegex(GeminiAPIError, "GEMINI_API_KEY"):
                    propose_change("print('x')", "Improve this script.", api_key=123)
        build_opener.assert_not_called()

    def test_invalid_or_incomplete_response_is_rejected(self):
        with patch(
            "bloxbot_gemini.build_opener"
        ) as build_opener:
            build_opener.return_value.open.return_value = FakeResponse(
                {"summary": "Done", "proposal": " "}
            )
            with self.assertRaisesRegex(GeminiAPIError, "script completos"):
                propose_change("print('x')", "Improve this script.", "key")

    def test_http_error_does_not_expose_api_key(self):
        error = HTTPError(
            "https://generativelanguage.googleapis.com/", 403, "denied", {}, None
        )
        with patch("bloxbot_gemini.build_opener") as build_opener:
            build_opener.return_value.open.side_effect = error
            with self.assertRaises(GeminiAPIError) as raised:
                propose_change("print('x')", "Improve this script.", "private-key")
        self.assertNotIn("private-key", str(raised.exception))

    def test_redirect_handler_rejects_redirects(self):
        handler = _NoRedirect()
        self.assertIsNone(
            handler.redirect_request(
                None, None, 307, "Temporary Redirect", {}, "https://other.example/"
            )
        )

    def test_blocked_prompt_is_reported_without_generic_invalid_response(self):
        with patch("bloxbot_gemini.build_opener") as build_opener:
            build_opener.return_value.open.return_value = RawResponse({
                "promptFeedback": {"blockReason": "SAFETY"},
            })
            with self.assertRaisesRegex(GeminiAPIError, "políticas de seguridad"):
                propose_change("print('x')", "Improve this script.", "key")

    def test_truncated_response_is_rejected(self):
        with patch("bloxbot_gemini.build_opener") as build_opener:
            build_opener.return_value.open.return_value = RawResponse({
                "candidates": [{
                    "finishReason": "MAX_TOKENS",
                    "content": {"parts": [{"text": "{}"}]},
                }],
            })
            with self.assertRaisesRegex(GeminiAPIError, "cortó la propuesta"):
                propose_change("print('x')", "Improve this script.", "key")

    def test_invalid_unicode_in_response_is_rejected(self):
        with patch("bloxbot_gemini.build_opener") as build_opener:
            build_opener.return_value.open.return_value = FakeResponse({
                "summary": "Done",
                "proposal": "\ud800",
            })
            with self.assertRaisesRegex(GeminiAPIError, "Unicode no válido"):
                propose_change("print('x')", "Improve this script.", "key")


if __name__ == "__main__":
    unittest.main()
