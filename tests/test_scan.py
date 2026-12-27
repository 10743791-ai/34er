import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from bloxbot_scan import MAX_FILE_BYTES, analyze_source, scan_project


def _scan_during_file_growth(root, path, appended_bytes):
    original_fstat = os.fstat
    changed = False

    def fstat_then_grow(file_descriptor):
        nonlocal changed
        result = original_fstat(file_descriptor)
        if not changed:
            changed = True
            with path.open("ab") as growing_file:
                growing_file.write(appended_bytes)
        return result

    with patch("bloxbot_scan.os.fstat", side_effect=fstat_then_grow):
        return scan_project(root)


class BloxBotScannerTests(unittest.TestCase):
    def test_finds_luau_and_exact_duplicates_without_writing(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            (root / "one.lua").write_text("print('hello')", encoding="utf-8")
            (root / "two.luau").write_text("print('hello')", encoding="utf-8")
            (root / "not_script.txt").write_text("ignore", encoding="utf-8")
            result = scan_project(root)
            self.assertEqual(result["script_count"], 2)
            self.assertEqual(result["duplicate_groups"], [["one.lua", "two.luau"]])
            self.assertTrue(result["read_only"])
            self.assertTrue((root / "not_script.txt").exists())

    def test_runs_static_review_without_retaining_source(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            (root / "review.luau").write_text(
                "-- TODO: review this later\nlocal fn = loadstring(code)\n",
                encoding="utf-8",
            )
            result = scan_project(root)
            self.assertEqual(result["script_count"], 1)
            self.assertEqual(result["finding_counts"], {"warning": 1, "info": 1})
            report = result["analysis"][0]
            self.assertEqual(report["path"], "review.luau")
            self.assertEqual(
                {finding["code"] for finding in report["findings"]},
                {"todo-marker", "dynamic-code"},
            )
            self.assertNotIn("source", report)
            self.assertTrue(result["read_only"])

    def test_scanner_does_not_miss_inline_busy_loop_due_to_later_wait(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            (root / "busy.lua").write_text(
                "while true do print('busy') end\nwait(1)\n",
                encoding="utf-8",
            )
            result = scan_project(root)
            findings = result["analysis"][0]["findings"]
            busy_loops = [
                finding
                for finding in findings
                if finding["code"] == "possible-busy-loop"
            ]
            self.assertEqual([finding["line"] for finding in busy_loops], [1])

    def test_reports_non_utf8_script_as_unreadable(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            invalid = root / "invalid.lua"
            invalid.write_bytes(bytes((255, 254, 250)))
            result = scan_project(root)
            self.assertEqual(result["script_count"], 0)
            self.assertEqual(result["unreadable_files"], [str(invalid)])

    def test_prunes_hidden_dependency_and_symlink_directories(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            (root / ".hidden").mkdir()
            (root / ".hidden" / "secret.lua").write_text("x", encoding="utf-8")
            (root / ".git").mkdir()
            (root / ".git" / "internal.lua").write_text("x", encoding="utf-8")
            (root / "node_modules").mkdir()
            (root / "node_modules" / "dependency.lua").write_text("x", encoding="utf-8")
            (root / "main.luau").write_text("print('ok')", encoding="utf-8")
            result = scan_project(root)
            self.assertEqual(result["scripts"], ["main.luau"])

    def test_stops_at_script_count_limit(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            for name in ("a.lua", "b.lua", "c.lua"):
                (root / name).write_text("print('ok')", encoding="utf-8")

            with patch("bloxbot_scan.MAX_PROJECT_SCRIPTS", 2):
                result = scan_project(root)

            self.assertEqual(result["script_count"], 2)
            self.assertTrue(result["scan_limit_reached"])
            self.assertEqual(result["total_source_bytes"], len("print('ok')") * 2)
            self.assertEqual(result["scan_limits"]["max_scripts"], 2)

    def test_stops_before_exceeding_total_source_byte_limit(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            (root / "a.lua").write_text("123", encoding="utf-8")
            (root / "b.lua").write_text("456", encoding="utf-8")

            with patch("bloxbot_scan.MAX_TOTAL_SOURCE_BYTES", 5):
                result = scan_project(root)

            self.assertEqual(result["script_count"], 1)
            self.assertTrue(result["scan_limit_reached"])
            self.assertEqual(result["total_source_bytes"], 3)
            self.assertEqual(result["scripts"], ["a.lua"])

    def test_reports_oversized_files(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            large_file = root / "too_big.lua"
            large_file.write_bytes(b"x" * 1_000_001)
            result = scan_project(root)
            self.assertEqual(result["script_count"], 0)
            self.assertEqual(result["skipped_large_files"], ["too_big.lua"])

    def test_bounded_read_rejects_file_growing_past_limit(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            growing = root / "growing.lua"
            growing.write_bytes(b"x")
            result = _scan_during_file_growth(
                root,
                growing,
                b"x" * MAX_FILE_BYTES,
            )
            self.assertEqual(result["script_count"], 0)
            self.assertEqual(result["skipped_large_files"], ["growing.lua"])
            self.assertEqual(result["unreadable_files"], [])

    def test_bounded_read_rejects_file_changed_during_scan(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            changing = root / "changing.lua"
            changing.write_bytes(b"before")
            result = _scan_during_file_growth(root, changing, b"after")
            self.assertEqual(result["script_count"], 0)
            self.assertEqual(result["skipped_large_files"], [])
            self.assertEqual(result["unreadable_files"], [str(changing)])

    def test_duplicate_files_reuse_cached_analysis(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            (root / "one.lua").write_text("wait(1)\n", encoding="utf-8")
            (root / "two.lua").write_text("wait(1)\n", encoding="utf-8")
            with patch("bloxbot_scan.analyze_source", wraps=analyze_source) as mocked:
                result = scan_project(root)
            self.assertEqual(mocked.call_count, 1)
            self.assertEqual(
                {report["path"] for report in result["analysis"]},
                {"one.lua", "two.lua"},
            )

    def test_cached_duplicate_report_paths_are_independent(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            (root / "one.lua").write_text("wait(1)\n", encoding="utf-8")
            (root / "two.lua").write_text("wait(1)\n", encoding="utf-8")
            result = scan_project(root)
            reports = {report["path"]: report for report in result["analysis"]}
            original_message = reports["two.lua"]["findings"][0]["message"]
            reports["one.lua"]["findings"][0]["message"] = "mutated"
            self.assertEqual(
                reports["two.lua"]["findings"][0]["message"],
                original_message,
            )


if __name__ == "__main__":
    unittest.main()
