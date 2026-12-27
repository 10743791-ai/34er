"""Regression tests for scan, diff, host-check and newline defects."""
import json
import threading
import unittest
from http.client import HTTPConnection

import app
from bloxbot_analysis import analyze_source
from bloxbot_changes import match_newlines
from bloxbot_scan_diff import build_script_index, compare_script_indexes


def codes(source):
    return [
        (finding["code"], finding["line"])
        for finding in analyze_source("p", "Script", source)["findings"]
    ]


class AnalysisRegressionTests(unittest.TestCase):
    def test_one_line_loop_with_yield_is_not_flagged(self):
        self.assertEqual(codes("while true do task.wait() end\n"), [])

    def test_every_infinite_loop_is_checked(self):
        source = "while true do\n task.wait()\nend\nwhile true do\n x()\nend\n"
        self.assertEqual(codes(source), [("possible-busy-loop", 4)])

    def test_yield_after_the_loop_does_not_count(self):
        source = "while true do local a = if b then 1 else 2 end\ntask.wait()\n"
        self.assertEqual(codes(source), [("possible-busy-loop", 1)])

    def test_backtick_string_does_not_hide_later_code(self):
        self.assertIn(("dynamic-code", 2), codes("print(`don't`)\nloadstring(x)()\n"))

    def test_methods_named_like_globals_are_not_legacy_calls(self):
        self.assertEqual(codes("tween:delay(1)\nobj:spawn()\nsignal:wait()\n"), [])


class ScanDiffRegressionTests(unittest.TestCase):
    def index(self, *hashes):
        return build_script_index(
            [
                {"path": "W.Script", "sha256": value, "class_name": "Script"}
                for value in hashes
            ],
            [],
        )

    def test_change_in_a_script_sharing_its_path_is_reported(self):
        counts = compare_script_indexes(self.index("a", "b"), self.index("z", "b"))["counts"]
        self.assertEqual((counts["modified"], counts["unchanged"]), (1, 1))

    def test_reordered_same_named_scripts_are_unchanged(self):
        counts = compare_script_indexes(self.index("a", "b"), self.index("b", "a"))["counts"]
        self.assertEqual((counts["modified"], counts["unchanged"]), (0, 2))


class HostAndNewlineRegressionTests(unittest.TestCase):
    def setUp(self):
        self.server = app.LocalServer(("127.0.0.1", 0), app.Handler)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)

    def request(self, method, host, path="/health", body=None, headers=None):
        connection = HTTPConnection(
            "127.0.0.1", self.server.server_address[1], timeout=3
        )
        self.addCleanup(connection.close)
        request_headers = {"Host": host}
        if headers:
            request_headers.update(headers)
        connection.request(method, path, body=body, headers=request_headers)
        return connection.getresponse()

    def test_foreign_host_header_is_rejected(self):
        self.assertEqual(self.request("GET", "evil.example:8765").status, 403)
        self.assertEqual(self.request("GET", "localhost:8765").status, 200)

    def test_foreign_host_post_is_rejected(self):
        response = self.request(
            "POST",
            "evil.example:8765",
            path="/heartbeat",
            body=b"{}",
            headers={"Content-Type": "application/json"},
        )
        self.assertEqual(response.status, 403)

    def test_omitted_object_count_reaches_the_report(self):
        started = json.loads(self.request(
            "POST",
            "localhost",
            path="/studio/scan/start",
            body=json.dumps({"omitted_instance_count": 7}),
            headers={"Content-Type": "application/json"},
        ).read())
        auth = {"scan_id": started["scan_id"], "token": started["token"]}
        self.request(
            "POST",
            "localhost",
            path="/studio/scan/complete",
            body=json.dumps(auth),
            headers={"Content-Type": "application/json"},
        )
        report = json.loads(self.request("GET", "localhost", path="/studio/scan/latest").read())
        self.assertEqual(report["metadata"]["omitted_instance_count"], 7)

    def test_crlf_files_keep_crlf(self):
        self.assertEqual(
            match_newlines("a\r\nb\r\n", "a\r\nb\nc\n"),
            "a\r\nb\r\nc\r\n",
        )
        self.assertEqual(match_newlines("a\nb\n", "a\nc\n"), "a\nc\n")


if __name__ == "__main__":
    unittest.main()
