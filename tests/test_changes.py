import io
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import bloxbot_changes

from bloxbot_changes import (
    apply_proposal,
    create_script,
    list_backups,
    make_diff,
    preview_new_script,
    restore_backup,
)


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
        proposed = "print('verified')\n"
        result = apply_proposal(self.root, "main.luau", proposed, approved=True)
        self.assertEqual(result["sha256"], hashlib.sha256(proposed.encode("utf-8")).hexdigest())
        self.assertEqual((self.root / "main.luau").read_text(), proposed)

    def test_edit_rejects_file_that_grows_during_bounded_read(self):
        target = self.root / "main.luau"
        original_open = Path.open

        def larger_read(path, *args, **kwargs):
            if path == target and args and args[0] == "rb":
                return io.BytesIO(b"x" * 1_000_001)
            return original_open(path, *args, **kwargs)

        with patch.object(Path, "open", new=larger_read):
            with self.assertRaisesRegex(ValueError, "safety limit"):
                apply_proposal(
                    self.root, "main.luau", "print('new')\n", approved=True
                )

        self.assertEqual(target.read_text(encoding="utf-8"), "print('old')\n")
        self.assertEqual(list_backups(self.root), [])

    def test_apply_creates_backup_and_changes_file(self):
        result = apply_proposal(self.root, "main.luau", "print('new')\n", approved=True)
        self.assertEqual((self.root / "main.luau").read_text(), "print('new')\n")
        self.assertTrue(Path(result["backup_file"]).is_file())
        self.assertEqual(len(list_backups(self.root)), 1)

    def test_restore_preserves_replaced_content_as_an_undo_backup(self):
        result = apply_proposal(self.root, "main.luau", "print('new')\n", approved=True)
        restored = restore_backup(self.root, result["backup_id"], approved=True)
        self.assertEqual(restored, "main.luau")
        self.assertEqual((self.root / "main.luau").read_text(), "print('old')\n")

        backups = list_backups(self.root)
        self.assertEqual(len(backups), 2)
        undo_backup_id = backups[0].name
        restore_backup(self.root, undo_backup_id, approved=True)
        self.assertEqual((self.root / "main.luau").read_text(), "print('new')\n")

    def test_rejects_path_traversal_windows_paths_and_non_luau(self):
        for path in ("../outside.lua", "C:/outside.lua", r"C:\outside.lua", "notes.txt"):
            with self.subTest(path=path):
                with self.assertRaises(ValueError):
                    apply_proposal(self.root, path, "x", approved=True)

    def test_rejects_windows_ads_and_reserved_device_names(self):
        for path in (
            "main.lua:hidden.lua",
            "NUL.lua",
            "Folder/CON.notes.luau",
            "COM1.lua",
            "LPT9.luau",
        ):
            with self.subTest(path=path):
                with self.assertRaises(ValueError):
                    preview_new_script(self.root, path, "return {}")

    def test_rejects_file_changed_after_diff_review(self):
        import hashlib
        reviewed = hashlib.sha256((self.root / "main.luau").read_bytes()).hexdigest()
        (self.root / "main.luau").write_text("changed elsewhere\n", encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "changed after the diff was reviewed"):
            apply_proposal(
                self.root, "main.luau", "proposed\n",
                approved=True, expected_original_sha256=reviewed
            )
        self.assertEqual((self.root / "main.luau").read_text(), "changed elsewhere\n")

    def test_new_script_preview_and_create(self):
        (self.root / "Folder").mkdir()
        preview = preview_new_script(self.root, "Folder/New.server.lua", "print('hello')\n")
        self.assertIn("/dev/null", preview["diff"])
        result = create_script(self.root, "Folder/New.server.lua", "print('hello')\n", approved=True)
        self.assertEqual(result["target"], "Folder/New.server.lua")
        self.assertEqual((self.root / "Folder/New.server.lua").read_text(), "print('hello')\n")

    def test_new_script_requires_approval_and_never_overwrites(self):
        with self.assertRaises(PermissionError):
            create_script(self.root, "fresh.lua", "print('x')")
        with self.assertRaises(FileExistsError):
            create_script(self.root, "main.luau", "overwrite", approved=True)
        self.assertEqual((self.root / "main.luau").read_text(), "print('old')\n")

    def test_new_script_rejects_unsafe_paths_and_stale_review(self):
        import hashlib
        content = "print('safe')\n"
        digest = hashlib.sha256(content.encode()).hexdigest()
        with self.assertRaises(ValueError):
            preview_new_script(self.root, "../outside.lua", content)
        with self.assertRaises(ValueError):
            preview_new_script(self.root, "bad.txt", content)
        with self.assertRaises(ValueError):
            create_script(
                self.root, "new.lua", "changed",
                approved=True, expected_proposed_sha256=digest
            )

    def test_restore_rejects_corrupt_backup_without_changing_target(self):
        result = apply_proposal(self.root, "main.luau", "print('current')\n", approved=True)
        backup_file = Path(result["backup_file"])
        backup_file.write_bytes(b"\xff\xfe\x00")
        before = (self.root / "main.luau").read_text(encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "not valid UTF-8"):
            restore_backup(self.root, result["backup_id"], approved=True)
        self.assertEqual((self.root / "main.luau").read_text(encoding="utf-8"), before)


    def test_restore_does_not_overwrite_a_concurrent_edit(self):
        result = apply_proposal(
            self.root, "main.luau", "print('current')\n", approved=True
        )
        original_store_backup = bloxbot_changes._store_backup

        def store_backup_then_edit(root, relative, content):
            backup_result = original_store_backup(root, relative, content)
            (Path(root) / relative).write_text(
                "changed by another editor\n", encoding="utf-8"
            )
            return backup_result

        with patch(
            "bloxbot_changes._store_backup",
            side_effect=store_backup_then_edit,
        ):
            with self.assertRaisesRegex(ValueError, "changed during restore"):
                restore_backup(self.root, result["backup_id"], approved=True)

        self.assertEqual(
            (self.root / "main.luau").read_text(encoding="utf-8"),
            "changed by another editor\n",
        )

    def test_restore_removes_new_target_if_verification_fails(self):
        result = apply_proposal(
            self.root, "main.luau", "print('current')\n", approved=True
        )
        target = self.root / "main.luau"
        target.unlink()
        original_read = bloxbot_changes._read_limited

        def read_corrupt_restored_file(path, limit, description):
            if description == "Restored file":
                return b"corrupt"
            return original_read(path, limit, description)

        with patch(
            "bloxbot_changes._read_limited",
            side_effect=read_corrupt_restored_file,
        ):
            with self.assertRaisesRegex(OSError, "Restored content verification failed"):
                restore_backup(self.root, result["backup_id"], approved=True)
        self.assertFalse(target.exists())

    def test_restore_rejects_a_modified_valid_utf8_backup(self):
        result = apply_proposal(
            self.root, "main.luau", "print('current')\n", approved=True
        )
        backup_file = Path(result["backup_file"])
        backup_file.write_text(
            "tampered but valid UTF-8\n", encoding="utf-8"
        )
        before = (self.root / "main.luau").read_text(encoding="utf-8")

        with self.assertRaisesRegex(ValueError, "integrity verification failed"):
            restore_backup(self.root, result["backup_id"], approved=True)

        self.assertEqual(
            (self.root / "main.luau").read_text(encoding="utf-8"),
            before,
        )

    def test_restore_requires_approval(self):
        result = apply_proposal(self.root, "main.luau", "changed\n", approved=True)
        with self.assertRaises(PermissionError):
            restore_backup(self.root, result["backup_id"])


if __name__ == "__main__":
    unittest.main()
