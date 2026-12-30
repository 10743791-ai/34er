import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

import bloxbot_systems
from bloxbot_analysis import analyze_source
from bloxbot_desktop import BloxBotWindow

SYSTEM = bloxbot_systems.SYSTEMS[0]


class SystemTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name).resolve()

    def test_templates_are_server_only_and_raise_no_warnings(self):
        for system in bloxbot_systems.SYSTEMS:
            for item in system.files:
                self.assertTrue(item.path.startswith("ServerScriptService/"))
                self.assertNotIn('Instance.new("Remote', item.source)
                self.assertEqual(analyze_source(item.path, "Script", item.source)["findings"], [])

    def test_saves_all_files_and_creates_the_folder(self):
        paths = bloxbot_systems.save_system(self.root, SYSTEM, approved=True)
        for path, item in zip(paths, SYSTEM.files):
            self.assertEqual((self.root / path).read_bytes(), item.source.encode())

    def test_nothing_is_written_without_approval(self):
        with self.assertRaises(PermissionError):
            bloxbot_systems.save_system(self.root, SYSTEM)
        self.assertEqual(list(self.root.iterdir()), [])

    def test_existing_file_is_kept_and_nothing_else_is_created(self):
        second = self.root / SYSTEM.files[1].path
        second.parent.mkdir()
        second.write_text("mio")
        with self.assertRaises(FileExistsError):
            bloxbot_systems.save_system(self.root, SYSTEM, approved=True)
        self.assertEqual(second.read_text(), "mio")
        self.assertFalse((self.root / SYSTEM.files[0].path).exists())

    def test_failure_halfway_removes_what_this_run_created(self):
        real = bloxbot_systems.create_script
        calls = []

        def fail_second(*args, **kwargs):
            calls.append(1)
            if len(calls) == 2:
                raise OSError("disk full")
            return real(*args, **kwargs)

        with patch("bloxbot_systems.create_script", side_effect=fail_second):
            with self.assertRaises(OSError):
                bloxbot_systems.save_system(self.root, SYSTEM, approved=True)
        self.assertEqual(list(self.root.iterdir()), [])

    def test_saying_no_in_the_window_saves_nothing(self):
        window = object.__new__(BloxBotWindow)
        window._root = lambda: self.root
        window.status = MagicMock()
        with patch("bloxbot_desktop.messagebox") as box:
            box.askyesno.return_value = False
            window.save_generated(SYSTEM)
        self.assertEqual(list(self.root.iterdir()), [])


if __name__ == "__main__":
    unittest.main()
