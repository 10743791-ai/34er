import json
import queue
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch
from urllib.error import HTTPError, URLError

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


KEY = "sk-test-SECRET123"
URL = "https://example.test/v1"


def fake_cloud(body=None, error=None):
    opener = MagicMock()
    if error:
        opener.open.side_effect = error
    else:
        response = opener.open.return_value.__enter__.return_value
        response.read.return_value = json.dumps(body).encode()
    return opener, patch("bloxbot_ai.build_opener", return_value=opener)


def reply(content, finish="stop"):
    return {"choices": [{"message": {"content": content}, "finish_reason": finish}]}


class CloudAITests(unittest.TestCase):
    def test_request_goes_to_the_chosen_https_service(self):
        opener, fake = fake_cloud(reply("```lua\nprint(2)\n```"))
        with fake:
            result = bloxbot_ai.suggest_fix("m", "print(1)\n", (URL + "/", KEY))
        self.assertEqual(result, "print(2)\n")
        request = opener.open.call_args.args[0]
        self.assertEqual(request.full_url, URL + "/chat/completions")
        self.assertEqual(request.unredirected_hdrs["Authorization"], "Bearer " + KEY)
        self.assertNotIn(KEY.encode(), request.data)

    def test_unsafe_settings_send_nothing(self):
        for url, key in (("http://example.test/v1", KEY), ("https://a@example.test", KEY),
                         ("https://example.test/?k=1", KEY), ("https://", KEY),
                         (URL, ""), (URL, "abc\r\nX: injected")):
            opener, fake = fake_cloud(reply("x"))
            with fake, self.assertRaises(bloxbot_ai.AIError):
                bloxbot_ai.explain_warnings("m", "print(1)", (url, key))
            opener.open.assert_not_called()

    def test_errors_never_show_the_key_or_server_text(self):
        for code in (302, 401, 429, 500):
            error = HTTPError(URL, code, "bad " + KEY, {}, None)
            _, fake = fake_cloud(error=error)
            with fake, self.assertRaises(bloxbot_ai.AIError) as caught:
                bloxbot_ai.explain_warnings("m", "print(1)", (URL, KEY))
            self.assertNotIn(KEY, str(caught.exception))

    def test_cut_or_broken_answers_are_rejected(self):
        for body in (reply("x", "length"), {"choices": []}, [], reply(None)):
            _, fake = fake_cloud(body)
            with fake, self.assertRaises(bloxbot_ai.AIError):
                bloxbot_ai.explain_warnings("m", "print(1)", (URL, KEY))


class CloudConsentTests(unittest.TestCase):
    def test_saying_no_sends_nothing(self):
        with tempfile.TemporaryDirectory() as folder:
            (Path(folder) / "a.lua").write_text("print(1)\n")
            window = object.__new__(BloxBotWindow)
            window._closing = window._ai_running = False
            values = {"ai_enabled": False, "ai_cloud": True, "selected_script": "a.lua",
                      "ai_model": "local", "ai_cloud_url": URL, "ai_cloud_model": "m", "ai_key": KEY}
            for name, value in values.items():
                setattr(window, name, MagicMock(get=MagicMock(return_value=value)))
            window.status = MagicMock()
            window._root = lambda: Path(folder).resolve()
            window._ai_context = lambda: ("f", "a.lua", "")
            with patch("bloxbot_desktop.messagebox") as box, \
                    patch("bloxbot_desktop.threading.Thread") as thread:
                box.askyesno.return_value = False
                window.ask_ai("explain")
            text = box.askyesno.call_args.args[1]
            self.assertIn("a.lua", text)
            self.assertIn("example.test", text)
            self.assertNotIn(KEY, text)
            thread.assert_not_called()


class StaleAnswerTests(unittest.TestCase):
    def _window(self, enabled, current):
        window = object.__new__(BloxBotWindow)
        window._closing = False
        window._ai_results = queue.Queue()
        window._ai_results.put(("fix", ("f", "a.lua", "old"), "new", None))
        window.ai_enabled = MagicMock(get=MagicMock(return_value=enabled))
        window.ai_cloud = MagicMock(get=MagicMock(return_value=False))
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
