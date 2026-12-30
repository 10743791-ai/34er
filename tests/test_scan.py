import io
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from bloxbot_scan import scan_project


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

    def test_reports_non_utf8_script_as_unreadable(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            invalid = root / "invalid.lua"
            invalid.write_bytes(bytes((255, 254, 250)))
            result = scan_project(root)
            self.assertEqual(result["script_count"], 0)
            self.assertEqual(result["unreadable_files"], ["invalid.lua"])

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

    def test_actual_read_is_bounded_when_file_grows_after_stat(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            growing = root / "growing.lua"
            growing.write_text("small at stat time", encoding="utf-8")
            original_open = Path.open

            def larger_read(path, *args, **kwargs):
                if path == growing and args and args[0] == "rb":
                    return io.BytesIO(b"x" * 1_000_001)
                return original_open(path, *args, **kwargs)

            with patch.object(Path, "open", new=larger_read):
                result = scan_project(root)

            self.assertEqual(result["script_count"], 0)
            self.assertEqual(result["skipped_large_files"], ["growing.lua"])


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



    def test_repository_example_triggers_only_expected_safe_encoded_string_hint(self):
        example_folder = Path(__file__).resolve().parents[1] / "ejemplo-para-probar"
        result = scan_project(example_folder)
        reports = {item["path"]: item for item in result["analysis"]}
        suspicious = reports["Sospechoso.lua"]["findings"]
        encoded = [item for item in suspicious if item["code"] == "encoded-string"]
        self.assertEqual(len(encoded), 1)
        self.assertEqual(encoded[0]["nivel"], "medio")
        self.assertEqual(encoded[0]["line"], 4)
        self.assertEqual(result["duplicate_groups"], [["Monedas.lua", "Monedas2.lua"]])
        self.assertEqual(
            result["language_counts"],
            {"JavaScript": 1, "Luau": 5, "Python": 1, "TypeScript": 1},
        )
        self.assertIn("dynamic-code", {item["code"] for item in reports["Puerta.lua"]["findings"]})
        self.assertIn("todo-marker", {item["code"] for item in reports["Notas.lua"]["findings"]})
        self.assertTrue(result["read_only"])


    def test_scans_python_javascript_and_typescript_without_executing_them(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            marker = root / "should_not_exist.txt"
            python_source = (
                "import requests\nrequests.get(url)\n"
                "exec(" + repr(
                    "__import__('pathlib').Path('should_not_exist.txt').write_text('bad')"
                ) + ")\n"
            )
            (root / "main.py").write_text(python_source, encoding="utf-8")
            (root / "web.js").write_text(
                "const value = await fetch(url);\neval(value);\n",
                encoding="utf-8",
            )
            (root / "types.ts").write_text(
                "const value = axios.get(url);\nnew Function(value);\n",
                encoding="utf-8",
            )
            (root / "settings.json").write_text('{"fetch": true}', encoding="utf-8")

            result = scan_project(root)
            reports = {item["path"]: item for item in result["analysis"]}
            self.assertEqual(result["script_count"], 3)
            self.assertEqual(
                result["language_counts"],
                {"JavaScript": 1, "Python": 1, "TypeScript": 1},
            )
            for path in ("main.py", "web.js", "types.ts"):
                with self.subTest(path=path):
                    levels = [f["nivel"] for f in reports[path]["findings"]]
                    self.assertIn("alto", levels)
                    self.assertIn("dynamic-code", {f["code"] for f in reports[path]["findings"]})
            self.assertFalse(marker.exists())
            self.assertTrue(result["read_only"])


    def test_scans_duplicates_across_supported_languages_by_exact_content(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            same = "print('identical')\n"
            (root / "one.py").write_text(same, encoding="utf-8")
            (root / "two.js").write_text(same, encoding="utf-8")
            result = scan_project(root)
            self.assertEqual(result["duplicate_groups"], [["one.py", "two.js"]])

if __name__ == "__main__":
    unittest.main()
