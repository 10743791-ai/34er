import json
import queue
import unittest
from unittest.mock import MagicMock, patch
from urllib.error import URLError

import bloxbot_ai
from bloxbot_analysis import analyze_source
from bloxbot_changes import make_diff
from bloxbot_desktop import BloxBotWindow
from bloxbot_multilang import analyze_multilang_source


def fake_ollama(reply, show=None, **extra):
    calls = []

    def post(path, payload, timeout):
        calls.append((path, payload))
        if path == "/api/show":
            return show or {}
        return {"message": {"content": reply}, **extra}

    return calls, patch("bloxbot_ai._post", side_effect=post)


class LocalAITests(unittest.TestCase):
    def test_address_is_this_computer(self):
        self.assertEqual(bloxbot_ai.OLLAMA_URL, "http://127.0.0.1:11434")

    def test_suggestion_keeps_line_endings(self):
        _, fake = fake_ollama("Listo:\n```lua\ntask.wait()\nprint(1)\n```")
        with fake:
            result = bloxbot_ai.suggest_fix("m", "wait()\r\nprint(1)\r\n")
        self.assertEqual(result, "task.wait()\r\nprint(1)\r\n")

    def test_unclear_or_cut_answers_are_rejected(self):
        for reply, extra in (("sin código", {}), ("```lua\na\n```\n```lua\nb\n```", {}),
                             ("```lua\na\n```", {"done_reason": "length"})):
            _, fake = fake_ollama(reply, **extra)
            with fake, self.assertRaises(bloxbot_ai.AIError):
                bloxbot_ai.suggest_fix("m", "wait()")

    def test_cloud_models_never_receive_the_script(self):
        for model, show in (("big:cloud", {}), ("big:120b-cloud", {}),
                            ("renamed", {"remote_host": "https://ollama.com"})):
            calls, fake = fake_ollama("x", show=show)
            with fake, self.assertRaises(bloxbot_ai.AIError):
                bloxbot_ai.explain_warnings(model, "secret()")
            self.assertNotIn("secret()", json.dumps(calls))

    def test_long_script_is_not_sent(self):
        calls, fake = fake_ollama("x")
        with fake, self.assertRaises(bloxbot_ai.AIError):
            bloxbot_ai.explain_warnings("m", "a" * (bloxbot_ai.MAX_SOURCE_BYTES + 1))
        self.assertEqual(calls, [])

    def test_ollama_closed_gives_a_clear_message(self):
        opener = MagicMock()
        opener.open.side_effect = URLError("refused")
        with patch("bloxbot_ai.build_opener", return_value=opener):
            with self.assertRaisesRegex(bloxbot_ai.AIError, "Ollama"):
                bloxbot_ai.explain_warnings("m", "print(1)")


class StaleAnswerTests(unittest.TestCase):
    def _window(self, enabled, current):
        window = object.__new__(BloxBotWindow)
        window._closing = False
        window._ai_results = queue.Queue()
        window._ai_results.put(("fix", ("f", "a.lua", "old"), "new", None))
        window.ai_enabled = MagicMock(get=MagicMock(return_value=enabled))
        window._ai_context = lambda: ("f", current, "old")
        for name in ("toggle_ai", "status", "proposal", "root"):
            setattr(window, name, MagicMock())
        window._poll_ai()
        return window

    def test_answer_for_another_script_or_after_disabling_is_dropped(self):
        for window in (self._window(True, "b.lua"), self._window(False, "a.lua")):
            window.proposal.insert.assert_not_called()


class FixedBugTests(unittest.TestCase):
    def test_diff_without_final_newline_keeps_lines_apart(self):
        diff = make_diff("a.lua", "a = 1", "a = 2")
        self.assertIn("-a = 1\n", diff)
        self.assertIn("\n+a = 2\n", diff)

    def test_if_expression_does_not_hide_a_busy_loop(self):
        source = ("local function f()\n while true do\n  local x = if a then 1 else 2\n"
                  " end\n task.wait()\nend\n")
        codes = [f["code"] for f in analyze_source("a", "Script", source)["findings"]]
        self.assertIn("possible-busy-loop", codes)

    def test_stray_quote_does_not_hide_later_lines(self):
        for language, source in (("JavaScript", "const r = /'/g;\neval(x)\n"),
                                 ("Python", "x = 'oops\neval(x)\n")):
            findings = analyze_multilang_source("a", source, language)["findings"]
            self.assertEqual([(f["code"], f["line"]) for f in findings], [("dynamic-code", 2)])


if __name__ == "__main__":
    unittest.main()
