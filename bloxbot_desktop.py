"""BloxBot desktop window.

Uses only Python's standard library. Scanning is read-only; edits require
reviewing a diff and confirming an explicit approval prompt.
"""
import hashlib
import json
import os
import queue
import tempfile
import threading
import tkinter as tk
from tkinter import filedialog, messagebox, ttk
from pathlib import Path
from urllib.request import urlopen
from urllib.error import HTTPError

from bloxbot_scan import scan_project
from bloxbot_changes import (
    MAX_FILE_BYTES,
    _safe_target,
    apply_proposal,
    create_script,
    list_backups,
    make_diff,
    preview_new_script,
    restore_backup,
)
from bloxbot_report import prepare_report_export
from bloxbot_systems import SYSTEMS, save_system
from bloxbot_memory import add_note, delete_note, load_notes, project_summary
from bloxbot_ai import (
    ask_assistant, assistant_messages,
    CLOUD_PRESETS, DEFAULT_MODEL, check_cloud, check_source, explain_warnings, suggest_fix,
)
from bloxbot_sarif import prepare_project_sarif_export, prepare_sarif_export


def _read_script_bytes_limited(path):
    """Read a local script without allowing file growth to cause an unbounded read."""
    with Path(path).open("rb") as handle:
        content = handle.read(MAX_FILE_BYTES + 1)
    if len(content) > MAX_FILE_BYTES:
        raise ValueError("File exceeds the 1 MB safety limit.")
    return content


class BloxBotWindow:
    def __init__(self, root):
        self.root = root
        self.root.title("BloxBot — Roblox Studio Assistant")
        self.root.geometry("900x820")
        self.root.minsize(650, 600)
        self.folder = tk.StringVar()
        self.status = tk.StringVar(value="Choose a Roblox project folder to begin.")
        self.selected_script = tk.StringVar()
        self.selected_backup = tk.StringVar()
        self.reviewed_sha256 = None
        self.reviewed_proposal_sha256 = None
        self.reviewed_script_path = None
        self.new_script_path = tk.StringVar()
        self.script_template = tk.StringVar(value="Server Script")
        self.reviewed_new_path = None
        self.reviewed_new_sha256 = None
        # Deliberately not saved: the AI starts off every time BloxBot opens.
        self.ai_enabled = tk.BooleanVar(value=False)
        self.ai_model = tk.StringVar(value=DEFAULT_MODEL)
        self.ai_cloud = tk.BooleanVar(value=False)
        self.ai_provider = tk.StringVar(value="Gemini")
        self.ai_cloud_url = tk.StringVar(value=CLOUD_PRESETS["Gemini"][0])
        self.ai_cloud_model = tk.StringVar(value=CLOUD_PRESETS["Gemini"][1])
        self.ai_key = tk.StringVar()  # memory only, never saved
        # A key belongs to one address: changing it empties the field.
        self.ai_cloud_url.trace_add("write", lambda *_: self.ai_key.set(""))
        self._ai_results = queue.Queue()
        self._ai_running = False
        self._assistant_answer = None
        self.connection = tk.StringVar(value="Studio: comprobando conexión local…")
        self._connection_results = queue.Queue()
        self._studio_scan_results = queue.Queue()
        self._export_results = queue.Queue()
        self._sarif_export_results = queue.Queue()
        self._project_scan_results = queue.Queue()
        self._project_sarif_export_results = queue.Queue()
        self._last_project_scan = None
        self._studio_scan_fetch_running = False
        self._export_running = False
        self._project_scan_running = False
        self._project_sarif_export_running = False
        self._connection_check_running = False
        self._connection_timer_id = None
        self._closing = False
        self._build()
        self.root.protocol("WM_DELETE_WINDOW", self.close)
        self._schedule_connection_check(500)

    def _scrollable_body(self):
        """A page that scrolls, so the diff and Apply buttons stay reachable on small screens."""
        canvas = tk.Canvas(self.root, highlightthickness=0)
        scrollbar = ttk.Scrollbar(self.root, orient="vertical", command=canvas.yview)
        canvas.configure(yscrollcommand=scrollbar.set)
        scrollbar.pack(side="right", fill="y")
        canvas.pack(side="left", fill="both", expand=True)
        body = ttk.Frame(canvas, padding=14)
        item = canvas.create_window(0, 0, window=body, anchor="nw")

        def fit(_event=None):
            height = max(body.winfo_reqheight(), canvas.winfo_height())
            canvas.itemconfigure(item, width=canvas.winfo_width(), height=height)
            canvas.configure(scrollregion=(0, 0, canvas.winfo_width(), height))

        def wheel(event):
            # Text boxes keep their own wheel scrolling.
            if not isinstance(event.widget, tk.Text):
                up = event.num == 4 or event.delta > 0
                canvas.yview_scroll(-3 if up else 3, "units")

        canvas.bind("<Configure>", fit)
        body.bind("<Configure>", fit)
        for sequence in ("<MouseWheel>", "<Button-4>", "<Button-5>"):
            self.root.bind_all(sequence, wheel)
        return body

    def _build(self):
        outer = self._scrollable_body()
        ttk.Label(outer, text="BloxBot", font=("Segoe UI", 20, "bold")).pack(anchor="w")
        ttk.Label(outer, text="Project inspection • Reviewed changes • Backups before writing",
                  foreground="#555555").pack(anchor="w", pady=(0, 14))

        choose = ttk.Frame(outer)
        choose.pack(fill="x")
        ttk.Entry(choose, textvariable=self.folder).pack(side="left", fill="x", expand=True)
        ttk.Button(choose, text="Choose folder…", command=self.choose_folder).pack(side="left", padx=(8, 0))
        self.project_scan_button = ttk.Button(choose, text="Scan project", command=self.scan)
        self.project_scan_button.pack(side="left", padx=(8, 0))
        connection_row = ttk.Frame(outer)
        connection_row.pack(fill="x", pady=(0, 4))
        self.sarif_export_button = ttk.Button(
            connection_row, text="Export SARIF", command=self.export_studio_sarif
        )
        self.sarif_export_button.pack(side="right", padx=(6, 0))
        self.export_button = ttk.Button(
            connection_row, text="Export Studio report", command=self.export_studio_scan
        )
        self.export_button.pack(side="right", padx=(6, 0))
        ttk.Button(connection_row, text="Load Studio scan", command=self.load_studio_scan).pack(side="right", padx=(6, 0))
        ttk.Button(connection_row, text="Refresh connection", command=self.refresh_connection).pack(side="right")
        # Packed last so a long status is shortened instead of squeezing the buttons.
        ttk.Label(connection_row, textvariable=self.connection).pack(side="left", fill="x", expand=True)
        project_export_row = ttk.Frame(outer)
        project_export_row.pack(fill="x", pady=(0, 4))
        ttk.Label(project_export_row, text="Latest local project scan:").pack(side="left")
        self.project_sarif_export_button = ttk.Button(
            project_export_row, text="Export project SARIF", command=self.export_project_sarif,
            state="disabled",
        )
        self.project_sarif_export_button.pack(side="right")
        ttk.Label(outer, textvariable=self.status).pack(anchor="w", pady=8)

        output_frame = ttk.Frame(outer)
        output_frame.pack(fill="both", expand=True)
        self.output = tk.Text(output_frame, wrap="word", height=10, state="disabled",
                              font=("Consolas", 9), padx=8, pady=8)
        output_scrollbar = ttk.Scrollbar(output_frame, orient="vertical", command=self.output.yview)
        self.output.configure(yscrollcommand=output_scrollbar.set)
        self.output.pack(side="left", fill="both", expand=True)
        output_scrollbar.pack(side="right", fill="y")
        ttk.Separator(outer).pack(fill="x", pady=10)

        ttk.Label(outer, text="1. Select an existing script").pack(anchor="w")
        script_row = ttk.Frame(outer)
        script_row.pack(fill="x", pady=4)
        self.script_box = ttk.Combobox(script_row, textvariable=self.selected_script, state="readonly")
        self.script_box.pack(side="left", fill="x", expand=True)
        ttk.Button(script_row, text="Load script", command=self.load_script).pack(side="left", padx=6)

        ttk.Label(outer, text="2. Create a new script (destination folder must already exist)").pack(anchor="w")
        new_row = ttk.Frame(outer)
        new_row.pack(fill="x", pady=4)
        ttk.Entry(new_row, textvariable=self.new_script_path).pack(side="left", fill="x", expand=True)
        ttk.Label(new_row, text="Relative path, e.g. ServerScriptService/New.server.lua").pack(side="left", padx=6)
        template_row = ttk.Frame(outer)
        template_row.pack(fill="x", pady=2)
        ttk.Button(template_row, text="Generar sistema…",
                   command=self.open_systems).pack(side="right")
        ttk.Label(template_row, text="Starter template:").pack(side="left")
        self.template_box = ttk.Combobox(
            template_row, textvariable=self.script_template, state="readonly",
            values=("Server Script", "LocalScript", "ModuleScript"), width=18
        )
        self.template_box.pack(side="left", padx=6)
        ttk.Button(template_row, text="Insert template", command=self.insert_template).pack(side="left")
        new_actions = ttk.Frame(outer)
        new_actions.pack(fill="x", pady=2)
        ttk.Button(new_actions, text="Preview new script", command=self.preview_new).pack(side="left")
        ttk.Button(new_actions, text="Create approved script", command=self.create_new).pack(side="left", padx=6)

        ttk.Label(outer, text="3. Proposed content (no file changes until approval)").pack(anchor="w")
        self.proposal = tk.Text(outer, wrap="none", height=9, font=("Consolas", 9), padx=8, pady=8)
        self.proposal.pack(fill="both", expand=True, pady=4)

        ai_row = ttk.Frame(outer)
        ai_row.pack(fill="x")
        ttk.Checkbutton(ai_row, text="IA local (Ollama)", variable=self.ai_enabled,
                        command=lambda: self.toggle_ai("local")).pack(side="left")
        ttk.Label(ai_row, text="Modelo:").pack(side="left", padx=(8, 4))
        ttk.Entry(ai_row, textvariable=self.ai_model, width=22).pack(side="left")
        self.ai_explain_button = ttk.Button(
            ai_row, text="Explicar avisos", state="disabled",
            command=lambda: self.ask_ai("explain"))
        self.ai_explain_button.pack(side="left", padx=(8, 0))
        self.ai_fix_button = ttk.Button(
            ai_row, text="Sugerir arreglo", state="disabled",
            command=lambda: self.ask_ai("fix"))
        self.ai_fix_button.pack(side="left", padx=(6, 0))

        cloud_row = ttk.Frame(outer)
        cloud_row.pack(fill="x", pady=(4, 0))
        ttk.Checkbutton(cloud_row, text="IA en la nube (API key)", variable=self.ai_cloud,
                        command=lambda: self.toggle_ai("cloud")).pack(side="left")
        provider = ttk.Combobox(cloud_row, textvariable=self.ai_provider, state="readonly",
                                values=list(CLOUD_PRESETS), width=9)
        provider.pack(side="left", padx=(8, 0))
        provider.bind("<<ComboboxSelected>>", self.choose_provider)
        ttk.Label(cloud_row, text="Modelo:").pack(side="left", padx=(8, 4))
        ttk.Entry(cloud_row, textvariable=self.ai_cloud_model, width=24).pack(side="left")

        key_row = ttk.Frame(outer)
        key_row.pack(fill="x", pady=(4, 0))
        ttk.Label(key_row, text="URL:").pack(side="left")
        ttk.Entry(key_row, textvariable=self.ai_cloud_url, width=52).pack(side="left", padx=(4, 8))
        ttk.Label(key_row, text="API key:").pack(side="left")
        ttk.Entry(key_row, textvariable=self.ai_key, show="*", width=24).pack(side="left", padx=4)

        action_row = ttk.Frame(outer)
        action_row.pack(fill="x", pady=4)
        ttk.Button(action_row, text="Preview diff", command=self.preview_diff).pack(side="left")
        ttk.Button(action_row, text="Asistente y memoria…",
                   command=self.open_assistant).pack(side="right")
        ttk.Button(action_row, text="Apply approved change", command=self.apply_change).pack(side="left", padx=6)
        ttk.Button(action_row, text="Refresh backups", command=self.refresh_backups).pack(side="left")

        ttk.Label(outer, text="4. Diff preview").pack(anchor="w")
        self.diff_output = tk.Text(outer, wrap="none", height=8, state="disabled",
                                   font=("Consolas", 9), padx=8, pady=8)
        self.diff_output.pack(fill="both", expand=True, pady=4)

        restore_row = ttk.Frame(outer)
        restore_row.pack(fill="x", pady=4)
        ttk.Label(restore_row, text="Backup:").pack(side="left")
        self.backup_box = ttk.Combobox(restore_row, textvariable=self.selected_backup, state="readonly", width=35)
        self.backup_box.pack(side="left", padx=6)
        ttk.Button(restore_row, text="Restore selected backup", command=self.restore).pack(side="left")

        footer = ttk.Frame(outer)
        footer.pack(fill="x", pady=(8, 0))
        ttk.Label(footer, text="BloxBot prototype • No Luau code is executed").pack(side="left")
        ttk.Button(footer, text="Close", command=self.close).pack(side="right")


    def _schedule_connection_check(self, delay_ms=3000):
        if self._closing:
            return
        if self._connection_timer_id is not None:
            try:
                self.root.after_cancel(self._connection_timer_id)
            except tk.TclError:
                pass
        self._connection_timer_id = self.root.after(delay_ms, self.refresh_connection)

    def refresh_connection(self):
        """Start a non-blocking read of the local companion health endpoint."""
        self._connection_timer_id = None
        if self._closing or self._connection_check_running:
            return

        self._connection_check_running = True
        self.connection.set("BloxBot service: checking local connection…")
        worker = threading.Thread(target=self._fetch_connection_status, daemon=True)
        worker.start()
        self.root.after(100, self._poll_connection_result)

    def _fetch_connection_status(self):
        try:
            with urlopen("http://127.0.0.1:8765/health", timeout=1.2) as response:
                if response.status != 200:
                    raise OSError(f"HTTP {response.status}")
                data = json.loads(response.read(8192).decode("utf-8"))

            if not isinstance(data, dict) or data.get("app") != "BloxBot" or data.get("status") != "running":
                raise ValueError("Unexpected response from local service")

            if data.get("studio_connected") is True:
                place = data.get("place_id")
                game = data.get("game_id")
                version = data.get("place_version")
                place_text = place if place is not None else "—"
                game_text = game if game is not None else "—"
                version_text = version if version is not None else "—"
                result = (
                    f"Studio: CONNECTED | Place ID: {place_text} | "
                    f"Game ID: {game_text} | Version: {version_text}"
                )
            else:
                result = "Studio: NOT CONNECTED | Start app.py, then click BloxBot in Studio."
        except (OSError, ValueError, TypeError):
            result = "BloxBot service: OFFLINE | Start app.py in the repository folder."
        except Exception as exc:
            result = f"BloxBot service: connection check failed ({exc})."

        self._connection_results.put(result)

    def _poll_connection_result(self):
        if self._closing:
            return
        try:
            result = self._connection_results.get_nowait()
        except queue.Empty:
            self.root.after(100, self._poll_connection_result)
            return

        self._connection_check_running = False
        self.connection.set(result)
        self._schedule_connection_check(3000)

    def export_studio_scan(self):
        """Let the user choose a destination, then export a sanitized report off the UI thread."""
        if self._closing or self._export_running:
            return
        destination = filedialog.asksaveasfilename(
            title="Export BloxBot Studio report",
            defaultextension=".json",
            filetypes=(("JSON report", "*.json"), ("All files", "*.*")),
            initialfile="bloxbot-studio-report.json",
            confirmoverwrite=True,
        )
        if not destination:
            return

        self._export_running = True
        self.export_button.configure(state="disabled")
        self.sarif_export_button.configure(state="disabled")
        self.status.set("Exporting report. Script source and tokens are excluded…")
        threading.Thread(
            target=self._write_studio_report_export,
            args=(destination,),
            daemon=True,
        ).start()
        self.root.after(100, self._poll_export_result)

    def _write_studio_report_export(self, destination):
        temporary_path = None
        try:
            with urlopen("http://127.0.0.1:8765/studio/scan/latest", timeout=3.0) as response:
                if response.status != 200:
                    raise OSError(f"HTTP {response.status}")
                raw = response.read(8_000_001)
            if len(raw) > 8_000_000:
                raise ValueError("Studio scan report exceeds the 8 MB export limit.")

            report = json.loads(raw.decode("utf-8"))
            cleaned = prepare_report_export(report)
            target = Path(destination).expanduser().resolve()
            if not target.parent.is_dir():
                raise ValueError("The selected destination folder does not exist.")

            with tempfile.NamedTemporaryFile(
                mode="w",
                encoding="utf-8",
                newline="\n",
                prefix=f".{target.name}.",
                suffix=".tmp",
                dir=str(target.parent),
                delete=False,
            ) as temporary:
                temporary_path = temporary.name
                json.dump(cleaned, temporary, ensure_ascii=False, indent=2)
                temporary.write("\n")
                temporary.flush()
                os.fsync(temporary.fileno())

            os.replace(temporary_path, target)
            temporary_path = None
            self._export_results.put(("success", str(target)))
        except HTTPError as exc:
            if exc.code == 404:
                message = "No completed Studio scan exists yet. Run Scan Explorer + scripts first."
            else:
                message = f"Could not export Studio scan (HTTP {exc.code})."
            self._export_results.put(("error", message))
        except (OSError, ValueError, TypeError, json.JSONDecodeError) as exc:
            self._export_results.put(("error", f"Export failed: {exc}"))
        except Exception as exc:
            self._export_results.put(("error", f"Unexpected report export error: {exc}"))
        finally:
            if temporary_path:
                try:
                    os.unlink(temporary_path)
                except OSError:
                    pass

    def export_studio_sarif(self):
        """Export static review findings as SARIF 2.1.0 without source code."""
        if self._closing or self._export_running:
            return
        destination = filedialog.asksaveasfilename(
            title="Export BloxBot SARIF findings",
            defaultextension=".sarif",
            filetypes=(("SARIF report", "*.sarif"), ("JSON report", "*.json"), ("All files", "*.*")),
            initialfile="bloxbot-studio-findings.sarif",
            confirmoverwrite=True,
        )
        if not destination:
            return

        self._export_running = True
        self.export_button.configure(state="disabled")
        self.sarif_export_button.configure(state="disabled")
        self.status.set("Preparing SARIF findings. Source code and tokens are excluded…")
        threading.Thread(
            target=self._write_studio_sarif_export,
            args=(destination,),
            daemon=True,
        ).start()
        self.root.after(100, self._poll_sarif_export_result)

    def _write_studio_sarif_export(self, destination):
        temporary_path = None
        try:
            with urlopen("http://127.0.0.1:8765/studio/scan/latest", timeout=3.0) as response:
                if response.status != 200:
                    raise OSError(f"HTTP {response.status}")
                raw = response.read(8_000_001)
            if len(raw) > 8_000_000:
                raise ValueError("Studio scan report exceeds the 8 MB export limit.")

            report = json.loads(raw.decode("utf-8"))
            sarif = prepare_sarif_export(report)
            target = Path(destination).expanduser().resolve()
            if not target.parent.is_dir():
                raise ValueError("The selected destination folder does not exist.")

            with tempfile.NamedTemporaryFile(
                mode="w",
                encoding="utf-8",
                newline="\n",
                prefix=f".{target.name}.",
                suffix=".tmp",
                dir=str(target.parent),
                delete=False,
            ) as temporary:
                temporary_path = temporary.name
                json.dump(sarif, temporary, ensure_ascii=False, indent=2)
                temporary.write("\n")
                temporary.flush()
                os.fsync(temporary.fileno())

            os.replace(temporary_path, target)
            temporary_path = None
            self._sarif_export_results.put(("success", str(target)))
        except HTTPError as exc:
            if exc.code == 404:
                message = "No completed Studio scan exists yet. Run Scan Explorer + scripts first."
            else:
                message = f"Could not export Studio findings (HTTP {exc.code})."
            self._sarif_export_results.put(("error", message))
        except (OSError, ValueError, TypeError, json.JSONDecodeError) as exc:
            self._sarif_export_results.put(("error", f"SARIF export failed: {exc}"))
        except Exception as exc:
            self._sarif_export_results.put(("error", f"Unexpected SARIF export error: {exc}"))
        finally:
            if temporary_path:
                try:
                    os.unlink(temporary_path)
                except OSError:
                    pass

    def _poll_sarif_export_result(self):
        if self._closing:
            return
        try:
            status, result = self._sarif_export_results.get_nowait()
        except queue.Empty:
            self.root.after(100, self._poll_sarif_export_result)
            return

        self._export_running = False
        self.export_button.configure(state="normal")
        self.sarif_export_button.configure(state="normal")
        if status == "success":
            self.status.set("SARIF report exported. It contains review hints, not source code.")
            messagebox.showinfo("SARIF exported", f"Saved report to:\n{result}")
        else:
            self.status.set("SARIF export failed.")
            messagebox.showerror("SARIF export", result)

    def _poll_export_result(self):
        if self._closing:
            return
        try:
            status, result = self._export_results.get_nowait()
        except queue.Empty:
            self.root.after(100, self._poll_export_result)
            return

        self._export_running = False
        self.export_button.configure(state="normal")
        self.sarif_export_button.configure(state="normal")
        if status == "success":
            self.status.set("Studio report exported. The JSON file contains no script source or auth token.")
            messagebox.showinfo("Report exported", f"Saved report to:\n{result}")
        else:
            self.status.set("Studio report export failed.")
            messagebox.showerror("Report export", result)

    def load_studio_scan(self):
        """Load the latest read-only Studio report without blocking the Tkinter UI."""
        if self._closing or self._studio_scan_fetch_running:
            return
        self._studio_scan_fetch_running = True
        self.status.set("Loading the latest read-only Studio scan…")
        threading.Thread(target=self._fetch_studio_scan, daemon=True).start()
        self.root.after(100, self._poll_studio_scan)

    def _fetch_studio_scan(self):
        try:
            with urlopen("http://127.0.0.1:8765/studio/scan/latest", timeout=3.0) as response:
                if response.status != 200:
                    raise OSError(f"HTTP {response.status}")
                raw = response.read(8_000_001)
            if len(raw) > 8_000_000:
                raise ValueError("Studio scan report exceeds the 8 MB display limit.")
            data = json.loads(raw.decode("utf-8"))
            if not isinstance(data, dict) or data.get("ok") is not True:
                raise ValueError("The local service returned an invalid scan report.")

            metadata = data.get("metadata") or {}
            summary = data.get("summary") or {}
            lines = [
                "ROBLOX STUDIO — READ-ONLY SCAN",
                "=" * 60,
                f"Place ID: {metadata.get('place_id') if metadata.get('place_id') is not None else '—'}",
                f"Game ID: {metadata.get('game_id') if metadata.get('game_id') is not None else '—'}",
                f"Place version: {metadata.get('place_version') if metadata.get('place_version') is not None else '—'}",
                f"Completed: {data.get('completed_at', '—')}",
                "",
                "SUMMARY",
                "-" * 60,
                f"Explorer objects: {summary.get('instance_count', 0)}",
                f"Scripts found: {summary.get('script_count', 0)}",
                f"Scripts analysed: {summary.get('analyzed_scripts', 0)}",
                f"Scripts skipped: {summary.get('skipped_scripts', 0)}",
                f"Warnings: {summary.get('warning_count', 0)}",
                f"Review hints: {summary.get('info_count', 0)}",
                f"Additional hints omitted by safety limit: {summary.get('omitted_finding_count', 0)}",
                f"Duplicate script groups: {summary.get('duplicate_script_group_count', 0)}",
                f"ModuleScripts with no detected textual reference: {summary.get('possible_unreferenced_module_count', 0)}",
                "",
                "CHANGES SINCE PREVIOUS SCAN",
                "-" * 60,
            ]
            changes = data.get("changes") or {}
            counts = changes.get("counts") or {}
            if not changes.get("available"):
                lines.append(
                    f"First scan: baseline saved for {changes.get('baseline_scripts', 0)} script(s)."
                )
            else:
                lines.append(
                    "Added: {added} | Removed: {removed} | Modified: {modified} | "
                    "Unchanged: {unchanged} | Unavailable: {unavailable} | Recovered: {recovered}".format(
                        added=counts.get("added", 0),
                        removed=counts.get("removed", 0),
                        modified=counts.get("modified", 0),
                        unchanged=counts.get("unchanged", 0),
                        unavailable=counts.get("unavailable", 0),
                        recovered=counts.get("recovered", 0),
                    )
                )
                for item in changes.get("items", []):
                    detail = f" — {item.get('reason')}" if item.get("reason") else ""
                    lines.append(
                        f"  [{item.get('status', 'changed').upper()}] "
                        f"{item.get('path', '—')}{detail}"
                    )
                if not changes.get("items"):
                    lines.append("No script changes detected.")
            lines.extend([
                "",
                "SCRIPT ANALYSIS",
                "-" * 60,
            ])

            scripts = data.get("scripts", [])
            for script in scripts:
                lines.append(f"{script.get('class_name', 'Script')}: {script.get('path', '—')}")
                lines.append(
                    f"  {script.get('line_count', 0)} lines | "
                    f"{script.get('byte_count', 0)} bytes | SHA-256 {script.get('sha256', '—')}"
                )
                omitted = script.get("findings_truncated", 0)
                if omitted:
                    lines.append(f"  Additional hints omitted by safety limit: {omitted}")

            studio_findings = [
                (script, finding)
                for script in scripts
                for finding in (script.get("findings") or [])
            ]
            risk_order = {"alto": 0, "medio": 1, "bajo": 2}
            studio_findings.sort(key=lambda item: (
                risk_order.get(item[1].get("nivel", "bajo"), 3),
                item[0].get("path", ""), item[1].get("line", 0),
            ))
            if not studio_findings:
                lines.append("No automated review hints.")
            for script, finding in studio_findings:
                lines.append(
                    f"  [{finding.get('nivel', 'bajo').upper()}] "
                    f"{finding.get('titulo', finding.get('code', 'Aviso'))} — "
                    f"{script.get('path', '—')}:{finding.get('line', '?')}"
                )
                lines.append(f"      {finding.get('explicacion', finding.get('message', 'Revisa este aviso.'))}")
                lines.append(f"      Qué revisar: {finding.get('que_revisar', 'Revisa manualmente este aviso.')}")
            skipped = data.get("skipped_scripts", [])
            if skipped:
                lines.extend(["SKIPPED SCRIPTS", "-" * 60])
                for script in skipped:
                    lines.append(f"  {script.get('path', '—')}: {script.get('reason', 'source unavailable')}")

            duplicates = data.get("duplicate_script_groups", [])
            if duplicates:
                lines.extend(["", "EXACT SCRIPT DUPLICATES", "-" * 60])
                for group in duplicates:
                    lines.append("  =  ".join(group))

            unreferenced_modules = data.get("possible_unreferenced_modules", [])
            if unreferenced_modules:
                lines.extend([
                    "",
                    "MODULES WITH NO DETECTED TEXTUAL REFERENCE",
                    "-" * 60,
                    data.get("module_reference_note", (
                        "These are review candidates, not proof that a ModuleScript is unused."
                    )),
                ])
                lines.extend(f"  {path}" for path in unreferenced_modules)

            lines.extend(["", "EXPLORER INVENTORY", "-" * 60])
            for item in data.get("inventory", []):
                depth = max(0, min(20, int(item.get("depth", 0))))
                indent = "  " * depth
                lines.append(
                    f"{indent}{item.get('name', '—')} "
                    f"[{item.get('class_name', 'Instance')}] — {item.get('path', '—')}"
                )

            lines.extend([
                "",
                "Analysis is heuristic only: findings are review hints, not proof of a defect.",
                "Raw script source is not retained by the local service after analysis.",
                "No scripts or Studio objects were changed.",
            ])
            self._studio_scan_results.put(("success", "\n".join(lines)))
        except HTTPError as exc:
            if exc.code == 404:
                message = "No completed Studio scan is available. Open Roblox Studio, connect BloxBot, then click Scan Explorer + scripts."
            else:
                message = f"Could not load Studio scan (HTTP {exc.code})."
            self._studio_scan_results.put(("error", message))
        except (OSError, ValueError, TypeError, json.JSONDecodeError) as exc:
            self._studio_scan_results.put(("error", f"Could not load Studio scan: {exc}"))
        except Exception as exc:
            self._studio_scan_results.put(("error", f"Unexpected Studio scan error: {exc}"))

    def _poll_studio_scan(self):
        if self._closing:
            return
        try:
            status, result = self._studio_scan_results.get_nowait()
        except queue.Empty:
            self.root.after(100, self._poll_studio_scan)
            return

        self._studio_scan_fetch_running = False
        if status == "success":
            self._write(self.output, result)
            self.status.set("Latest Studio scan loaded. Analysis is read-only.")
        else:
            self.status.set("Studio scan unavailable.")
            messagebox.showerror("Studio scan", result)

    def close(self):
        self._closing = True
        if self._connection_timer_id is not None:
            try:
                self.root.after_cancel(self._connection_timer_id)
            except tk.TclError:
                pass
            self._connection_timer_id = None
        self.root.destroy()

    def choose_folder(self):
        selected = filedialog.askdirectory(title="Select your Roblox project folder")
        if selected:
            self.folder.set(selected)
            self._last_project_scan = None
            self.project_sarif_export_button.configure(state="disabled")
            self.reviewed_sha256 = None
            self.reviewed_proposal_sha256 = None
            self.reviewed_script_path = None
            self.reviewed_new_path = None
            self.reviewed_new_sha256 = None
            self._write(self.diff_output, "Select a script and preview changes.")
            self.status.set("Folder selected. Click Scan project.")
            self.script_box["values"] = ()
            self.backup_box["values"] = ()

    def _write(self, widget, content):
        widget.configure(state="normal")
        widget.delete("1.0", "end")
        widget.insert("end", content)
        widget.configure(state="disabled")

    def _root(self):
        folder = self.folder.get().strip()
        if not folder:
            raise ValueError("Choose a project folder first.")
        return Path(folder).expanduser().resolve(strict=True)

    def scan(self):
        """Run local folder scanning in a worker so large projects do not freeze Tkinter."""
        if self._closing or self._project_scan_running:
            return
        try:
            root = self._root()
        except (OSError, ValueError) as exc:
            messagebox.showerror("Could not scan folder", str(exc))
            self.status.set("Scan failed.")
            return

        self._project_scan_running = True
        self.project_scan_button.configure(state="disabled")
        self.status.set("Scanning scripts and preparing static review…")
        threading.Thread(
            target=self._run_project_scan,
            args=(root,),
            daemon=True,
        ).start()
        self.root.after(100, self._poll_project_scan)

    def _run_project_scan(self, root):
        try:
            result = scan_project(root)
            self._project_scan_results.put(("success", result))
        except (OSError, ValueError) as exc:
            self._project_scan_results.put(("error", str(exc)))
        except Exception as exc:
            self._project_scan_results.put(("error", f"Unexpected scan error: {exc}"))

    def _poll_project_scan(self):
        if self._closing:
            return
        try:
            status, result = self._project_scan_results.get_nowait()
        except queue.Empty:
            self.root.after(100, self._poll_project_scan)
            return

        self._project_scan_running = False
        self.project_scan_button.configure(state="normal")
        if status == "error":
            messagebox.showerror("Could not scan folder", result)
            self.status.set("Scan failed.")
            return
        self._display_project_scan(result)

    def _display_project_scan(self, result):
        self._last_project_scan = result
        self.project_sarif_export_button.configure(state="normal")
        finding_counts = result.get("finding_counts", {})
        lines = [
            "PROJECT SCAN",
            "=" * 50,
            f"Folder: {result['root']}",
            f"Source files found: {result['script_count']}",
            f"Source bytes read: {result.get('total_source_bytes', 0):,}",
            "Languages: " + ", ".join(
                f"{language} ({count})"
                for language, count in result.get("language_counts", {}).items()
            ),
            f"Review warnings: {finding_counts.get('warning', 0)}",
            f"Informational hints: {finding_counts.get('info', 0)}",
            "",
            "SCRIPTS",
            "-" * 50,
        ]
        lines.extend(f"  • {name}" for name in result["scripts"] or ["No supported source files found."])

        review_items = [
            (report["path"], finding)
            for report in result.get("analysis", [])
            for finding in report.get("findings", [])
        ]
        risk_order = {"alto": 0, "medio": 1, "bajo": 2}
        review_items.sort(key=lambda item: (
            risk_order.get(item[1].get("nivel", "bajo"), 3),
            item[0], item[1].get("line", 0),
        ))
        lines.extend(["", "STATIC REVIEW HINTS", "-" * 50])
        if not review_items:
            lines.append("No automated review hints found.")
        for path, finding in review_items[:100]:
            lines.append(
                f"  [{finding.get('nivel', 'bajo').upper()}] "
                f"{finding.get('titulo', finding.get('code', 'Aviso'))} — "
                f"{path}:{finding.get('line', '?')}"
            )
            lines.append(f"      {finding.get('explicacion', finding.get('message', 'Revisa este aviso.'))}")
            lines.append(f"      Qué revisar: {finding.get('que_revisar', 'Revisa manualmente este aviso.')}")
        omitted = max(0, len(review_items) - 100) + result.get("truncated_finding_count", 0)
        if omitted:
            lines.append(f"  {omitted} additional hint(s) not displayed.")

        lines.extend(["", "EXACT DUPLICATES", "-" * 50])
        for group in result["duplicate_groups"] or [["None found."]]:
            lines.append("  • " + "  =  ".join(group))
        if result["skipped_large_files"]:
            lines.extend(["", "SKIPPED LARGE FILES", "-" * 50])
            lines.extend(f"  • {name}" for name in result["skipped_large_files"])
        if result["unreadable_files"]:
            lines.extend(["", "UNREADABLE FILES", "-" * 50])
            lines.extend(f"  • {name}" for name in result["unreadable_files"])
        if result.get("scan_limit_reached"):
            lines.extend([
                "",
                "SAFETY LIMIT REACHED",
                f"Scan stopped at {result.get('scan_limits', {}).get('max_scripts', 0):,} scripts "
                "or the total source-byte limit. More scripts may remain unscanned.",
            ])
        lines.extend([
            "",
            "Heuristic findings are review hints, not proof of defects or syntax errors.",
            "Scanning is read-only; BloxBot did not execute or change project files.",
        ])
        self._write(self.output, "\n".join(lines))
        # Editing remains limited to Lua/Luau; other languages are inspection-only.
        self.script_box["values"] = [
            name for name in result["scripts"]
            if Path(name).suffix.lower() in {".lua", ".luau"}
        ]
        self.status.set(f"Scan complete: {result['script_count']} source file(s) found.")
        self.refresh_backups()


    def export_project_sarif(self):
        """Export the most recent local folder scan without exposing absolute paths."""
        if self._closing or self._project_sarif_export_running:
            return
        if not isinstance(self._last_project_scan, dict):
            messagebox.showerror("Project SARIF export", "Scan a local project folder first.")
            return

        destination = filedialog.asksaveasfilename(
            title="Export local project SARIF findings",
            defaultextension=".sarif",
            filetypes=(("SARIF report", "*.sarif"), ("JSON report", "*.json"), ("All files", "*.*")),
            initialfile="bloxbot-project-findings.sarif",
            confirmoverwrite=True,
        )
        if not destination:
            return

        # Snapshot the completed result so a later scan cannot change this export.
        scan_snapshot = self._last_project_scan
        self._project_sarif_export_running = True
        self.project_sarif_export_button.configure(state="disabled")
        self.status.set("Exporting local project findings. Absolute folder path and source code are excluded…")
        threading.Thread(
            target=self._write_project_sarif_export,
            args=(scan_snapshot, destination),
            daemon=True,
        ).start()
        self.root.after(100, self._poll_project_sarif_export_result)

    def _write_project_sarif_export(self, scan_result, destination):
        temporary_path = None
        try:
            sarif = prepare_project_sarif_export(scan_result)
            target = Path(destination).expanduser().resolve()
            if not target.parent.is_dir():
                raise ValueError("The selected destination folder does not exist.")

            with tempfile.NamedTemporaryFile(
                mode="w",
                encoding="utf-8",
                newline="\n",
                prefix=f".{target.name}.",
                suffix=".tmp",
                dir=str(target.parent),
                delete=False,
            ) as temporary:
                temporary_path = temporary.name
                json.dump(sarif, temporary, ensure_ascii=False, indent=2)
                temporary.write("\n")
                temporary.flush()
                os.fsync(temporary.fileno())

            os.replace(temporary_path, target)
            temporary_path = None
            self._project_sarif_export_results.put(("success", str(target)))
        except (OSError, ValueError, TypeError) as exc:
            self._project_sarif_export_results.put(("error", f"Project SARIF export failed: {exc}"))
        except Exception as exc:
            self._project_sarif_export_results.put(
                ("error", f"Unexpected project SARIF export error: {exc}")
            )
        finally:
            if temporary_path:
                try:
                    os.unlink(temporary_path)
                except OSError:
                    pass

    def _poll_project_sarif_export_result(self):
        if self._closing:
            return
        try:
            status, result = self._project_sarif_export_results.get_nowait()
        except queue.Empty:
            self.root.after(100, self._poll_project_sarif_export_result)
            return

        self._project_sarif_export_running = False
        self.project_sarif_export_button.configure(
            state="normal" if self._last_project_scan is not None else "disabled"
        )
        if status == "success":
            self.status.set("Local project SARIF exported. It contains review hints, not source code.")
            messagebox.showinfo("Project SARIF exported", f"Saved report to:\n{result}")
        else:
            self.status.set("Project SARIF export failed.")
            messagebox.showerror("Project SARIF export", result)

    def load_script(self):
        try:
            root = self._root()
            relative = self.selected_script.get()
            if not relative:
                raise ValueError("Choose a script from the list.")
            target, relative = _safe_target(root, relative)
            target = target.resolve(strict=True)
            if not target.is_file():
                raise ValueError("Choose a regular script file.")
            content = _read_script_bytes_limited(target).decode("utf-8")
            self.proposal.delete("1.0", "end")
            self.proposal.insert("1.0", content)
            self.reviewed_sha256 = None
            self.status.set(f"Loaded {relative}. Original file is still unchanged.")
            self.preview_diff()
        except (OSError, ValueError) as exc:
            messagebox.showerror("Cannot load script", str(exc))

    def preview_diff(self):
        """Review the exact original file and proposed text before approval."""
        self.reviewed_sha256 = None
        self.reviewed_proposal_sha256 = None
        self.reviewed_script_path = None
        self.reviewed_new_path = None
        self.reviewed_new_sha256 = None
        try:
            root = self._root()
            relative = self.selected_script.get()
            if not relative:
                raise ValueError("Choose and load a script first.")

            unresolved_target = root / relative
            if unresolved_target.is_symlink():
                raise ValueError("Symbolic links are not allowed as edit targets.")
            target = unresolved_target.resolve(strict=True)
            target.relative_to(root)
            if target.suffix.lower() not in {".lua", ".luau"} or not target.is_file():
                raise ValueError("Choose a regular .lua or .luau script.")

            original_bytes = _read_script_bytes_limited(target)
            original = original_bytes.decode("utf-8")
            proposed = self.proposal.get("1.0", "end-1c")
            diff = make_diff(relative, original, proposed)

            self.reviewed_sha256 = hashlib.sha256(original_bytes).hexdigest()
            self.reviewed_proposal_sha256 = hashlib.sha256(proposed.encode("utf-8")).hexdigest()
            self.reviewed_script_path = relative
            self._write(self.diff_output, diff or "No differences.")
            self.status.set("Diff preview ready. Review this exact diff before applying.")
            return True
        except (OSError, ValueError, UnicodeDecodeError) as exc:
            self.reviewed_sha256 = None
            self.reviewed_proposal_sha256 = None
            self.reviewed_script_path = None
            self._write(self.diff_output, "Preview unavailable. No changes are approved.")
            messagebox.showerror("Cannot create diff", str(exc))
            return False

    def apply_change(self):
        try:
            root = self._root()
            relative = self.selected_script.get()
            if (
                not relative
                or self.reviewed_script_path != relative
                or self.reviewed_sha256 is None
                or self.reviewed_proposal_sha256 is None
            ):
                raise ValueError("Preview the diff for this exact script before approving the change.")

            proposed = self.proposal.get("1.0", "end-1c")
            proposed_hash = hashlib.sha256(proposed.encode("utf-8")).hexdigest()
            if proposed_hash != self.reviewed_proposal_sha256:
                raise ValueError("The proposed code changed after preview. Preview the diff again.")

            unresolved_target = root / relative
            if unresolved_target.is_symlink():
                raise ValueError("Symbolic links are not allowed as edit targets.")
            target = unresolved_target.resolve(strict=True)
            target.relative_to(root)
            current_hash = hashlib.sha256(_read_script_bytes_limited(target)).hexdigest()
            if current_hash != self.reviewed_sha256:
                raise ValueError("The original file changed after preview. Review a new diff before applying.")

            if self.diff_output.get("1.0", "end-1c") == "No differences.":
                self.status.set("No changes to apply.")
                return

            approved = messagebox.askyesno(
                "Confirm file modification",
                f"Apply the reviewed proposal to:\n{relative}\n\n"
                "A verified backup will be created first. This action changes your project file. Continue?"
            )
            if not approved:
                self.status.set("Change cancelled. Original file remains unchanged.")
                return

            result = apply_proposal(
                root, relative, proposed,
                approved=True, expected_original_sha256=self.reviewed_sha256
            )
            self.reviewed_sha256 = None
            self.reviewed_proposal_sha256 = None
            self.reviewed_script_path = None
            self.status.set(f"Applied {result['target']}. Backup: {result['backup_id']}")
            messagebox.showinfo("Change applied", f"Verified backup created:\n{result['backup_file']}")
            self.refresh_backups()
            self.preview_diff()
        except (OSError, ValueError) as exc:
            self.reviewed_sha256 = None
            self.reviewed_proposal_sha256 = None
            self.reviewed_script_path = None
            messagebox.showerror("Change not applied", str(exc))

    def choose_provider(self, _event=None):
        url, model = CLOUD_PRESETS[self.ai_provider.get()]
        self.ai_cloud_url.set(url)
        self.ai_cloud_model.set(model)

    def toggle_ai(self, chosen=None):
        # Only one of the two can be on.
        if chosen == "local" and self.ai_enabled.get():
            self.ai_cloud.set(False)
        elif chosen == "cloud" and self.ai_cloud.get():
            self.ai_enabled.set(False)
        on = self.ai_enabled.get() or self.ai_cloud.get()
        state = "normal" if on and not self._ai_running else "disabled"
        self.ai_explain_button.configure(state=state)
        self.ai_fix_button.configure(state=state)

    def _ai_context(self):
        """What an AI answer belongs to; if it changes, the answer is stale."""
        return (self.folder.get(), self.selected_script.get(), self.proposal.get("1.0", "end-1c"))

    def ask_ai(self, kind):
        """Ask the chosen model about the selected file. Never writes to disk."""
        cloud_on = self.ai_cloud.get()
        if self._closing or self._ai_running or not (cloud_on or self.ai_enabled.get()):
            return
        try:
            relative = self.selected_script.get()
            if not relative:
                raise ValueError("Elige un script de la lista.")
            target, _ = _safe_target(self._root(), relative)
            source = _read_script_bytes_limited(target).decode("utf-8")
            context = self._ai_context()
            unsaved = context[2].replace("\r\n", "\n") not in ("", source.replace("\r\n", "\n"))
            if kind == "fix" and unsaved and not messagebox.askyesno(
                "Reemplazar propuesta",
                "El cuadro de propuesta tiene texto distinto al archivo. "
                "La sugerencia de la IA lo reemplazará. ¿Continuar?",
            ):
                return
            model, cloud = self.ai_model.get(), None
            if cloud_on:
                check_source(source)
                url, model, key, host = check_cloud(
                    self.ai_cloud_url.get(), self.ai_cloud_model.get(), self.ai_key.get())
                if not messagebox.askyesno(
                    "Enviar script a internet",
                    f"Este script SALDRÁ de tu PC:\n\n{relative} ({len(source.encode('utf-8'))} bytes)"
                    f"\n\nSe enviará completo, con los avisos, a:\n{host}\nModelo: {model}\n\n"
                    "El proveedor puede guardarlo o usarlo, y puede cobrarte. "
                    "No lo envíes si tiene contraseñas, claves o datos personales.\n\n¿Enviar?",
                    icon="warning", default="no",
                ):
                    self.status.set("No se envió nada.")
                    return
                cloud = (url, key)
        except (OSError, ValueError) as exc:
            messagebox.showerror("IA", str(exc))
            return

        self._ai_running = True
        self.toggle_ai()
        self.status.set("Consultando la IA… puede tardar unos minutos.")
        threading.Thread(
            target=self._run_ai,
            args=(kind, model, source, context, cloud),
            daemon=True,
        ).start()
        self.root.after(100, self._poll_ai)

    def _run_ai(self, kind, model, source, context, cloud=None):
        try:
            ask = suggest_fix if kind == "fix" else explain_warnings
            self._ai_results.put((kind, context, ask(model, source, cloud), None))
        except ValueError as exc:
            self._ai_results.put((kind, context, None, str(exc)))
        except Exception as exc:
            # Only the error type: the message could contain the request or key.
            self._ai_results.put((kind, context, None, f"Error inesperado de la IA ({type(exc).__name__})."))

    def _poll_ai(self):
        if self._closing:
            return
        try:
            kind, context, text, error = self._ai_results.get_nowait()
        except queue.Empty:
            self.root.after(100, self._poll_ai)
            return

        self._ai_running = False
        self.toggle_ai()
        if kind == "assist":
            self._show_assistant_answer(context, text, error)
            return
        if not (self.ai_enabled.get() or self.ai_cloud.get()):
            self.status.set("IA desactivada. La respuesta se descartó.")
        elif error:
            self.status.set("La IA no respondió. Nada cambió.")
            messagebox.showerror("IA", error)
        elif context != self._ai_context():
            self.status.set("Cambiaste el script o la propuesta. La respuesta de la IA se descartó.")
        elif kind == "explain":
            self._write(self.output, "EXPLICACIÓN DE LA IA (puede equivocarse)\n\n" + text)
            self.status.set("Explicación lista. No se cambió ningún archivo.")
        else:
            self.reviewed_sha256 = None
            self.reviewed_proposal_sha256 = None
            self.reviewed_script_path = None
            self.reviewed_new_path = None
            self.reviewed_new_sha256 = None
            self.proposal.delete("1.0", "end")
            self.proposal.insert("1.0", text)
            self._write(self.diff_output, "Pulsa Preview diff para revisar la sugerencia de la IA.")
            self.status.set("Sugerencia de la IA (puede equivocarse). Revisa con Preview diff; nada se guardó.")

    def open_assistant(self):
        """Ask about the project, using notes the user can see and delete."""
        try:
            root = self._root()
            load_notes(root)
        except (OSError, ValueError) as exc:
            messagebox.showerror("Asistente", str(exc))
            return None
        window = tk.Toplevel(self.root)
        window.title("BloxBot: asistente y memoria")
        window.geometry("720x700")
        body = ttk.Frame(window, padding=12)
        body.pack(fill="both", expand=True)

        ttk.Label(body, text="Memoria de este proyecto (se guarda en tu PC)").pack(anchor="w")
        notes = tk.Listbox(body, height=6)
        notes.pack(fill="x", pady=4)
        note_row = ttk.Frame(body)
        note_row.pack(fill="x")
        note = ttk.Entry(note_row)
        note.pack(side="left", fill="x", expand=True)

        def refresh(items):
            notes.delete(0, "end")
            for item in items:
                notes.insert("end", item)

        def change(action):
            try:
                refresh(action())
            except (OSError, ValueError) as exc:
                messagebox.showerror("Memoria", str(exc), parent=window)
                return False
            return True

        def add():
            if change(lambda: add_note(root, note.get())):
                note.delete(0, "end")

        def delete():
            chosen = notes.curselection()
            change(lambda: delete_note(root, chosen[0] if chosen else -1))

        ttk.Button(note_row, text="Guardar nota", command=add).pack(side="left", padx=6)
        ttk.Button(note_row, text="Borrar elegida", command=delete).pack(side="left")
        refresh(load_notes(root))

        use_notes = tk.BooleanVar(window, value=True)
        use_project = tk.BooleanVar(window, value=True)
        use_script = tk.BooleanVar(window, value=False)
        for text, variable in (
            ("Usar mis notas", use_notes),
            ("Usar lista de scripts y avisos (del último Scan project)", use_project),
            ("Incluir el código del script elegido en la ventana principal", use_script),
        ):
            ttk.Checkbutton(body, text=text, variable=variable).pack(anchor="w")

        ttk.Label(body, text="Tu pregunta:").pack(anchor="w", pady=(8, 0))
        question = tk.Text(body, height=3, wrap="word")
        question.pack(fill="x", pady=4)
        ask = ttk.Button(body, text="Preguntar", command=lambda: self.ask_project(
            root, question.get("1.0", "end-1c"), use_notes.get(), use_project.get(),
            use_script.get(), window))
        ask.pack(anchor="w")
        ttk.Label(body, text="Respuesta (puede equivocarse; no se guarda ni cambia archivos):").pack(
            anchor="w", pady=(8, 0))
        answer = tk.Text(body, wrap="word", state="disabled", padx=8, pady=8)
        answer.pack(fill="both", expand=True)
        self._assistant_answer = answer
        window.ask_button = ask
        return window

    def ask_project(self, root, question, use_notes, use_project, use_script, parent=None):
        cloud_on = self.ai_cloud.get()
        if self._closing:
            return
        try:
            if self._ai_running:
                raise ValueError("La IA todavía está respondiendo. Espera un momento.")
            if not (cloud_on or self.ai_enabled.get()):
                raise ValueError("Activa primero la IA local o la IA en la nube en la ventana principal.")
            if self._root() != root:
                raise ValueError("Cambiaste de carpeta. Cierra y vuelve a abrir el asistente.")
            notes = load_notes(root) if use_notes else []
            summary = ""
            if use_project:
                scan = self._last_project_scan
                if not scan or scan.get("root") != str(root):
                    raise ValueError("Pulsa primero Scan project, o desmarca la lista de scripts.")
                summary = project_summary(scan)
            script = None
            if use_script:
                relative = self.selected_script.get()
                if not relative:
                    raise ValueError("Elige un script en la ventana principal.")
                target, relative = _safe_target(root, relative)
                script = (relative, _read_script_bytes_limited(target).decode("utf-8"))
            messages = assistant_messages(question, notes, summary, script)
            model, cloud = self.ai_model.get(), None
            if cloud_on:
                url, model, key, host = check_cloud(
                    self.ai_cloud_url.get(), self.ai_cloud_model.get(), self.ai_key.get())
                if not self.confirm_send(host, model, messages[-1]["content"], parent):
                    self.status.set("No se envió nada.")
                    return
                cloud = (url, key)
        except (OSError, ValueError) as exc:
            messagebox.showerror("Asistente", str(exc), parent=parent)
            return

        self._ai_running = True
        self.toggle_ai()
        self._write(self._assistant_answer, "Consultando la IA… puede tardar unos minutos.")
        threading.Thread(
            target=self._run_assistant, args=(model, messages, self.folder.get(), cloud), daemon=True,
        ).start()
        self.root.after(100, self._poll_ai)

    def confirm_send(self, host, model, content, parent=None):
        """Show everything that would leave the computer. Closing the window means no."""
        window = tk.Toplevel(parent or self.root)
        window.title("Enviar a internet")
        window.geometry("640x520")
        body = ttk.Frame(window, padding=12)
        body.pack(fill="both", expand=True)
        ttk.Label(body, wraplength=600, justify="left", text=(
            f"TODO el texto de abajo SALDRÁ de tu PC hacia:\n{host}\nModelo: {model}\n\n"
            "Incluye tu pregunta y, si aparecen, tus notas, nombres de scripts, avisos y código. "
            "El proveedor puede guardarlo o usarlo, y puede cobrarte."
        )).pack(anchor="w")
        accepted = tk.BooleanVar(window, value=False)
        buttons = ttk.Frame(body)
        buttons.pack(side="bottom", fill="x", pady=(8, 0))
        preview = tk.Text(body, wrap="word", padx=8, pady=8)
        preview.pack(fill="both", expand=True, pady=8)
        self._write(preview, content)

        def send():
            accepted.set(True)
            window.destroy()

        ttk.Button(buttons, text="Enviar", command=send).pack(side="left")
        cancel = ttk.Button(buttons, text="No enviar", command=window.destroy)
        cancel.pack(side="right")
        cancel.focus_set()
        window.transient(parent or self.root)
        window.wait_visibility()
        window.grab_set()
        window.wait_window()
        return accepted.get()

    def _run_assistant(self, model, messages, folder, cloud):
        try:
            self._ai_results.put(("assist", folder, ask_assistant(model, messages, cloud), None))
        except ValueError as exc:
            self._ai_results.put(("assist", folder, None, str(exc)))
        except Exception as exc:
            self._ai_results.put(("assist", folder, None, f"Error inesperado de la IA ({type(exc).__name__})."))

    def _show_assistant_answer(self, folder, text, error):
        if not (self.ai_enabled.get() or self.ai_cloud.get()):
            text = "IA desactivada. La respuesta se descartó."
        elif folder != self.folder.get():
            text = "Cambiaste de carpeta. La respuesta se descartó."
        elif error:
            text = error
        try:
            self._write(self._assistant_answer, text)
        except tk.TclError:
            pass  # the assistant window was closed

    def open_systems(self):
        """Window that shows a ready-made system and saves it only after approval."""
        window = tk.Toplevel(self.root)
        window.title("BloxBot: generar sistema")
        window.geometry("760x680")
        body = ttk.Frame(window, padding=12)
        body.pack(fill="both", expand=True)

        systems = ttk.Combobox(body, state="readonly", values=[s.name for s in SYSTEMS])
        systems.pack(fill="x")
        steps = ttk.Label(body, justify="left", wraplength=720)
        steps.pack(anchor="w", pady=8)
        files = ttk.Combobox(body, state="readonly")
        files.pack(fill="x")
        location = ttk.Label(body)
        location.pack(anchor="w", pady=4)
        buttons = ttk.Frame(body)
        buttons.pack(side="bottom", fill="x", pady=(8, 0))
        code = tk.Text(body, wrap="none", font=("Consolas", 9), padx=8, pady=8)
        code.pack(fill="both", expand=True)

        def current():
            return SYSTEMS[systems.current()]

        def show_file(_event=None):
            item = current().files[files.current()]
            location.configure(text="En Studio va en: " + item.location)
            self._write(code, item.source)

        def show_system(_event=None):
            steps.configure(text=current().steps)
            files.configure(values=[item.path for item in current().files])
            files.current(0)
            show_file()

        def copy():
            window.clipboard_clear()
            window.clipboard_append(current().files[files.current()].source)
            self.status.set("Script copiado. Pégalo en Studio.")

        systems.bind("<<ComboboxSelected>>", show_system)
        files.bind("<<ComboboxSelected>>", show_file)
        ttk.Button(buttons, text="Copiar este script", command=copy).pack(side="left")
        ttk.Button(buttons, text="Guardar en la carpeta del proyecto",
                   command=lambda: self.save_generated(current(), window)).pack(side="left", padx=6)
        ttk.Button(buttons, text="Cerrar", command=window.destroy).pack(side="right")
        systems.current(0)
        show_system()
        return window

    def save_generated(self, system, parent=None):
        try:
            root = self._root()
            paths = "\n".join(item.path for item in system.files)
            if not messagebox.askyesno(
                "Guardar sistema",
                f"Se crearán estos archivos en:\n{root}\n\n{paths}\n\n"
                "No se sobrescribe nada. ¿Guardar?",
                parent=parent, default="no",
            ):
                return
            save_system(root, system, approved=True)
        except (OSError, ValueError) as exc:
            messagebox.showerror("No se guardó", str(exc), parent=parent)
            return
        self.status.set("Sistema guardado. Cópialo a Studio; pulsa Scan project para verlo en la lista.")
        messagebox.showinfo("Guardado", "Scripts guardados. Ahora cópialos en Studio.", parent=parent)

    def insert_template(self):
        templates = {
            "Server Script": (
                "ServerScriptService/NewServer.server.lua",
                "-- Server-side script\nlocal Players = game:GetService(\"Players\")\n\n"
                "Players.PlayerAdded:Connect(function(player)\n"
                "    print(player.Name .. \" joined the game\")\n"
                "end)\n"
            ),
            "LocalScript": (
                "StarterPlayer/StarterPlayerScripts/NewClient.client.lua",
                "-- Client-side LocalScript\nlocal Players = game:GetService(\"Players\")\n"
                "local player = Players.LocalPlayer\n\n"
                "print(\"Client ready for\", player.Name)\n"
            ),
            "ModuleScript": (
                "ReplicatedStorage/Modules/NewModule.lua",
                "-- Reusable ModuleScript\nlocal NewModule = {}\n\n"
                "function NewModule.hello()\n"
                "    print(\"Hello from NewModule\")\n"
                "end\n\nreturn NewModule\n"
            ),
        }
        path, source = templates[self.script_template.get()]
        self.reviewed_sha256 = None
        self.reviewed_proposal_sha256 = None
        self.reviewed_script_path = None
        self.new_script_path.set(path)
        self.proposal.delete("1.0", "end")
        self.proposal.insert("1.0", source)
        self.reviewed_new_path = None
        self.reviewed_new_sha256 = None
        self.status.set(f"{self.script_template.get()} template inserted. Check the path and code before previewing.")

    def preview_new(self):
        self.reviewed_sha256 = None
        self.reviewed_proposal_sha256 = None
        self.reviewed_script_path = None
        try:
            result = preview_new_script(self._root(), self.new_script_path.get().strip(),
                                        self.proposal.get("1.0", "end-1c"))
            self.reviewed_new_path = result["target"]
            self.reviewed_new_sha256 = hashlib.sha256(
                self.proposal.get("1.0", "end-1c").encode("utf-8")).hexdigest()
            self._write(self.diff_output, result["diff"])
            self.status.set("New-script diff ready. Review it before creating the file.")
        except (OSError, ValueError) as exc:
            self.reviewed_new_path = None
            self.reviewed_new_sha256 = None
            messagebox.showerror("Cannot preview new script", str(exc))

    def create_new(self):
        try:
            relative = self.new_script_path.get().strip().replace("\\", "/")
            proposed = self.proposal.get("1.0", "end-1c")
            if not self.reviewed_new_path or self.reviewed_new_path != relative:
                raise ValueError("Preview this exact new-script path before creating it.")
            current_hash = hashlib.sha256(proposed.encode("utf-8")).hexdigest()
            if current_hash != self.reviewed_new_sha256:
                raise ValueError("The proposed code changed after review. Preview it again.")
            if not messagebox.askyesno("Confirm new script",
                    f"Create this new file?\n{relative}\n\nBloxBot will not overwrite an existing file. Continue?"):
                self.status.set("Creation cancelled. No file was created.")
                return
            result = create_script(self._root(), relative, proposed, approved=True,
                                   expected_proposed_sha256=self.reviewed_new_sha256)
            self.reviewed_new_path = None
            self.reviewed_new_sha256 = None
            self.status.set(f"Created {result['target']} and verified its SHA-256.")
            messagebox.showinfo("Script created", f"Created and verified:\n{result['target']}")
            self.scan()
        except (OSError, ValueError) as exc:
            self.reviewed_new_path = None
            self.reviewed_new_sha256 = None
            messagebox.showerror("Script not created", str(exc))

    def refresh_backups(self):
        try:
            backups = list_backups(self._root())
            values = [p.name for p in backups]
            self.backup_box["values"] = values
            self.selected_backup.set(values[0] if values else "")
        except (OSError, ValueError):
            self.backup_box["values"] = ()

    def restore(self):
        try:
            root = self._root()
            backup_id = self.selected_backup.get()
            if not backup_id:
                raise ValueError("There are no backups to restore.")
            if not messagebox.askyesno(
                "Confirm restore",
                f"Restore the selected backup ({backup_id})?\nThe current file will be replaced."
            ):
                return
            relative = restore_backup(root, backup_id, approved=True)
            self.status.set(f"Restored {relative} from backup {backup_id}.")
            messagebox.showinfo("Restore complete", f"Restored: {relative}")
            self.scan()
            if self.selected_script.get() == relative:
                self.load_script()
        except (OSError, ValueError) as exc:
            messagebox.showerror("Restore failed", str(exc))


def main():
    root = tk.Tk()
    BloxBotWindow(root)
    root.mainloop()


if __name__ == "__main__":
    main()
