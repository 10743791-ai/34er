import json
import threading
import unittest
from urllib.error import HTTPError
from urllib.request import Request, urlopen
from http.server import ThreadingHTTPServer
import time

import app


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

    def setUp(self):
        with app.STATE_LOCK:
            app.STATE.update({
                "last_heartbeat": None,
                "last_heartbeat_monotonic": None,
                "studio_version": None,
                "place_id": None,
                "game_id": None,
                "place_version": None,
            })

    def post(self, body, content_type="application/json"):
        request = Request(
            self.base + "/heartbeat",
            data=body,
            headers={"Content-Type": content_type},
            method="POST",
        )
        return urlopen(request, timeout=2)

    def read_health(self):
        with urlopen(self.base + "/health", timeout=2) as response:
            return json.loads(response.read())

    def test_health_endpoint_is_read_only(self):
        data = self.read_health()
        self.assertEqual(data["app"], "BloxBot")
        self.assertEqual(data["status"], "running")
        self.assertFalse(data["write_access"])
        self.assertFalse(data["studio_connected"])
        self.assertIsNone(data["heartbeat_age_seconds"])

    def test_valid_heartbeat_updates_connection_and_metadata(self):
        payload = {
            "studio_version": "Roblox Studio test",
            "place_id": 123,
            "game_id": 456,
            "place_version": 7,
        }
        with self.post(json.dumps(payload).encode("utf-8")) as response:
            self.assertEqual(response.status, 200)

        data = self.read_health()
        self.assertTrue(data["studio_connected"])
        self.assertEqual(data["studio_version"], payload["studio_version"])
        self.assertEqual(data["place_id"], 123)
        self.assertEqual(data["game_id"], 456)
        self.assertEqual(data["place_version"], 7)
        self.assertLessEqual(data["heartbeat_age_seconds"], 2)

    def test_connection_expires_after_timeout(self):
        with app.STATE_LOCK:
            app.STATE["last_heartbeat_monotonic"] = time.monotonic() - app.HEARTBEAT_TIMEOUT_SECONDS - 1
        self.assertFalse(app.studio_is_connected())

    def test_rejects_malformed_json(self):
        with self.assertRaises(HTTPError) as error:
            self.post(b"{bad")
        self.assertEqual(error.exception.code, 400)

    def test_rejects_non_object_json(self):
        with self.assertRaises(HTTPError) as error:
            self.post(b"[]")
        self.assertEqual(error.exception.code, 400)

    def test_rejects_invalid_or_boolean_ids(self):
        for body in (b'{"place_id":"12"}', b'{"place_id":true}', b'{"place_id":-1}'):
            with self.subTest(body=body):
                with self.assertRaises(HTTPError) as error:
                    self.post(body)
                self.assertEqual(error.exception.code, 400)

    def test_rejects_non_text_studio_version(self):
        with self.assertRaises(HTTPError) as error:
            self.post(b'{"studio_version":12}')
        self.assertEqual(error.exception.code, 400)

    def test_rejects_duplicate_json_keys(self):
        with self.assertRaises(HTTPError) as error:
            self.post(b'{"place_id":1,"place_id":2}')
        self.assertEqual(error.exception.code, 400)

    def test_rejects_wrong_content_type(self):
        with self.assertRaises(HTTPError) as error:
            self.post(b"hello", "text/plain")
        self.assertEqual(error.exception.code, 415)

    def test_rejects_oversized_body(self):
        with self.assertRaises(HTTPError) as error:
            self.post(b" " * (app.MAX_BODY_BYTES + 1))
        self.assertEqual(error.exception.code, 413)

    def test_unknown_route_is_404(self):
        with self.assertRaises(HTTPError) as error:
            urlopen(self.base + "/missing", timeout=2)
        self.assertEqual(error.exception.code, 404)


if __name__ == "__main__":
    unittest.main()
