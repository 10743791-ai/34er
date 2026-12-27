import json
import threading
import unittest
from urllib.request import urlopen, Request
from urllib.error import HTTPError
from http.server import ThreadingHTTPServer

import app


class BloxBotTests(unittest.TestCase):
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

    def test_health_endpoint(self):
        with urlopen(self.base + "/health") as response:
            data = json.loads(response.read())
        self.assertEqual(data["app"], "BloxBot")
        self.assertEqual(data["status"], "running")
        self.assertFalse(data["studio_connected"])

    def test_heartbeat_marks_studio_connected(self):
        request = Request(
            self.base + "/heartbeat",
            data=b'{"studio_version":"test"}',
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urlopen(request) as response:
            self.assertEqual(response.status, 200)
        with urlopen(self.base + "/health") as response:
            data = json.loads(response.read())
        self.assertTrue(data["studio_connected"])

    def test_unknown_route_is_404(self):
        with self.assertRaises(HTTPError) as error:
            urlopen(self.base + "/missing")
        self.assertEqual(error.exception.code, 404)


if __name__ == "__main__":
    unittest.main()
