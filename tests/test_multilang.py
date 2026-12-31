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

    def test_javascript_regex_literals_do_not_hide_or_invent_code(self):
        # A regex containing a quote must not start a fake string that
        # swallows the following real code (regression: eval was missed).
        result = analyze_multilang_source(
            "regex.js", "const r = /'/; eval(value);\nlet y = 'z';\n", "JavaScript"
        )
        self.assertIn("dynamic-code", {item["code"] for item in result["findings"]})

        # Code-shaped text inside a regex literal is not executed code.
        result = analyze_multilang_source(
            "regex.js", "const r = /eval(/;\nconst s = /fetch\\(/;\n", "JavaScript"
        )
        self.assertEqual(result["findings"], [])

    def test_javascript_division_is_not_a_regex(self):
        result = analyze_multilang_source(
            "math.js", "let total = a / b / c;\nfetch(url);\n", "JavaScript"
        )
        self.assertEqual(
            [item["code"] for item in result["findings"]], ["network-request"]
        )

    def test_javascript_template_substitutions_are_code(self):
        source = (
            "const msg = `value ${eval(payload)}`;\n"
            "const nested = `a ${`b ${fetch(url)}`} c`;\n"
        )
        result = analyze_multilang_source("tpl.js", source, "JavaScript")
        codes = {item["code"] for item in result["findings"]}
        self.assertIn("dynamic-code", codes)
        self.assertIn("network-request", codes)

    def test_python_fstring_substitutions_are_code_but_literal_text_is_not(self):
        source = (
            'label = f"eval(fake) requests.get(fake) {eval(real)}"\n'
            'other = f"{{eval}}"\n'
        )
        result = analyze_multilang_source("fstring.py", source, "Python")
        dynamics = [i for i in result["findings"] if i["code"] == "dynamic-code"]
        self.assertEqual(len(dynamics), 1)
        self.assertEqual(dynamics[0]["line"], 1)
        self.assertNotIn(
            "network-request", {item["code"] for item in result["findings"]}
        )

    def test_python_import_aliases_are_followed(self):
        cases = (
            ("import subprocess as sp\nsp.run(command)\n", "process-execution"),
            ("from subprocess import run as execute\nexecute(command)\n", "process-execution"),
            ("from subprocess import Popen\nPopen(command)\n", "process-execution"),
            ("import requests as rq\nrq.get(url)\n", "network-request"),
            ("import importlib\nimportlib.import_module(name)\n", "dynamic-code"),
            ("value = __import__('os')\n", "dynamic-code"),
        )
        for source, expected in cases:
            with self.subTest(source=source):
                result = analyze_multilang_source("alias.py", source, "Python")
                self.assertIn(expected, {item["code"] for item in result["findings"]})

    def test_python_bare_run_without_subprocess_import_is_not_flagged(self):
        result = analyze_multilang_source("app.py", "run(task)\n", "Python")
        self.assertEqual(result["findings"], [])

    def test_javascript_child_process_destructuring_is_followed(self):
        cases = (
            "const { exec } = require('child_process');\nexec(command);\n",
            "const { exec: runIt } = require('child_process');\nrunIt(command);\n",
            "import { spawnSync } from 'child_process';\nspawnSync(command);\n",
            "import { exec as runIt } from 'child_process';\nrunIt(command);\n",
        )
        for source in cases:
            with self.subTest(source=source):
                result = analyze_multilang_source("worker.js", source, "JavaScript")
                self.assertIn(
                    "process-execution",
                    {item["code"] for item in result["findings"]},
                )

    def test_rejects_unknown_language(self):
        with self.assertRaises(ValueError):
            analyze_multilang_source("file.rb", "puts 'hello'", "Ruby")


if __name__ == "__main__":
    unittest.main()
