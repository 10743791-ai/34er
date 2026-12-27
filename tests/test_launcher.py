import json
import unittest
from unittest.mock import patch

from iniciar_bloxbot import service_is_ready


class FakeResponse:
    def __init__(self, status, payload):
        self.status = status
        self.payload = payload

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        return False

    def read(self, _limit):
        return json.dumps(self.payload).encode("utf-8")


class LauncherHealthTests(unittest.TestCase):
    @patch("iniciar_bloxbot.urlopen")
    def test_accepts_expected_local_read_only_service(self, mocked_urlopen):
        mocked_urlopen.return_value = FakeResponse(200, {
            "app": "BloxBot",
            "status": "running",
            "write_access": False,
        })
        self.assertTrue(service_is_ready())
        mocked_urlopen.assert_called_once()

    @patch("iniciar_bloxbot.urlopen")
    def test_rejects_other_or_unexpected_service(self, mocked_urlopen):
        for payload in (
            {"app": "OtherApp", "status": "running", "write_access": False},
            {"app": "BloxBot", "status": "stopped", "write_access": False},
            {"app": "BloxBot", "status": "running", "write_access": True},
            [],
        ):
            with self.subTest(payload=payload):
                mocked_urlopen.return_value = FakeResponse(200, payload)
                self.assertFalse(service_is_ready())

    @patch("iniciar_bloxbot.urlopen")
    def test_returns_false_when_service_is_unavailable(self, mocked_urlopen):
        mocked_urlopen.side_effect = OSError("connection refused")
        self.assertFalse(service_is_ready())


if __name__ == "__main__":
    unittest.main()
