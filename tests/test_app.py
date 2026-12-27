import json
import tempfile
import threading
import unittest
from pathlib import Path
from urllib.request import urlopen, Request
from urllib.error import HTTPError
from http.server import ThreadingHTTPServer

import app
from bloxbot_scan import scan_project


class BloxBotHTTPTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = ThreadingHTTPServer(("127.0.0.1", 0), app.Handler)
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()
        cls.base = f"http://127.0.0.1:{cls.server.server_port}"

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()

    def post(self, body, content_type="application/json"):
        request = Request(self.base + "/heartbeat", data=body,
                          headers={"Content-Type": content_type}, method="POST")
        return urlopen(request)

    def test_health_endpoint(self):
        with urlopen(self.base + "/health") as response:
            data = json.loads(response.read())
        self.assertEqual(data["app"], "BloxBot")
        self.assertEqual(data["status"], "running")
        self.assertFalse(data["write_access"])

    def test_heartbeat_marks_studio_connected(self):
        with self.post(b'{"studio_version":"test"}') as response:
            self.assertEqual(response.status, 200)
        with urlopen(self.base + "/health") as response:
            data = json.loads(response.read())
        self.assertTrue(data["studio_connected"])
        self.assertEqual(data["studio_version"], "test")


    def test_heartbeat_reports_place_metadata(self):
        payload = json.dumps({
            "studio_version": "test",
            "place_id": 123,
            "game_id": 456,
            "place_version": 7
        }).encode("utf-8")
        with self.post(payload) as response:
            self.assertEqual(response.status, 200)
        with urlopen(self.base + "/health") as response:
            data = json.loads(response.read())
        self.assertEqual(data["place_id"], 123)
        self.assertEqual(data["game_id"], 456)
        self.assertEqual(data["place_version"], 7)

    def test_invalid_place_metadata_rejected(self):
        payload = b'{"place_id":"not-a-number"}'
        with self.assertRaises(HTTPError) as error:
            self.post(payload)
        self.assertEqual(error.exception.code, 400)
\n    def test_invalid_json_rejected(self):
        with self.assertRaises(HTTPError) as error:
            self.post(b"{bad")
        self.assertEqual(error.exception.code, 400)

    def test_wrong_content_type_rejected(self):
        with self.assertRaises(HTTPError) as error:
            self.post(b"hello", "text/plain")
        self.assertEqual(error.exception.code, 415)

    def test_unknown_route_is_404(self):
        with self.assertRaises(HTTPError) as error:
            urlopen(self.base + "/missing")
        self.assertEqual(error.exception.code, 404)


class BloxBotScannerTests(unittest.TestCase):
    def test_finds_luau_and_exact_duplicates_without_writing(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            (root / "one.lua").write_text("print('hello')", encoding="utf-8")
            (root / "two.luau").write_text("print('hello')", encoding="utf-8")
            (root / "not_script.txt").write_text("ignore", encoding="utf-8")
            result = scan_project(root)
            self.assertEqual(result["script_count"], 2)
            self.assertEqual(len(result["duplicate_groups"]), 1)
            self.assertTrue(result["read_only"])
            self.assertTrue((root / "not_script.txt").exists())

    def test_skips_hidden_and_git_folders(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            (root / ".hidden").mkdir()
            (root / ".hidden" / "secret.lua").write_text("x", encoding="utf-8")
            (root / ".git").mkdir()
            (root / ".git" / "internal.lua").write_text("x", encoding="utf-8")
            (root / "main.luau").write_text("print('ok')", encoding="utf-8")
            result = scan_project(root)
            self.assertEqual(result["scripts"], ["main.luau"])


if __name__ == "__main__":
    unittest.main()
