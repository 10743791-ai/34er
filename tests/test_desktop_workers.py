"""Desktop worker threads must always deliver a result, even on unexpected errors.

A worker that dies without queueing a result leaves its *_running flag set
forever, permanently disabling the feature and spinning the poll loop.
"""
import queue
import types
import unittest
from http.client import IncompleteRead
from unittest.mock import patch

try:
    import bloxbot_desktop
except ImportError:
    bloxbot_desktop = None


@unittest.skipUnless(bloxbot_desktop is not None, "tkinter is not available")
class DesktopWorkerTests(unittest.TestCase):
    def test_connection_worker_survives_unexpected_errors(self):
        stub = types.SimpleNamespace(_connection_results=queue.Queue())
        with patch.object(bloxbot_desktop, "urlopen", side_effect=IncompleteRead(b"")):
            bloxbot_desktop.BloxBotWindow._fetch_connection_status(stub)
        result = stub._connection_results.get_nowait()
        self.assertIn("OFFLINE", result)

    def test_studio_scan_worker_survives_unexpected_errors(self):
        stub = types.SimpleNamespace(_studio_scan_results=queue.Queue())
        with patch.object(bloxbot_desktop, "urlopen", side_effect=IncompleteRead(b"")):
            bloxbot_desktop.BloxBotWindow._fetch_studio_scan(stub)
        status, message = stub._studio_scan_results.get_nowait()
        self.assertEqual(status, "error")
        self.assertIn("Could not load Studio scan", message)

    def test_report_export_worker_survives_unexpected_errors(self):
        stub = types.SimpleNamespace(_export_results=queue.Queue())
        with patch.object(bloxbot_desktop, "urlopen", side_effect=IncompleteRead(b"")):
            bloxbot_desktop.BloxBotWindow._write_studio_report_export(stub, "unused.json")
        status, message = stub._export_results.get_nowait()
        self.assertEqual(status, "error")
        self.assertIn("Export failed", message)

    def test_sarif_export_worker_survives_unexpected_errors(self):
        stub = types.SimpleNamespace(_sarif_export_results=queue.Queue())
        with patch.object(bloxbot_desktop, "urlopen", side_effect=IncompleteRead(b"")):
            bloxbot_desktop.BloxBotWindow._write_studio_sarif_export(stub, "unused.sarif")
        status, message = stub._sarif_export_results.get_nowait()
        self.assertEqual(status, "error")
        self.assertIn("SARIF export failed", message)

    def test_project_sarif_worker_survives_unexpected_errors(self):
        stub = types.SimpleNamespace(_project_sarif_export_results=queue.Queue())
        with patch.object(
            bloxbot_desktop, "prepare_project_sarif_export",
            side_effect=IncompleteRead(b""),
        ):
            bloxbot_desktop.BloxBotWindow._write_project_sarif_export(stub, {}, "unused.sarif")
        status, message = stub._project_sarif_export_results.get_nowait()
        self.assertEqual(status, "error")
        self.assertIn("Project SARIF export failed", message)


if __name__ == "__main__":
    unittest.main()
