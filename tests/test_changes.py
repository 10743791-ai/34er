import tempfile
import unittest
from pathlib import Path

from bloxbot_changes import apply_proposal, list_backups, make_diff, restore_backup


class BloxBotChangeTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        (self.root / "main.luau").write_text("print('old')\n", encoding="utf-8")

    def tearDown(self):
        self.temp.cleanup()

    def test_diff_shows_old_and_new_lines(self):
        diff = make_diff("main.luau", "old\n", "new\n")
        self.assertIn("-old", diff)
        self.assertIn("+new", diff)

    def test_apply_requires_explicit_approval(self):
        with self.assertRaises(PermissionError):
            apply_proposal(self.root, "main.luau", "print('new')\n")
        self.assertEqual((self.root / "main.luau").read_text(), "print('old')\n")

    def test_saved_content_is_verified_and_hash_returned(self):
        import hashlib
        proposed = "print('verified')\\n"
        result = apply_proposal(self.root, "main.luau", proposed, approved=True)
        self.assertEqual(result["sha256"], hashlib.sha256(proposed.encode("utf-8")).hexdigest())
        self.assertEqual((self.root / "main.luau").read_text(), proposed)

    def test_apply_creates_backup_and_changes_file(self):
        result = apply_proposal(self.root, "main.luau", "print('new')\n", approved=True)
        self.assertEqual((self.root / "main.luau").read_text(), "print('new')\n")
        self.assertTrue(Path(result["backup_file"]).is_file())
        self.assertEqual(len(list_backups(self.root)), 1)

    def test_restore_backup_recovers_previous_content(self):
        result = apply_proposal(self.root, "main.luau", "print('new')\n", approved=True)
        restored = restore_backup(self.root, result["backup_id"], approved=True)
        self.assertEqual(restored, "main.luau")
        self.assertEqual((self.root / "main.luau").read_text(), "print('old')\n")

    def test_rejects_path_traversal_and_non_luau(self):
        with self.assertRaises(ValueError):
            apply_proposal(self.root, "../outside.lua", "x", approved=True)
        with self.assertRaises(ValueError):
            apply_proposal(self.root, "notes.txt", "x", approved=True)

    def test_rejects_file_changed_after_diff_review(self):
        import hashlib
        reviewed = hashlib.sha256((self.root / "main.luau").read_bytes()).hexdigest()
        (self.root / "main.luau").write_text("changed elsewhere\\n", encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "changed after the diff was reviewed"):
            apply_proposal(
                self.root, "main.luau", "proposed\\n",
                approved=True, expected_original_sha256=reviewed
            )
        self.assertEqual((self.root / "main.luau").read_text(), "changed elsewhere\\n")

    def test_restore_requires_approval(self):
        result = apply_proposal(self.root, "main.luau", "changed\n", approved=True)
        with self.assertRaises(PermissionError):
            restore_backup(self.root, result["backup_id"])


if __name__ == "__main__":
    unittest.main()
