"""Static safety-contract checks for the Roblox Studio bridge.

These checks confirm that the plugin source keeps the reviewed cancellation
and stale-response guards. They do not replace testing inside Roblox Studio.
"""
import unittest
from pathlib import Path


PLUGIN_PATH = Path(__file__).resolve().parents[1] / "roblox-plugin" / "BloxBotBridge.lua"


class StudioPluginSafetyContractTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.source = PLUGIN_PATH.read_text(encoding="utf-8")

    def test_heartbeat_replies_are_scoped_to_connection_generation(self):
        self.assertIn("local function sendHeartbeat(expectedGeneration)", self.source)
        self.assertIn(
            "if not running or connectionGeneration ~= expectedGeneration then\n"
            "        return nil\n"
            "    end",
            self.source,
        )
        self.assertIn("local success = sendHeartbeat(myGeneration)", self.source)
        self.assertIn("if success == nil then\n                break", self.source)

    def test_disconnect_requests_active_scan_cancellation(self):
        self.assertIn("if scanBusy then\n        scanCancellationRequested = true", self.source)
        self.assertIn("scanCancellationRequested = false", self.source)
        self.assertIn("local function assertScanActive()", self.source)
        self.assertIn("or connectionGeneration ~= scanConnectionGeneration then", self.source)
        self.assertIn("assertScanActive()\n            if #chunkItems == 0 then", self.source)

    def test_scan_checks_cancellation_before_completion(self):
        self.assertIn(
            "assertScanActive()\n        local completed, completeError = requestJson(SCAN_COMPLETE_URL",
            self.source,
        )
        self.assertIn("cancelScan(scanId, token)", self.source)

    def test_plugin_keeps_scan_read_only_and_avoids_item_copying(self):
        self.assertIn("local ScriptEditorService", self.source)
        self.assertNotIn("SetEditorSource", self.source)
        self.assertNotIn("instance:Destroy()", self.source)
        self.assertNotIn("script.Source =", self.source)
        self.assertIn("table.insert(chunkItems, item)", self.source)
        self.assertIn("table.remove(chunkItems)", self.source)

    def test_scan_is_limited_to_project_services_not_studio_internals(self):
        self.assertIn("local function getProjectDescendants()", self.source)
        self.assertIn('"ServerScriptService"', self.source)
        self.assertIn("local descendants = getProjectDescendants()", self.source)
        self.assertNotIn("game:GetDescendants()", self.source)


if __name__ == "__main__":
    unittest.main()
