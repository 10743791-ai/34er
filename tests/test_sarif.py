import json
import unittest

from bloxbot_sarif import prepare_project_sarif_export, prepare_sarif_export


class SarifExportTests(unittest.TestCase):
    def test_exports_rules_levels_paths_lines_and_fingerprints(self):
        report = {
            "ok": True,
            "place_id": 123,
            "token": "private-token",
            "scripts": [{
                "path": "ServerScriptService\\Main Script",
                "class_name": "Script",
                "sha256": "a" * 64,
                "source": "private source",
                "findings": [
                    {"code": "possible-busy-loop", "severity": "warning", "line": 7,
                     "message": "Possible loop without a yield."},
                    {"code": "todo-marker", "severity": "info", "line": 12,
                     "message": "Review this TODO."},
                ],
            }],
        }
        result = prepare_sarif_export(report)
        run = result["runs"][0]
        findings = run["results"]

        self.assertEqual(result["version"], "2.1.0")
        self.assertEqual(len(run["tool"]["driver"]["rules"]), 2)
        self.assertEqual(findings[0]["level"], "warning")
        self.assertEqual(findings[0]["locations"][0]["physicalLocation"]["region"]["startLine"], 7)
        self.assertEqual(findings[0]["locations"][0]["physicalLocation"]["artifactLocation"]["uri"],
                         "ServerScriptService/Main%20Script")
        self.assertEqual(findings[1]["level"], "note")
        self.assertEqual(run["properties"]["sourceCodeIncluded"], False)
        fingerprints = findings[0]["partialFingerprints"]
        self.assertEqual(set(fingerprints), {"bloxbot/findingFingerprint"})
        self.assertNotIn("primaryLocationLineHash", fingerprints)
        fingerprint = fingerprints["bloxbot/findingFingerprint"]
        self.assertEqual(len(fingerprint), 64)

        serialized = json.dumps(result)
        for private_value in ("private-token", "private source", "place_id", "a" * 64):
            self.assertNotIn(private_value, serialized)

    def test_fingerprint_is_stable_and_changes_with_location(self):
        def export(line):
            return prepare_sarif_export({
                "ok": True,
                "scripts": [{"path": "Server.Main", "findings": [
                    {"code": "legacy-wait", "severity": "info", "line": line,
                     "message": "Use task.wait."}
                ]}],
            })["runs"][0]["results"][0]["partialFingerprints"]["bloxbot/findingFingerprint"]

        self.assertEqual(export(4), export(4))
        self.assertNotEqual(export(4), export(5))

    def test_reuses_rule_definition_for_multiple_findings(self):
        report = {"ok": True, "scripts": [
            {"path": "A", "findings": [
                {"code": "legacy-wait", "severity": "info", "line": 1, "message": "Use task.wait."}]},
            {"path": "B", "findings": [
                {"code": "legacy-wait", "severity": "info", "line": 4, "message": "Use task.wait."}]},
        ]}
        run = prepare_sarif_export(report)["runs"][0]
        self.assertEqual(len(run["tool"]["driver"]["rules"]), 1)
        self.assertEqual(len(run["results"]), 2)

    def test_empty_scan_exports_valid_empty_run(self):
        result = prepare_sarif_export({"ok": True, "scripts": []})
        self.assertEqual(result["runs"][0]["results"], [])
        self.assertEqual(result["runs"][0]["tool"]["driver"]["rules"], [])

    def test_invalid_lines_fall_back_to_line_one(self):
        report = {"ok": True, "scripts": [{"path": "ModuleScript", "findings": [
            {"code": "new-rule", "severity": "unexpected", "line": True, "message": "Review this."}]}]}
        finding = prepare_sarif_export(report)["runs"][0]["results"][0]
        self.assertEqual(finding["level"], "note")
        self.assertEqual(finding["locations"][0]["physicalLocation"]["region"]["startLine"], 1)


    def test_exports_local_project_scan_with_relative_paths_only(self):
        project_scan = {
            "read_only": True,
            "root": "C:/Users/Person/PrivateGame",
            "analysis": [{
                "path": "ServerScriptService\\Main.server.lua",
                "class_name": "Script file",
                "language": "Python",
                "sha256": "private-hash",
                "source": "private code",
                "findings": [{
                    "code": "legacy-wait",
                    "severity": "info",
                    "line": 3,
                    "message": "Consider task.wait().",
                }],
            }],
        }
        result = prepare_project_sarif_export(project_scan)
        run = result["runs"][0]
        finding = run["results"][0]
        self.assertEqual(run["properties"]["analysisScope"], "local-project-folder")
        self.assertFalse(run["properties"]["locationsUseRobloxExplorerPaths"])
        self.assertTrue(run["properties"]["locationsUseLocalProjectPaths"])
        self.assertEqual(finding["properties"]["language"], "Python")
        self.assertEqual(
            finding["locations"][0]["physicalLocation"]["artifactLocation"]["uri"],
            "ServerScriptService/Main.server.lua",
        )
        serialized = json.dumps(result)
        for private_value in ("C:/Users/Person", "private-hash", "private code"):
            self.assertNotIn(private_value, serialized)

    def test_local_project_export_rejects_absolute_and_traversal_paths(self):
        for path in ("C:/private/script.lua", "C:private.lua", r"\\server\share\script.lua", "/private/script.lua", "../outside.lua", "folder//script.lua", "folder/./script.lua", "bad\x00name.lua"):
            with self.subTest(path=path):
                with self.assertRaises(ValueError):
                    prepare_project_sarif_export({
                        "read_only": True,
                        "analysis": [{"path": path, "findings": []}],
                    })

    def test_local_project_export_requires_read_only_scan(self):
        with self.assertRaises(ValueError):
            prepare_project_sarif_export({"analysis": []})

    def test_rejects_incomplete_or_malformed_reports(self):
        invalid = (None, [], {}, {"ok": False, "scripts": []}, {"ok": True, "scripts": {}},
                   {"ok": True, "scripts": ["bad-entry"]},
                   {"ok": True, "scripts": [{"path": "A", "findings": [None]}]})
        for value in invalid:
            with self.subTest(value=value):
                with self.assertRaises(ValueError):
                    prepare_sarif_export(value)



    def test_exports_spanish_risk_fields_and_sorts_high_before_medium(self):
        report = {"ok": True, "scripts": [{
            "path": "Main.lua", "findings": [
                {"code": "network-request", "severity": "info", "nivel": "medio",
                 "titulo": "Conexión a internet", "explicacion": "Puede traer datos.",
                 "que_revisar": "Revisa el destino.", "line": 2, "message": "HTTP request."},
                {"code": "require-asset", "severity": "warning", "nivel": "alto",
                 "titulo": "Carga un módulo externo", "explicacion": "Carga un asset.",
                 "que_revisar": "Verifica su origen.", "line": 1, "message": "Numeric require."},
            ],
        }]}
        results = prepare_sarif_export(report)["runs"][0]["results"]
        self.assertEqual([item["level"] for item in results], ["error", "warning"])
        properties = results[0]["properties"]
        self.assertEqual(properties["nivel"], "alto")
        self.assertEqual(properties["titulo"], "Carga un módulo externo")
        self.assertEqual(properties["explicacion"], "Carga un asset.")
        self.assertEqual(properties["que_revisar"], "Verifica su origen.")

if __name__ == "__main__":
    unittest.main()
