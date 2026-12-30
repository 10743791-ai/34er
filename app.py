"""BloxBot local companion: bounded, local-only connection and scan service."""
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Lock
import json
import secrets
import time
import uuid

from bloxbot_analysis import analyze_scripts
from bloxbot_scan_diff import build_script_index, compare_script_indexes

HOST = "127.0.0.1"
PORT = 8765
HEARTBEAT_TIMEOUT_SECONDS = 25
MAX_BODY_BYTES = 4096
MAX_TEXT_LENGTH = 80
MAX_ID_VALUE = (2 ** 63) - 1

MAX_SCAN_BODY_BYTES = 64 * 1024
MAX_SCAN_ITEMS_PER_CHUNK = 80
MAX_SCAN_TOTAL_ITEMS = 2000
MAX_SCAN_INSTANCE_ITEMS = 1500
MAX_SCAN_SCRIPT_ITEMS = 500
MAX_SCRIPT_SOURCE_BYTES = 32_000
MAX_SCAN_TOTAL_SOURCE_BYTES = 2_000_000
SCAN_SESSION_TIMEOUT_SECONDS = 180

STATE = {
    "last_heartbeat": None,
    "last_heartbeat_monotonic": None,
    "studio_version": None,
    "place_id": None,
    "game_id": None,
    "place_version": None,
}
STATE_LOCK = Lock()

SCAN_LOCK = Lock()
ACTIVE_SCAN = None
LATEST_SCAN = None
PREVIOUS_SCAN_INDEX = None


class RequestError(ValueError):
    def __init__(self, status, error):
        super().__init__(error)
        self.status = status
        self.error = error


def _reject_duplicate_keys(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("Duplicate JSON keys are not allowed.")
        result[key] = value
    return result


def _parse_heartbeat(data):
    """Validate all incoming fields before any shared state is changed."""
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


def expire_active_scan(now_monotonic=None):
    """Release unfinished scan source after its short-lived session expires."""
    global ACTIVE_SCAN
    now = time.monotonic() if now_monotonic is None else now_monotonic
    with SCAN_LOCK:
        if (
            ACTIVE_SCAN is not None
            and now - ACTIVE_SCAN["created_monotonic"] > SCAN_SESSION_TIMEOUT_SECONDS
        ):
            ACTIVE_SCAN = None


def studio_is_connected(now_monotonic=None):
    state = _state_snapshot()
    last = state["last_heartbeat_monotonic"]
    if last is None:
        return False
    current = time.monotonic() if now_monotonic is None else now_monotonic
    age = current - last
    return 0 <= age <= HEARTBEAT_TIMEOUT_SECONDS


def _validate_id(value, field):
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValueError(f"{field} must be a non-negative integer.")
    if value < 0 or value > MAX_ID_VALUE:
        raise ValueError(f"{field} is outside the supported range.")
    return value


def _validate_text(value, field, max_length, allow_empty=False):
    if not isinstance(value, str) or "\x00" in value:
        raise ValueError(f"{field} must be text.")
    value = value.strip()
    if (not value and not allow_empty) or len(value) > max_length:
        raise ValueError(f"{field} has an invalid length.")
    return value


def _validate_scan_item(item):
    if not isinstance(item, dict):
        raise ValueError("Each scan item must be an object.")
    kind = item.get("kind")
    if kind not in {"instance", "script"}:
        raise ValueError("Unknown scan item kind.")

    path = _validate_text(item.get("path"), "path", 512)
    class_name = _validate_text(item.get("class_name"), "class_name", 100)

    if kind == "instance":
        name = _validate_text(item.get("name"), "name", 200, allow_empty=True)
        depth = item.get("depth")
        if isinstance(depth, bool) or not isinstance(depth, int) or not 0 <= depth <= 128:
            raise ValueError("Instance depth must be an integer from 0 to 128.")
        return {"kind": "instance", "path": path, "class_name": class_name,
                "name": name, "depth": depth}, 0

    source = item.get("source")
    if source is not None:
        if not isinstance(source, str):
            raise ValueError("Script source must be text.")
        source_bytes = len(source.encode("utf-8"))
        if source_bytes > MAX_SCRIPT_SOURCE_BYTES:
            raise ValueError("Script source exceeds the per-script size limit.")
        return {"kind": "script", "path": path, "class_name": class_name,
                "source": source}, source_bytes

    reason = item.get("skip_reason", "source_unavailable")
    reason = _validate_text(reason, "skip_reason", 80)
    return {"kind": "script", "path": path, "class_name": class_name,
            "source": None, "skip_reason": reason}, 0


class LocalServer(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True
    request_queue_size = 16

    def get_request(self):
        request, client_address = super().get_request()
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
            pass
        self.close_connection = True

    def _validate_local_request(self):
        port = self.server.server_address[1]
        allowed_hosts = {f"127.0.0.1:{port}", f"localhost:{port}"}
        hosts = self.headers.get_all("Host", [])
        if len(hosts) != 1 or hosts[0].strip().lower() not in allowed_hosts:
            self._send(403, {"error": "invalid_host"})
            return False

        origins = self.headers.get_all("Origin", [])
        if len(origins) > 1 or (
            origins
            and origins[0].strip().lower() not in {
                f"http://127.0.0.1:{port}",
                f"http://localhost:{port}",
            }
        ):
            self._send(403, {"error": "invalid_origin"})
            return False
        return True

    def _read_json_body(self, max_bytes):
        content_type = self.headers.get("Content-Type", "").split(";", 1)[0].strip().lower()
        if content_type != "application/json":
            raise RequestError(415, "content_type_must_be_json")

        raw_length = self.headers.get("Content-Length")
        if raw_length is None:
            raise RequestError(411, "content_length_required")
        try:
            length = int(raw_length)
        except ValueError:
            raise RequestError(400, "invalid_content_length") from None
        if length <= 0:
            raise RequestError(400, "invalid_body_size")
        if length > max_bytes:
            raise RequestError(413, "invalid_body_size")

        body = self.rfile.read(length)
        if len(body) != length:
            raise RequestError(400, "incomplete_body")
        try:
            data = json.loads(body, object_pairs_hook=_reject_duplicate_keys)
        except (ValueError, UnicodeDecodeError, json.JSONDecodeError):
            raise RequestError(400, "invalid_json") from None
        if not isinstance(data, dict):
            raise RequestError(400, "json_object_required")
        return data

    def do_GET(self):
        if not self._validate_local_request():
            return
        if self.path == "/health":
            expire_active_scan()
            state = _state_snapshot()
            last_monotonic = state["last_heartbeat_monotonic"]
            age = None if last_monotonic is None else max(
                0.0, time.monotonic() - last_monotonic
            )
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
                "mode": "read-only local companion",
                "write_access": False,
            })
            return

        if self.path == "/studio/scan/latest":
            expire_active_scan()
            with SCAN_LOCK:
                snapshot = LATEST_SCAN
            if snapshot is None:
                self._send(404, {"error": "no_completed_scan"})
            else:
                self._send(200, snapshot)
            return

        self._send(404, {"error": "not_found"})

    def _handle_heartbeat(self):
        try:
            data = self._read_json_body(MAX_BODY_BYTES)
            payload = _parse_heartbeat(data)
        except RequestError as exc:
            self._send(exc.status, {"error": exc.error})
            return
        except (ValueError, UnicodeDecodeError):
            self._send(400, {"error": "invalid_heartbeat"})
            return

        now = datetime.now(timezone.utc)
        now_iso = now.isoformat()
        with STATE_LOCK:
            STATE.update(payload)
            STATE["last_heartbeat"] = now_iso
            STATE["last_heartbeat_monotonic"] = time.monotonic()
        self._send(200, {"ok": True, "app": "BloxBot", "received_at": now_iso})

    def _handle_scan_start(self):
        global ACTIVE_SCAN
        try:
            data = self._read_json_body(MAX_BODY_BYTES)
            metadata = {
                "studio_version": _validate_text(
                    data.get("studio_version", "Roblox Studio plugin"),
                    "studio_version", MAX_TEXT_LENGTH
                ),
                "place_id": _validate_id(data.get("place_id"), "place_id"),
                "game_id": _validate_id(data.get("game_id"), "game_id"),
                "place_version": _validate_id(data.get("place_version"), "place_version"),
            }
        except RequestError as exc:
            self._send(exc.status, {"error": exc.error})
            return
        except ValueError:
            self._send(400, {"error": "invalid_scan_metadata"})
            return

        now = time.monotonic()
        scan_in_progress = False
        with SCAN_LOCK:
            if ACTIVE_SCAN is not None and (
                now - ACTIVE_SCAN["created_monotonic"] <= SCAN_SESSION_TIMEOUT_SECONDS
            ):
                scan_in_progress = True
            else:
                scan_id = uuid.uuid4().hex
                token = secrets.token_urlsafe(32)
                ACTIVE_SCAN = {
                    "scan_id": scan_id,
                    "token": token,
                    "created_monotonic": now,
                    "next_sequence": 0,
                    "items": [],
                    "source_bytes": 0,
                    "instance_count": 0,
                    "script_count": 0,
                    "metadata": metadata,
                }

        if scan_in_progress:
            self._send(409, {"error": "scan_already_in_progress"})
            return

        self._send(201, {
            "ok": True,
            "scan_id": scan_id,
            "token": token,
            "limits": {
                "chunk_body_bytes": MAX_SCAN_BODY_BYTES,
                "max_items_per_chunk": MAX_SCAN_ITEMS_PER_CHUNK,
                "max_total_items": MAX_SCAN_TOTAL_ITEMS,
                "max_instances": MAX_SCAN_INSTANCE_ITEMS,
                "max_scripts": MAX_SCAN_SCRIPT_ITEMS,
                "max_script_source_bytes": MAX_SCRIPT_SOURCE_BYTES,
                "max_total_source_bytes": MAX_SCAN_TOTAL_SOURCE_BYTES,
            },
        })

    def _scan_auth(self, data):
        global ACTIVE_SCAN
        scan_id = data.get("scan_id")
        token = data.get("token")
        if not isinstance(scan_id, str) or not isinstance(token, str):
            return None, (400, "invalid_scan_auth")
        if not scan_id.isascii() or not token.isascii():
            return None, (400, "invalid_scan_auth")

        with SCAN_LOCK:
            active = ACTIVE_SCAN
            if active is None:
                return None, (404, "scan_not_found")
            if time.monotonic() - active["created_monotonic"] > SCAN_SESSION_TIMEOUT_SECONDS:
                ACTIVE_SCAN = None
                return None, (410, "scan_expired")
            if not secrets.compare_digest(active["scan_id"], scan_id):
                return None, (404, "scan_not_found")
            if not secrets.compare_digest(active["token"], token):
                return None, (403, "invalid_scan_token")
            return active, None

    def _handle_scan_chunk(self):
        try:
            data = self._read_json_body(MAX_SCAN_BODY_BYTES)
            sequence = data.get("sequence")
            items = data.get("items")
            if isinstance(sequence, bool) or not isinstance(sequence, int) or sequence < 0:
                raise ValueError("Invalid chunk sequence.")
            if not isinstance(items, list) or not items or len(items) > MAX_SCAN_ITEMS_PER_CHUNK:
                raise ValueError("Invalid chunk item count.")
            cleaned = []
            added_source_bytes = 0
            for item in items:
                item_data, source_size = _validate_scan_item(item)
                cleaned.append(item_data)
                added_source_bytes += source_size
        except RequestError as exc:
            self._send(exc.status, {"error": exc.error})
            return
        except (ValueError, TypeError):
            self._send(400, {"error": "invalid_scan_chunk"})
            return

        active, error = self._scan_auth(data)
        if error:
            self._send(error[0], {"error": error[1]})
            return

        rejection = None
        with SCAN_LOCK:
            if ACTIVE_SCAN is not active:
                rejection = (409, {"error": "scan_session_changed"})
            elif sequence != active["next_sequence"]:
                rejection = (409, {
                    "error": "unexpected_chunk_sequence",
                    "expected_sequence": active["next_sequence"],
                })
            elif len(active["items"]) + len(cleaned) > MAX_SCAN_TOTAL_ITEMS:
                rejection = (413, {"error": "scan_item_limit_exceeded"})
            else:
                new_instances = sum(item["kind"] == "instance" for item in cleaned)
                new_scripts = sum(item["kind"] == "script" for item in cleaned)
                if active["instance_count"] + new_instances > MAX_SCAN_INSTANCE_ITEMS:
                    rejection = (413, {"error": "instance_limit_exceeded"})
                elif active["script_count"] + new_scripts > MAX_SCAN_SCRIPT_ITEMS:
                    rejection = (413, {"error": "script_limit_exceeded"})
                elif active["source_bytes"] + added_source_bytes > MAX_SCAN_TOTAL_SOURCE_BYTES:
                    rejection = (413, {"error": "source_data_limit_exceeded"})
                else:
                    active["items"].extend(cleaned)
                    active["source_bytes"] += added_source_bytes
                    active["instance_count"] += new_instances
                    active["script_count"] += new_scripts
                    active["next_sequence"] += 1
                    next_sequence = active["next_sequence"]

        if rejection:
            self._send(*rejection)
            return

        self._send(200, {"ok": True, "accepted_items": len(cleaned),
                         "next_sequence": next_sequence})

    def _handle_scan_cancel(self):
        global ACTIVE_SCAN
        try:
            data = self._read_json_body(MAX_BODY_BYTES)
        except RequestError as exc:
            self._send(exc.status, {"error": exc.error})
            return

        active, error = self._scan_auth(data)
        if error:
            self._send(error[0], {"error": error[1]})
            return

        with SCAN_LOCK:
            session_changed = ACTIVE_SCAN is not active
            if not session_changed:
                ACTIVE_SCAN = None
        if session_changed:
            self._send(409, {"error": "scan_session_changed"})
            return
        self._send(200, {"ok": True, "cancelled": True})

    def _handle_scan_complete(self):
        global ACTIVE_SCAN, LATEST_SCAN, PREVIOUS_SCAN_INDEX
        try:
            data = self._read_json_body(MAX_BODY_BYTES)
        except RequestError as exc:
            self._send(exc.status, {"error": exc.error})
            return

        active, error = self._scan_auth(data)
        if error:
            self._send(error[0], {"error": error[1]})
            return

        with SCAN_LOCK:
            session_changed = ACTIVE_SCAN is not active
            if not session_changed:
                items = active["items"]
                metadata = active["metadata"]
                scan_id = active["scan_id"]
                instance_count = active["instance_count"]
                script_count = active["script_count"]
                ACTIVE_SCAN = None
        if session_changed:
            self._send(409, {"error": "scan_session_changed"})
            return

        inventory = [
            {key: item[key] for key in ("path", "name", "class_name", "depth")}
            for item in items if item["kind"] == "instance"
        ]
        scripts = [item for item in items if item["kind"] == "script"]
        analysis = analyze_scripts(scripts)
        current_index = build_script_index(analysis["scripts"], analysis["skipped_scripts"])
        summary = {
            "instance_count": instance_count,
            "script_count": script_count,
            "analyzed_scripts": len(analysis["scripts"]),
            "skipped_scripts": len(analysis["skipped_scripts"]),
            "warning_count": analysis["finding_counts"]["warning"],
            "info_count": analysis["finding_counts"]["info"],
            "omitted_finding_count": analysis["truncated_finding_count"],
            "duplicate_script_group_count": len(analysis["duplicate_script_groups"]),
            "possible_unreferenced_module_count": len(
                analysis["possible_unreferenced_modules"]
            ),
        }
        completed_at = datetime.now(timezone.utc).isoformat()
        snapshot = {
            "ok": True,
            "scan_id": scan_id,
            "completed_at": completed_at,
            "metadata": metadata,
            "summary": summary,
            "inventory": inventory,
            "scripts": analysis["scripts"],
            "skipped_scripts": analysis["skipped_scripts"],
            "duplicate_script_groups": analysis["duplicate_script_groups"],
            "possible_unreferenced_modules": analysis["possible_unreferenced_modules"],
            "module_reference_note": (
                "These ModuleScripts have no textual name reference in other readable "
                "scripts. Dynamic or indirect use may not be detected; review before removal."
            ),
            "finding_counts": analysis["finding_counts"],
            "source_retained": False,
        }

        # The scan's raw source is released after analysis; only hashes and
        # finding summaries remain available to the desktop app.
        del items
        with SCAN_LOCK:
            changes = compare_script_indexes(PREVIOUS_SCAN_INDEX, current_index)
            PREVIOUS_SCAN_INDEX = current_index
            snapshot["changes"] = changes
            LATEST_SCAN = snapshot

        self._send(200, {"ok": True, "scan_id": scan_id, "summary": summary,
                         "completed_at": completed_at, "source_retained": False})

    def do_POST(self):
        if not self._validate_local_request():
            return
        if self.path == "/heartbeat":
            self._handle_heartbeat()
        elif self.path == "/studio/scan/start":
            self._handle_scan_start()
        elif self.path == "/studio/scan/chunk":
            self._handle_scan_chunk()
        elif self.path == "/studio/scan/complete":
            self._handle_scan_complete()
        elif self.path == "/studio/scan/cancel":
            self._handle_scan_cancel()
        else:
            self._send(404, {"error": "not_found"})

    def do_OPTIONS(self):
        self._send(405, {"error": "method_not_allowed"})

    def log_message(self, *_args):
        pass


def main():
    print(f"BloxBot local companion: http://{HOST}:{PORT}")
    print("Local-only mode. Scan data stays in memory and script source is discarded after analysis.")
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
