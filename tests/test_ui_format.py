import unittest

from bloxbot_ui_format import format_project_scan


class ProjectScanFormatterTests(unittest.TestCase):
    def test_empty_project_formats_readable_report(self):
        text = format_project_scan({
            "root": "C:/Project",
            "script_count": 0,
            "total_source_bytes": 0,
            "scan_limit_reached": False,
            "scan_limits": {
                "max_scripts": 5000,
                "max_total_source_bytes": 50 * 1024 * 1024,
            },
            "scripts": [],
            "finding_counts": {"warning": 0, "info": 0},
            "analysis": [],
            "truncated_finding_count": 0,
            "duplicate_groups": [],
            "skipped_large_files": [],
            "unreadable_files": [],
        })
        self.assertIn("Scripts Luau encontrados: 0", text)
        self.assertIn("No se encontraron archivos .lua o .luau.", text)
        self.assertIn("No se encontraron avisos automáticos.", text)
        self.assertIn("El análisis es de solo lectura", text)

    def test_project_formatter_limits_displayed_hints(self):
        analysis = [{
            "path": "ServerScriptService.Main",
            "findings": [
                {
                    "severity": "warning",
                    "line": 12,
                    "message": "Review this loop.",
                }
            ],
        }]
        text = format_project_scan({
            "root": "C:/Project",
            "script_count": 1,
            "total_source_bytes": 12,
            "scan_limit_reached": True,
            "scan_limits": {
                "max_scripts": 5000,
                "max_total_source_bytes": 50 * 1024 * 1024,
            },
            "scripts": ["ServerScriptService.Main.luau"],
            "finding_counts": {"warning": 1, "info": 0},
            "analysis": analysis,
            "truncated_finding_count": 0,
            "duplicate_groups": [],
            "skipped_large_files": [],
            "unreadable_files": [],
        })
        self.assertIn("[WARNING] ServerScriptService.Main:12", text)
        self.assertIn("Review this loop.", text)
        self.assertIn("Bytes de código leídos: 12", text)
        self.assertIn("LÍMITE DE SEGURIDAD ALCANZADO", text)


if __name__ == "__main__":
    unittest.main()
