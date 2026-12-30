import unittest

from bloxbot_multilang import analyze_multilang_source


class MultiLanguageAnalysisTests(unittest.TestCase):
    def test_python_detects_dynamic_execution_and_network_with_high_combination(self):
        result = analyze_multilang_source(
            "main.py",
            "import requests\npayload = requests.get(url).text\nexec(payload)\n",
            "Python",
        )
        findings = {item["code"]: item for item in result["findings"]}
        self.assertEqual(findings["dynamic-code"]["nivel"], "alto")
        self.assertEqual(findings["network-request"]["nivel"], "alto")
        self.assertIn("peticiones de internet", findings["dynamic-code"]["explicacion"])
        self.assertEqual(result["language"], "Python")

    def test_python_process_execution_is_medium(self):
        result = analyze_multilang_source(
            "task.py", "import subprocess\nsubprocess.run(command)\n", "Python"
        )
        finding = next(item for item in result["findings"] if item["code"] == "process-execution")
        self.assertEqual(finding["nivel"], "medio")

    def test_python_ignores_patterns_in_comments_and_strings_but_keeps_todo(self):
        source = (
            "# eval(value) requests.get(url)\n"
            'message = "exec(value); requests.get(url)"\n'
            "# TODO: revisar luego\n"
            "print(message)\n"
        )
        result = analyze_multilang_source("safe.py", source, "Python")
        codes = {item["code"] for item in result["findings"]}
        self.assertEqual(codes, {"todo-marker"})

    def test_python_multiline_strings_do_not_create_false_positives(self):
        source = (
            'message = """\n'
            "eval(value)\n"
            "requests.get(url)\n"
            '"""\n'
            "print(message)\n"
        )
        result = analyze_multilang_source("text.py", source, "Python")
        self.assertEqual(result["findings"], [])

    def test_javascript_detects_fetch_and_eval_as_high_combination(self):
        source = "const response = await fetch(url);\neval(response);\n"
        result = analyze_multilang_source("main.js", source, "JavaScript")
        findings = {item["code"]: item for item in result["findings"]}
        self.assertEqual(findings["network-request"]["nivel"], "alto")
        self.assertEqual(findings["dynamic-code"]["nivel"], "alto")

    def test_javascript_ignores_comment_string_and_template_content(self):
        source = (
            "// fetch(url); eval(value)\n"
            'const note = "fetch(url); eval(value)";\n'
            "const sample = " + chr(96) + "fetch(url); eval(value)" + chr(96) + ";\n"
            "console.log(note, sample);\n"
        )
        result = analyze_multilang_source("safe.js", source, "JavaScript")
        self.assertEqual(result["findings"], [])

    def test_typescript_detects_axios_and_new_function(self):
        result = analyze_multilang_source(
            "main.ts",
            "const response = axios.get(endpoint);\nconst run = new Function(response);\n",
            "TypeScript",
        )
        findings = {item["code"]: item for item in result["findings"]}
        self.assertEqual(findings["network-request"]["nivel"], "alto")
        self.assertEqual(findings["dynamic-code"]["nivel"], "alto")
        self.assertEqual(result["language"], "TypeScript")

    def test_javascript_child_process_is_medium(self):
        result = analyze_multilang_source(
            "worker.js", "child_process.exec(command);\n", "JavaScript"
        )
        finding = next(item for item in result["findings"] if item["code"] == "process-execution")
        self.assertEqual(finding["nivel"], "medio")

    def test_findings_are_sorted_by_risk(self):
        result = analyze_multilang_source(
            "mix.py",
            "# TODO: check\nsubprocess.run(command)\nrequests.get(url)\neval(value)\n",
            "Python",
        )
        levels = [item["nivel"] for item in result["findings"]]
        self.assertEqual(levels, sorted(levels, key={"alto": 0, "medio": 1, "bajo": 2}.get))

    def test_rejects_unknown_language(self):
        with self.assertRaises(ValueError):
            analyze_multilang_source("file.rb", "puts 'hello'", "Ruby")


if __name__ == "__main__":
    unittest.main()
