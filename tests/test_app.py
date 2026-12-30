import json
import threading
import unittest
from urllib.error import HTTPError
from urllib.request import Request, urlopen
from http.server import ThreadingHTTPServer
from unittest.mock import patch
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
        with app.SCAN_LOCK:
            app.ACTIVE_SCAN = None
            app.LATEST_SCAN = None
            app.PREVIOUS_SCAN_INDEX = None

    def post_path(self, path, data, content_type="application/json", extra_headers=None):
        body = data if isinstance(data, bytes) else json.dumps(data).encode("utf-8")
        headers = {"Content-Type": content_type}
        if extra_headers:
            headers.update(extra_headers)
        request = Request(
            self.base + path,
            data=body,
            headers=headers,
            method="POST",
        )
        return urlopen(request, timeout=3)

    def post(self, body, content_type="application/json"):
        return self.post_path("/heartbeat", body, content_type)

    def read_health(self):
        with urlopen(self.base + "/health", timeout=2) as response:
            return json.loads(response.read())

    def start_scan(self):
        with self.post_path("/studio/scan/start", {
            "studio_version": "test-plugin",
            "place_id": 123,
            "game_id": 456,
            "place_version": 7,
        }) as response:
            return json.loads(response.read())

    def test_health_endpoint_is_read_only(self):
        data = self.read_health()
        self.assertEqual(data["app"], "BloxBot")
        self.assertEqual(data["status"], "running")
        self.assertFalse(data["write_access"])
        self.assertFalse(data["studio_connected"])
        self.assertIsNone(data["heartbeat_age_seconds"])

    def test_rejects_non_local_host_and_origin(self):
        request = Request(
            self.base + "/health",
            headers={"Host": "attacker.example"},
        )
        with self.assertRaises(HTTPError) as bad_host:
            urlopen(request, timeout=2)
        self.assertEqual(bad_host.exception.code, 403)

        with self.assertRaises(HTTPError) as bad_origin:
            self.post_path(
                "/heartbeat",
                {"studio_version": "test"},
                extra_headers={"Origin": "https://attacker.example"},
            )
        self.assertEqual(bad_origin.exception.code, 403)

    def test_accepts_local_host_and_origin(self):
        local_origin = f"http://localhost:{self.server.server_port}"
        with self.post_path(
            "/heartbeat",
            {"studio_version": "test"},
            extra_headers={"Origin": local_origin},
        ) as response:
            self.assertEqual(response.status, 200)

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

    def test_scan_api_inventories_instances_and_analyzes_scripts(self):
        started = self.start_scan()
        payload = {
            "scan_id": started["scan_id"],
            "token": started["token"],
            "sequence": 0,
            "items": [
                {"kind": "instance", "path": "Workspace.Part", "name": "Part",
                 "class_name": "Part", "depth": 2},
                {"kind": "script", "path": "ServerScriptService.Main",
                 "class_name": "Script",
                 "source": "-- TODO fix this\nwhile true do\n    print('running')\nend"},
                {"kind": "script", "path": "ReplicatedStorage.UnusedModule",
                 "class_name": "ModuleScript", "source": "return {}"},
            ],
        }
        with self.post_path("/studio/scan/chunk", payload) as response:
            chunk_result = json.loads(response.read())
        self.assertEqual(chunk_result["next_sequence"], 1)

        complete = {
            "scan_id": started["scan_id"],
            "token": started["token"],
        }
        with self.post_path("/studio/scan/complete", complete) as response:
            self.assertEqual(response.status, 200)

        with urlopen(self.base + "/studio/scan/latest", timeout=2) as response:
            latest = json.loads(response.read())

        self.assertFalse(latest["changes"]["available"])
        self.assertEqual(latest["changes"]["baseline_scripts"], 2)
        self.assertEqual(latest["summary"]["instance_count"], 1)
        self.assertEqual(latest["summary"]["script_count"], 2)
        self.assertEqual(latest["summary"]["warning_count"], 1)
        self.assertEqual(
            latest["possible_unreferenced_modules"],
            ["ReplicatedStorage.UnusedModule"],
        )
        self.assertEqual(latest["summary"]["possible_unreferenced_module_count"], 1)
        self.assertEqual(latest["inventory"][0]["name"], "Part")
        finding_codes = [item["code"] for item in latest["scripts"][0]["findings"]]
        self.assertEqual(finding_codes[0], "possible-busy-loop")
        self.assertIn("todo-marker", finding_codes)
        self.assertFalse(latest["source_retained"])
        self.assertNotIn("while true do", json.dumps(latest))
        self.assertNotIn("print('running')", json.dumps(latest))

    def test_scan_requires_valid_token_and_ordered_chunks(self):
        started = self.start_scan()
        base = {"scan_id": started["scan_id"], "token": started["token"]}
        item = {"kind": "instance", "path": "Workspace", "name": "Workspace",
                "class_name": "Workspace", "depth": 1}
        with self.assertRaises(HTTPError) as bad_token:
            self.post_path("/studio/scan/chunk", {
                **base, "token": "wrong", "sequence": 0, "items": [item]
            })
        self.assertEqual(bad_token.exception.code, 403)

        with self.assertRaises(HTTPError) as bad_sequence:
            self.post_path("/studio/scan/chunk", {
                **base, "sequence": 1, "items": [item]
            })
        self.assertEqual(bad_sequence.exception.code, 409)

        with self.post_path("/studio/scan/chunk", {
            **base, "sequence": 0, "items": [item]
        }) as response:
            self.assertEqual(response.status, 200)

    def test_rejects_non_ascii_scan_auth_with_http_error(self):
        started = self.start_scan()
        with self.assertRaises(HTTPError) as error:
            self.post_path("/studio/scan/chunk", {
                "scan_id": started["scan_id"],
                "token": "tókén",
                "sequence": 0,
                "items": [{
                    "kind": "instance", "path": "Workspace", "name": "Workspace",
                    "class_name": "Workspace", "depth": 1,
                }],
            })
        self.assertEqual(error.exception.code, 400)

    def test_scan_error_response_is_sent_after_releasing_lock(self):
        self.start_scan()
        lock_states = []
        original_send = app.Handler._send

        def observe_send(handler, status, payload):
            if status == 409:
                lock_states.append(app.SCAN_LOCK.locked())
            return original_send(handler, status, payload)

        with patch.object(app.Handler, "_send", new=observe_send):
            with self.assertRaises(HTTPError) as error:
                self.start_scan()
        self.assertEqual(error.exception.code, 409)
        self.assertEqual(lock_states, [False])

    def test_chunk_error_response_is_sent_after_releasing_lock(self):
        started = self.start_scan()
        with app.SCAN_LOCK:
            app.ACTIVE_SCAN["next_sequence"] = 1
        lock_states = []
        original_send = app.Handler._send

        def observe_send(handler, status, payload):
            if status == 409:
                lock_states.append(app.SCAN_LOCK.locked())
            return original_send(handler, status, payload)

        with patch.object(app.Handler, "_send", new=observe_send):
            with self.assertRaises(HTTPError) as error:
                self.post_path("/studio/scan/chunk", {
                    "scan_id": started["scan_id"],
                    "token": started["token"],
                    "sequence": 0,
                    "items": [{
                        "kind": "instance", "path": "Workspace", "name": "Workspace",
                        "class_name": "Workspace", "depth": 1,
                    }],
                })
        self.assertEqual(error.exception.code, 409)
        self.assertEqual(lock_states, [False])

    def test_scan_rejects_oversized_script_and_invalid_depth(self):
        started = self.start_scan()
        base = {"scan_id": started["scan_id"], "token": started["token"], "sequence": 0}
        with self.assertRaises(HTTPError) as big_source:
            self.post_path("/studio/scan/chunk", {
                **base,
                "items": [{
                    "kind": "script", "path": "Main", "class_name": "Script",
                    "source": "x" * (app.MAX_SCRIPT_SOURCE_BYTES + 1),
                }],
            })
        self.assertEqual(big_source.exception.code, 400)

        with self.assertRaises(HTTPError) as bad_depth:
            self.post_path("/studio/scan/chunk", {
                **base,
                "items": [{
                    "kind": "instance", "path": "Workspace", "name": "Workspace",
                    "class_name": "Workspace", "depth": -1,
                }],
            })
        self.assertEqual(bad_depth.exception.code, 400)

    def test_cancel_scan_releases_the_active_session(self):
        started = self.start_scan()
        with self.post_path("/studio/scan/cancel", {
            "scan_id": started["scan_id"], "token": started["token"]
        }) as response:
            self.assertTrue(json.loads(response.read())["cancelled"])
        replacement = self.start_scan()
        self.assertNotEqual(replacement["scan_id"], started["scan_id"])

    def test_completed_scan_expires_from_active_session(self):
        started = self.start_scan()
        with app.SCAN_LOCK:
            app.ACTIVE_SCAN["created_monotonic"] = time.monotonic() - app.SCAN_SESSION_TIMEOUT_SECONDS - 1
        with self.assertRaises(HTTPError) as error:
            self.post_path("/studio/scan/complete", {
                "scan_id": started["scan_id"], "token": started["token"]
            })
        self.assertEqual(error.exception.code, 410)

    def test_latest_scan_is_missing_before_first_scan(self):
        with self.assertRaises(HTTPError) as error:
            urlopen(self.base + "/studio/scan/latest", timeout=2)
        self.assertEqual(error.exception.code, 404)

    def test_unknown_route_is_404(self):
        with self.assertRaises(HTTPError) as error:
            urlopen(self.base + "/missing", timeout=2)
        self.assertEqual(error.exception.code, 404)


if __name__ == "__main__":
    unittest.main()
