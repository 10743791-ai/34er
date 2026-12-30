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

    def test_ignores_code_patterns_inside_comments_and_strings(self):
        source = (
            "-- loadstring(fake()) wait(1) while true do\n"
            "local example = \"loadstring(fake()) wait(2)\"\n"
            "local longExample = [=[while true do wait() end]=]\n"
            "--[==[ spawn(function() wait() end)\n"
            "while true do\n"
            "]==]\n"
            "print(\"safe\")\n"
        )
        result = analyze_source("A", "Script", source)
        codes = {finding["code"] for finding in result["findings"]}
        self.assertFalse(codes & {
            "dynamic-code", "legacy-wait", "legacy-spawn",
            "possible-busy-loop",
        })

    def test_todo_markers_are_detected_in_comments_not_strings(self):
        source = (
            'local note = "TODO: this is example text"\n'
            "-- FIXME: follow up\n"
            "print(\"HACK is just a string\")\n"
        )
        result = analyze_source("A", "Script", source)
        todos = [f for f in result["findings"] if f["code"] == "todo-marker"]
        self.assertEqual(len(todos), 1)
        self.assertEqual(todos[0]["line"], 2)

    def test_long_comments_do_not_hide_real_code_or_shift_line_numbers(self):
        source = (
            "--[==[\n"
            "while true do\n"
            "    loadstring(fake())\n"
            "]==]\n"
            "while true do\n"
            "    print('real code')\n"
            "end\n"
        )
        result = analyze_source("A", "Script", source)
        by_code = {f["code"]: f for f in result["findings"]}
        self.assertIn("possible-busy-loop", by_code)
        self.assertEqual(by_code["possible-busy-loop"]["line"], 5)
        self.assertNotIn("dynamic-code", by_code)

    def test_escaped_quotes_do_not_end_a_string_early(self):
        source = 'local example = "escaped \\" loadstring(fake()) wait(1)"\n'
        result = analyze_source("A", "Script", source)
        codes = {finding["code"] for finding in result["findings"]}
        self.assertNotIn("dynamic-code", codes)
        self.assertNotIn("legacy-wait", codes)

    def test_does_not_flag_loop_with_obvious_yield(self):
        result = analyze_source(
            "ServerScriptService.Main", "Script",
            "while true do\n    task.wait(1)\nend\n",
        )
        codes = {finding["code"] for finding in result["findings"]}
        self.assertNotIn("possible-busy-loop", codes)

    def test_detects_later_non_yielding_loop(self):
        result = analyze_source(
            "Main", "Script",
            "while true do\n"
            "    task.wait()\n"
            "end\n"
            "while true do\n"
            "    print('busy')\n"
            "end\n",
        )
        busy_loops = [
            finding for finding in result["findings"]
            if finding["code"] == "possible-busy-loop"
        ]
        self.assertEqual([finding["line"] for finding in busy_loops], [4])

    def test_detects_yield_in_single_line_loop(self):
        result = analyze_source(
            "Main", "Script", "while true do task.wait(1) end\n"
        )
        self.assertNotIn(
            "possible-busy-loop",
            {finding["code"] for finding in result["findings"]},
        )

    def test_method_named_wait_is_not_legacy_global_wait(self):
        result = analyze_source(
            "Main", "Script", "object:wait(1)\nobject:spawn(fn)\nobject:delay(1, fn)\n"
        )
        self.assertFalse({
            "legacy-wait", "legacy-spawn", "legacy-delay",
        } & {finding["code"] for finding in result["findings"]})

    def test_unterminated_quoted_string_does_not_hide_later_lines(self):
        result = analyze_source(
            "Main", "Script",
            'local text = "unterminated\n'
            "local code = loadstring(source)\n",
        )
        finding = next(
            finding for finding in result["findings"]
            if finding["code"] == "dynamic-code"
        )
        self.assertEqual(finding["line"], 2)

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

    def test_reports_module_scripts_without_textual_references(self):
        result = analyze_scripts([
            {"path": "ReplicatedStorage.UnusedModule", "class_name": "ModuleScript",
             "source": "return {}"},
            {"path": "ReplicatedStorage.UsedModule", "class_name": "ModuleScript",
             "source": "return {}"},
            {"path": "ServerScriptService.Main", "class_name": "Script",
             "source": "require(game.ReplicatedStorage.UsedModule)"},
        ])
        self.assertEqual(
            result["possible_unreferenced_modules"],
            ["ReplicatedStorage.UnusedModule"],
        )

    def test_does_not_classify_regular_scripts_as_unreferenced_modules(self):
        result = analyze_scripts([
            {"path": "ServerScriptService.Main", "class_name": "Script",
             "source": "print('runs automatically')"},
        ])
        self.assertEqual(result["possible_unreferenced_modules"], [])


if __name__ == "__main__":
    unittest.main()
