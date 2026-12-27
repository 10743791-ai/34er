"""BloxBot local companion: read-only status/heartbeat scaffold.

Only binds to 127.0.0.1. This starter does not inspect or edit Roblox project files.
"""
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from datetime import datetime, timezone
import json

HOST = "127.0.0.1"
PORT = 8765
STATE = {"studio_connected": False, "last_heartbeat": None, "studio_version": None}


class Handler(BaseHTTPRequestHandler):
    def _send(self, status, payload):
        body = json.dumps(payload).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if self.path == "/health":
            connected = False
            if STATE["last_heartbeat"]:
                try:
                    last = datetime.fromisoformat(STATE["last_heartbeat"])
                    connected = (datetime.now(timezone.utc) - last).total_seconds() < 20
                except ValueError:
                    connected = False
            STATE["studio_connected"] = connected
            return self._send(200, {
                "app": "BloxBot",
                "status": "running",
                "studio_connected": connected,
                "last_heartbeat": STATE["last_heartbeat"],
                "mode": "read-only scaffold"
            })
        self._send(404, {"error": "not_found", "hint": "Try GET /health"})

    def do_POST(self):
        if self.path != "/heartbeat":
            return self._send(404, {"error": "not_found"})
        try:
            length = int(self.headers.get("Content-Length", "0"))
            if length < 0 or length > 4096:
                return self._send(413, {"error": "payload_too_large"})
            data = json.loads(self.rfile.read(length) or b"{}")
            if not isinstance(data, dict):
                raise ValueError("JSON object required")
        except (ValueError, json.JSONDecodeError):
            return self._send(400, {"error": "invalid_json"})
        STATE["last_heartbeat"] = datetime.now(timezone.utc).isoformat()
        STATE["studio_version"] = str(data.get("studio_version", "unknown"))[:80]
        STATE["studio_connected"] = True
        self._send(200, {"ok": True, "app": "BloxBot"})

    def log_message(self, *_args):
        pass


def main():
    print(f"BloxBot local companion listening at http://{HOST}:{PORT}")
    print("Read-only scaffold. Stop with Ctrl+C.")
    server = ThreadingHTTPServer((HOST, PORT), Handler)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nStopping BloxBot...")
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
