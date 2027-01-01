import json
import queue
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

import bloxbot_ai
import bloxbot_memory
from bloxbot_desktop import BloxBotWindow
from bloxbot_scan import scan_project


class Value:
    def __init__(self, value):
        self.value = value

    def get(self):
        return self.value


class Base(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name).resolve()


class MemoryTests(Base):
    def test_notes_are_saved_listed_and_deleted(self):
        self.assertEqual(bloxbot_memory.load_notes(self.root), [])
        self.assertFalse((self.root / bloxbot_memory.MEMORY_FILE).exists())
        bloxbot_memory.add_note(self.root, "  la moneda\n es Monedas ")
        bloxbot_memory.add_note(self.root, "otra")
        bloxbot_memory.delete_note(self.root, 1)
        self.assertEqual(bloxbot_memory.load_notes(self.root), ["la moneda es Monedas"])

    def test_bad_notes_are_not_saved(self):
        for text in ("", "x" * 301, "mi clave sk-" + "a" * 30):
            with self.assertRaises(ValueError):
                bloxbot_memory.add_note(self.root, text)
        self.assertEqual(list(self.root.iterdir()), [])

    def test_damaged_file_is_not_overwritten(self):
        path = self.root / bloxbot_memory.MEMORY_FILE
        path.write_text("roto")
        with self.assertRaises(ValueError):
            bloxbot_memory.add_note(self.root, "nueva")
        self.assertEqual(path.read_text(), "roto")

    def test_summary_has_names_and_warnings_but_no_code(self):
        (self.root / "A.lua").write_text("local secreto = 1\n")
        (self.root / "Z.lua").write_text("while true do\nend\n")
        summary = bloxbot_memory.project_summary(scan_project(self.root))
        self.assertLess(summary.index("Z.lua"), summary.index("A.lua"))
        self.assertIn("línea 1", summary)
        self.assertNotIn("secreto", summary)

    def test_large_project_summary_is_capped(self):
        scan = {"scripts": [f"carpeta/Script{i:04}.lua" for i in range(1000)]}
        summary = bloxbot_memory.project_summary(scan)
        self.assertIn("que no caben", summary)
        self.assertLess(len(summary), bloxbot_memory.MAX_SUMMARY_CHARS + 60)


class AssistantTests(Base):
    def window(self, cloud=True, send=False):
        window = object.__new__(BloxBotWindow)
        window._closing = window._ai_running = False
        window.ai_cloud, window.ai_enabled = Value(cloud), Value(not cloud)
        window.ai_cloud_url = Value("https://ia.example/v1")
        window.ai_cloud_model, window.ai_model = Value("m"), Value("m")
        window.ai_key = Value("clave-de-prueba")
        window.folder = Value(str(self.root))
        window._root = lambda: self.root
        window._ai_results = queue.Queue()
        window.status, window.root = MagicMock(), MagicMock()
        window._assistant_answer = MagicMock()
        window._write, window.toggle_ai = MagicMock(), MagicMock()
        window.confirm_send = MagicMock(return_value=send)
        window._last_project_scan = {"root": str(self.root), "scripts": ["A.lua"]}
        return window

    def test_cloud_preview_is_what_would_leave_and_no_means_no(self):
        bloxbot_memory.add_note(self.root, "NOTA-1")
        window = self.window(send=False)
        with patch("bloxbot_desktop.threading.Thread") as thread:
            window.ask_project(self.root, "¿qué hago?", True, True, False)
        thread.assert_not_called()
        shown = window.confirm_send.call_args.args[2]
        for text in ("NOTA-1", "A.lua", "¿qué hago?"):
            self.assertIn(text, shown)

    def test_sent_text_matches_preview_and_key_is_not_in_it(self):
        bloxbot_memory.add_note(self.root, "NOTA-1")
        window = self.window(send=True)
        answer = {"choices": [{"message": {"content": "hola"}, "finish_reason": "stop"}]}
        with patch("bloxbot_ai._post_cloud", return_value=answer) as post, \
                patch("bloxbot_desktop.threading.Thread") as thread:
            window.ask_project(self.root, "p", False, False, False)
            window._run_assistant(*thread.call_args.kwargs["args"])
        sent = post.call_args.args[2]["messages"]
        self.assertEqual(sent[-1]["content"], window.confirm_send.call_args.args[2])
        self.assertNotIn("NOTA-1", json.dumps(sent))
        self.assertNotIn("clave-de-prueba", json.dumps(sent))
        self.assertEqual(window._ai_results.get_nowait()[2], "hola")
        # Nothing about the question or answer was stored.
        self.assertNotIn("hola", (self.root / bloxbot_memory.MEMORY_FILE).read_text())

    def test_scan_from_another_folder_is_not_used(self):
        window = self.window(cloud=False)
        window._last_project_scan = {"root": "/otra", "scripts": ["X.lua"]}
        with patch("bloxbot_desktop.threading.Thread") as thread, \
                patch("bloxbot_desktop.messagebox") as box:
            window.ask_project(self.root, "p", True, True, False)
        thread.assert_not_called()
        box.showerror.assert_called_once()

    def test_question_is_required(self):
        with self.assertRaises(bloxbot_ai.AIError):
            bloxbot_ai.assistant_messages("  ")


if __name__ == "__main__":
    unittest.main()
