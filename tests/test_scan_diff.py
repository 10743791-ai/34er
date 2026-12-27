import unittest

from bloxbot_scan_diff import build_script_index, compare_script_indexes


class StudioScanDiffTests(unittest.TestCase):
    def test_first_scan_establishes_baseline(self):
        current = build_script_index(
            [{"path": "Server.Main", "class_name": "Script", "sha256": "a" * 64}],
            [{"path": "Starter.Client", "class_name": "LocalScript", "reason": "read_error"}],
        )
        result = compare_script_indexes(None, current)
        self.assertFalse(result["available"])
        self.assertEqual(result["baseline_scripts"], 2)
        self.assertEqual(result["items"], [])

    def test_detects_added_removed_modified_unchanged_unavailable_and_recovered(self):
        previous = {
            "A": {"status": "analysed", "sha256": "a", "class_name": "Script"},
            "B": {"status": "analysed", "sha256": "b", "class_name": "Script"},
            "C": {"status": "analysed", "sha256": "c", "class_name": "Script"},
            "D": {"status": "skipped", "sha256": None, "class_name": "LocalScript"},
            "E": {"status": "analysed", "sha256": "e", "class_name": "Script"},
        }
        current = build_script_index(
            [
                {"path": "A", "class_name": "Script", "sha256": "a"},
                {"path": "B", "class_name": "Script", "sha256": "changed"},
                {"path": "D", "class_name": "LocalScript", "sha256": "d"},
            ],
            [
                {"path": "E", "class_name": "Script", "reason": "read_error"},
                {"path": "F", "class_name": "Script", "reason": "script_too_large"},
            ],
        )
        result = compare_script_indexes(previous, current)
        self.assertTrue(result["available"])
        self.assertEqual(result["counts"], {
            "added": 1,
            "removed": 1,
            "modified": 1,
            "unchanged": 1,
            "unavailable": 1,
            "recovered": 1,
        })
        self.assertEqual(
            {item["path"]: item["status"] for item in result["items"]},
            {
                "B": "modified",
                "C": "removed",
                "D": "recovered",
                "E": "unavailable",
                "F": "added",
            },
        )
        self.assertEqual(
            next(item["reason"] for item in result["items"] if item["path"] == "F"),
            "script_too_large",
        )

    def test_builds_only_hash_metadata_and_does_not_keep_source(self):
        source = "print('must not be stored')"
        scripts = [{
            "path": "Server.Main",
            "class_name": "Script",
            "sha256": "f" * 64,
            "source": source,
        }]
        index = build_script_index(scripts, [])
        self.assertEqual(index["Server.Main"]["sha256"], "f" * 64)
        self.assertNotIn("source", index["Server.Main"])
        self.assertNotIn(source, repr(index))


if __name__ == "__main__":
    unittest.main()
