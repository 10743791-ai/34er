"""BloxBot local companion: bounded, local-only connection service."""
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Lock
import json
import time

HOST = "127.0.0.1"
PORT = 8765
HEARTBEAT_TIMEOUT_SECONDS = 25
MAX_BODY_BYTES = 4096
MAX_TEXT_LENGTH = 80
MAX_ID_VALUE = (2 ** 63) - 1

STATE = {
    "last_heartbeat": None,
    "last_heartbeat_monotonic": None,
    "studio_version": None,
    "place_id": None,
    "game_id": None,
    "place_version": None,
}
STATE_LOCK = Lock()


def _reject_duplicate_keys(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("Duplicate JSON keys are not allowed.")
        result[key] = value
    return result


def _parse_heartbeat(body):
    """Validate all incoming fields before any shared state is changed."""
    data = json.loads(body, object_pairs_hook=_reject_duplicate_keys)
    if not isinstance(data, dict):
        raise ValueError("A JSON object is required.")

    version = data.get("studio_version", "unknown")
    if not isinstance(version, str):
        raise ValueError("studio_version must be text.")
    version = version.strip()[:MAX_TEXT_LENGTH] or "unknown"

    def safe_id(key):
        value = data.get(key)
        if value is None:
            return None
        if isinstance(value, bool) or not isinstance(value, int):
            raise ValueError(f"{key} must be a non-negative integer.")
        if value < 0 or value > MAX_ID_VALUE:
            raise ValueError(f"{key} is outside the supported range.")
        return value

    return {
        "studio_version": version,
        "place_id": safe_id("place_id"),
        "game_id": safe_id("game_id"),
        "place_version": safe_id("place_version"),
    }


def _state_snapshot():
    with STATE_LOCK:
        return dict(STATE)


def studio_is_connected(now_monotonic=None):
    state = _state_snapshot()
    last = state["last_heartbeat_monotonic"]
    if last is None:
        return False
    current = time.monotonic() if now_monotonic is None else now_monotonic
    age = current - last
    return 0 <= age <= HEARTBEAT_TIMEOUT_SECONDS


class LocalServer(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True
    request_queue_size = 16

    def get_request(self):
        request, client_address = super().get_request()
        # A local client must not be able to hold a worker forever by sending
        # an incomplete HTTP request or body.
        request.settimeout(5.0)
        return request, client_address


class Handler(BaseHTTPRequestHandler):
    server_version = "BloxBot"
    sys_version = ""

    def _send(self, status, payload):
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Connection", "close")
        self.end_headers()
        try:
            self.wfile.write(body)
        except (BrokenPipeError, ConnectionResetError):
            # The local client may close while the response is being written.
            pass
        self.close_connection = True

    def do_GET(self):
        if self.path != "/health":
            return self._send(404, {"error": "not_found", "hint": "Try GET /health"})

        state = _state_snapshot()
        last_monotonic = state["last_heartbeat_monotonic"]
        age = None if last_monotonic is None else max(0.0, time.monotonic() - last_monotonic)
        connected = age is not None and age <= HEARTBEAT_TIMEOUT_SECONDS
        self._send(200, {
            "app": "BloxBot",
            "status": "running",
            "studio_connected": connected,
            "last_heartbeat": state["last_heartbeat"],
            "heartbeat_age_seconds": round(age, 2) if age is not None else None,
            "heartbeat_timeout_seconds": HEARTBEAT_TIMEOUT_SECONDS,
            "studio_version": state["studio_version"],
            "place_id": state["place_id"],
            "game_id": state["game_id"],
            "place_version": state["place_version"],
            "mode": "read-only connection prototype",
            "write_access": False,
        })

    def do_POST(self):
        if self.path != "/heartbeat":
            return self._send(404, {"error": "not_found"})

        content_type = self.headers.get("Content-Type", "").split(";", 1)[0].strip().lower()
        if content_type != "application/json":
            return self._send(415, {"error": "content_type_must_be_json"})

        raw_length = self.headers.get("Content-Length")
        if raw_length is None:
            return self._send(411, {"error": "content_length_required"})
        try:
            length = int(raw_length)
        except ValueError:
            return self._send(400, {"error": "invalid_content_length"})
        if length <= 0:
            return self._send(400, {"error": "invalid_body_size"})
        if length > MAX_BODY_BYTES:
            return self._send(413, {"error": "invalid_body_size"})

        try:
            body = self.rfile.read(length)
            if len(body) != length:
                return self._send(400, {"error": "incomplete_body"})
            payload = _parse_heartbeat(body)
        except (ValueError, UnicodeDecodeError, json.JSONDecodeError):
            return self._send(400, {"error": "invalid_heartbeat"})

        now = datetime.now(timezone.utc)
        now_iso = now.isoformat()
        with STATE_LOCK:
            STATE.update(payload)
            STATE["last_heartbeat"] = now_iso
            STATE["last_heartbeat_monotonic"] = time.monotonic()

        self._send(200, {"ok": True, "app": "BloxBot", "received_at": now_iso})

    def do_OPTIONS(self):
        self._send(405, {"error": "method_not_allowed"})

    def log_message(self, *_args):
        # Keep the console quiet; errors are returned to the local client.
        pass


def main():
    print(f"BloxBot local companion: http://{HOST}:{PORT}")
    print("Connection-only mode. No project files are read or modified.")
    print("Stop with Ctrl+C.")
    server = LocalServer((HOST, PORT), Handler)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nStopping BloxBot...")
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
