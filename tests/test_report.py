import unittest

from bloxbot_report import prepare_report_export


class StudioReportExportTests(unittest.TestCase):
    def test_export_removes_source_and_auth_tokens_recursively(self):
        report = {
            "ok": True,
            "source_retained": False,
            "scripts": [{
                "path": "Server.Main",
                "sha256": "a" * 64,
                "source": "secret code",
                "nested": {"raw_source": "more secret code", "token": "auth-secret"},
            }],
            "token": "top-level-secret",
            "changes": {"items": [{"path": "Server.New", "status": "added"}]},
        }
        exported = prepare_report_export(report)
        serialized = repr(exported)
        self.assertNotIn("secret code", serialized)
        self.assertNotIn("auth-secret", serialized)
        self.assertNotIn("top-level-secret", serialized)
        self.assertEqual(exported["scripts"][0]["sha256"], "a" * 64)
        self.assertEqual(exported["changes"]["items"][0]["status"], "added")
        self.assertEqual(exported["export_format"], "bloxbot-studio-report-v1")

    def test_rejects_incomplete_report(self):
        for value in (None, [], {}, {"ok": False}):
            with self.subTest(value=value):
                with self.assertRaises(ValueError):
                    prepare_report_export(value)

    def test_rejects_non_json_values(self):
        with self.assertRaises(ValueError):
            prepare_report_export({"ok": True, "bad": object()})


if __name__ == "__main__":
    unittest.main()
