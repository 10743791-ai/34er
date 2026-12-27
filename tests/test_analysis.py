import unittest

from bloxbot_analysis import analyze_scripts, analyze_source


class BloxBotAnalysisTests(unittest.TestCase):
    def test_detects_review_hints_with_line_numbers(self):
        source = (
            "-- TODO: finish this\n"
            "wait(1)\n"
            "while true do\n"
            "    print('busy')\n"
            "end\n"
        )
        result = analyze_source("ServerScriptService.Main", "Script", source)
        by_code = {finding["code"]: finding for finding in result["findings"]}
        self.assertEqual(by_code["todo-marker"]["line"], 1)
        self.assertEqual(by_code["legacy-wait"]["line"], 2)
        self.assertEqual(by_code["possible-busy-loop"]["line"], 3)
        self.assertEqual(result["line_count"], 5)
        self.assertEqual(len(result["sha256"]), 64)

    def test_does_not_flag_loop_with_obvious_yield(self):
        result = analyze_source(
            "ServerScriptService.Main", "Script",
            "while true do\n    task.wait(1)\nend\n",
        )
        codes = {finding["code"] for finding in result["findings"]}
        self.assertNotIn("possible-busy-loop", codes)

    def test_reports_dynamic_code_and_empty_scripts(self):
        dynamic = analyze_source("A", "ModuleScript", "local f = loadstring(code)\n")
        self.assertIn("dynamic-code", {finding["code"] for finding in dynamic["findings"]})
        empty = analyze_source("B", "Script", " \n")
        self.assertIn("empty-script", {finding["code"] for finding in empty["findings"]})

    def test_limits_findings_for_large_scripts(self):
        source = "\n".join("-- TODO" for _ in range(60))
        result = analyze_source("Large", "Script", source)
        self.assertEqual(len(result["findings"]), 20)
        self.assertEqual(result["findings_truncated"], 40)

    def test_script_duplicates_and_unavailable_sources(self):
        result = analyze_scripts([
            {"path": "A", "class_name": "Script", "source": "print('same')"},
            {"path": "B", "class_name": "ModuleScript", "source": "print('same')"},
            {"path": "C", "class_name": "Script", "source": None, "skip_reason": "read_error"},
        ])
        self.assertEqual(result["duplicate_script_groups"], [["A", "B"]])
        self.assertEqual(len(result["scripts"]), 2)
        self.assertEqual(result["skipped_scripts"][0]["reason"], "read_error")


if __name__ == "__main__":
    unittest.main()
