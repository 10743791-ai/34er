"""BloxBot local companion: safe, local-only connection service."""
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Lock
import json

HOST = "127.0.0.1"
PORT = 8765
HEARTBEAT_TIMEOUT_SECONDS = 25
MAX_BODY_BYTES = 4096
STATE = {"last_heartbeat": None, "studio_version": None, "place_id": None, "game_id": None, "place_version": None}
STATE_LOCK = Lock()


def studio_is_connected(now=None):
    now = now or datetime.now(timezone.utc)
    with STATE_LOCK:
        value = STATE["last_heartbeat"]
    if not value:
        return False
    try:
        last = datetime.fromisoformat(value)
        return (now - last).total_seconds() <= HEARTBEAT_TIMEOUT_SECONDS
    except (TypeError, ValueError):
        return False


class LocalServer(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True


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
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if self.path != "/health":
            return self._send(404, {"error": "not_found", "hint": "Try GET /health"})
        with STATE_LOCK:
            last = STATE["last_heartbeat"]
            version = STATE["studio_version"]
            place_id = STATE["place_id"]
            game_id = STATE["game_id"]
            place_version = STATE["place_version"]
        self._send(200, {
            "app": "BloxBot",
            "status": "running",
            "studio_connected": studio_is_connected(),
            "last_heartbeat": last,
            "studio_version": version,
            "place_id": place_id,
            "game_id": game_id,
            "place_version": place_version,
            "mode": "read-only connection prototype",
            "write_access": False
        })

    def do_POST(self):
        if self.path != "/heartbeat":
            return self._send(404, {"error": "not_found"})
        try:
            length = int(self.headers.get("Content-Length", "0"))
        except ValueError:
            return self._send(400, {"error": "invalid_content_length"})
        if length <= 0 or length > MAX_BODY_BYTES:
            return self._send(413 if length > MAX_BODY_BYTES else 400,
                              {"error": "invalid_body_size"})
        if "application/json" not in self.headers.get("Content-Type", "").lower():
            return self._send(415, {"error": "content_type_must_be_json"})
        try:
            data = json.loads(self.rfile.read(length))
            if not isinstance(data, dict):
                raise ValueError("JSON object required")
            version = str(data.get("studio_version", "unknown"))[:80]
            def safe_id(key):
                value = data.get(key)
                if value is None:
                    return None
                if isinstance(value, bool) or not isinstance(value, int) or value < 0:
                    raise ValueError("IDs and versions must be non-negative integers")
                return value
            place_id = safe_id("place_id")
            game_id = safe_id("game_id")
            place_version = safe_id("place_version")
        except (ValueError, UnicodeDecodeError, json.JSONDecodeError):
            return self._send(400, {"error": "invalid_json"})
        now = datetime.now(timezone.utc).isoformat()
        with STATE_LOCK:
            STATE["last_heartbeat"] = now
            STATE["studio_version"] = version\n            STATE["place_id"] = place_id\n            STATE["game_id"] = game_id\n            STATE["place_version"] = place_version
        self._send(200, {"ok": True, "app": "BloxBot", "received_at": now})

    def do_OPTIONS(self):
        self._send(405, {"error": "method_not_allowed"})

    def log_message(self, *_args):
        pass


def main():
    print(f"BloxBot local companion: http://{HOST}:{PORT}")
    print("Connection-only mode. No project files are read or modified.")
    print("Stop with Ctrl+C.")
    server = LocalServer((HOST, PORT), Handler)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\\nStopping BloxBot...")
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
