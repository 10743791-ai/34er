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
from bloxbot_changes import MAX_FILE_BYTES, apply_proposal, create_script, list_backups, make_diff, preview_new_script, restore_backup
from bloxbot_report import prepare_report_export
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

    def _build(self):
        """Build the Figma-inspired dark desktop UI using lightweight Tkinter widgets."""
        self.root.title("BloxBot — Panel de escritorio")
        self.root.geometry("1080x780")
        self.root.minsize(760, 600)
        self.root.configure(bg="#0b0f16")

        style = ttk.Style(self.root)
        try:
            style.theme_use("clam")
        except tk.TclError:
            pass
        style.configure(".", font=("Segoe UI", 10), background="#101722", foreground="#e8edf5")
        style.configure("App.TFrame", background="#0b0f16")
        style.configure("Sidebar.TFrame", background="#0e1520")
        style.configure("Panel.TFrame", background="#121c2a", relief="flat")
        style.configure("Header.TLabel", background="#0b0f16", foreground="#edf3fc",
                        font=("Segoe UI", 22, "bold"))
        style.configure("Sub.TLabel", background="#0b0f16", foreground="#91a0b5",
                        font=("Segoe UI", 10))
        style.configure("PanelTitle.TLabel", background="#121c2a", foreground="#edf3fc",
                        font=("Segoe UI", 12, "bold"))
        style.configure("Muted.TLabel", background="#121c2a", foreground="#91a0b5")
        style.configure("Body.TLabel", background="#121c2a", foreground="#dce5f2")
        style.configure("Accent.TButton", background="#4f8df7", foreground="#ffffff",
                        padding=(13, 8), borderwidth=0, font=("Segoe UI", 10, "bold"))
        style.map("Accent.TButton", background=[("active", "#3979e6"), ("disabled", "#34445d")])
        style.configure("TButton", background="#263449", foreground="#e8edf5",
                        padding=(10, 7), borderwidth=0)
        style.map("TButton", background=[("active", "#344760"), ("disabled", "#1b2635")])
        style.configure("TEntry", fieldbackground="#0d1520", foreground="#e8edf5",
                        insertcolor="#ffffff", padding=7)
        style.configure("TCombobox", fieldbackground="#0d1520", foreground="#e8edf5",
                        padding=6, arrowcolor="#dce5f2")
        style.map("TCombobox", fieldbackground=[("readonly", "#0d1520")],
                  foreground=[("readonly", "#e8edf5")])
        style.configure("TNotebook", background="#0b0f16", borderwidth=0)
        style.configure("TNotebook.Tab", background="#182436", foreground="#aebbd0",
                        padding=(15, 9), borderwidth=0)
        style.map("TNotebook.Tab", background=[("selected", "#263b59")],
                  foreground=[("selected", "#ffffff")])
        style.configure("TSeparator", background="#29384b")
        style.configure("Vertical.TScrollbar", background="#263449", troughcolor="#0d1520")

        outer = ttk.Frame(self.root, style="App.TFrame", padding=22)
        outer.pack(fill="both", expand=True)

        header = ttk.Frame(outer, style="App.TFrame")
        header.pack(fill="x", pady=(0, 18))
        brand = ttk.Frame(header, style="App.TFrame")
        brand.pack(side="left", fill="x", expand=True)
        ttk.Label(brand, text="BloxBot", style="Header.TLabel").pack(anchor="w")
        ttk.Label(brand, text="ROBLOX  •  ANÁLISIS SEGURO DE PROYECTOS",
                  style="Sub.TLabel").pack(anchor="w", pady=(3, 0))
        self.connection_badge = ttk.Label(
            header, textvariable=self.connection, style="Sub.TLabel",
            anchor="e", justify="right", wraplength=360
        )
        self.connection_badge.pack(side="right", padx=(16, 0))

        hero = ttk.Frame(outer, style="Panel.TFrame", padding=18)
        hero.pack(fill="x", pady=(0, 14))
        ttk.Label(hero, text="Tu código, bajo control.", style="PanelTitle.TLabel").pack(anchor="w")
        ttk.Label(
            hero,
            text="Inspecciona archivos Lua/Luau, revisa resultados y controla cada cambio. "
                 "El análisis no ejecuta código ni modifica tu juego.",
            style="Muted.TLabel", wraplength=1000, justify="left"
        ).pack(anchor="w", pady=(6, 14))

        project_row = ttk.Frame(hero, style="Panel.TFrame")
        project_row.pack(fill="x")
        ttk.Entry(project_row, textvariable=self.folder).pack(
            side="left", fill="x", expand=True, padx=(0, 8)
        )
        ttk.Button(project_row, text="Elegir carpeta", command=self.choose_folder).pack(side="left")
        self.project_scan_button = ttk.Button(
            project_row, text="Iniciar escaneo", style="Accent.TButton", command=self.scan
        )
        self.project_scan_button.pack(side="left", padx=(8, 0))

        self.status_label = ttk.Label(
            outer, textvariable=self.status, style="Sub.TLabel", wraplength=1080
        )
        self.status_label.pack(anchor="w", pady=(0, 12))

        notebook = ttk.Notebook(outer)
        notebook.pack(fill="both", expand=True)

        # Overview: scan output and a clear empty state.
        overview = ttk.Frame(notebook, style="App.TFrame", padding=12)
        notebook.add(overview, text="Resumen")
        summary_card = ttk.Frame(overview, style="Panel.TFrame", padding=14)
        summary_card.pack(fill="both", expand=True)
        ttk.Label(summary_card, text="Resultados del escaneo", style="PanelTitle.TLabel").pack(anchor="w")
        ttk.Label(
            summary_card, text="Los resultados aparecerán aquí después de analizar una carpeta.",
            style="Muted.TLabel"
        ).pack(anchor="w", pady=(4, 10))
        output_frame = ttk.Frame(summary_card, style="Panel.TFrame")
        output_frame.pack(fill="both", expand=True)
        self.output = tk.Text(
            output_frame, wrap="word", height=14, state="disabled",
            font=("Consolas", 9), padx=12, pady=12,
            bg="#0b1420", fg="#dce5f2", insertbackground="#ffffff",
            selectbackground="#294a78", relief="flat", highlightthickness=1,
            highlightbackground="#26364b"
        )
        output_scrollbar = ttk.Scrollbar(output_frame, orient="vertical", command=self.output.yview)
        self.output.configure(yscrollcommand=output_scrollbar.set)
        self.output.pack(side="left", fill="both", expand=True)
        output_scrollbar.pack(side="right", fill="y")

        # Script editing and approval flow.
        editor = ttk.Frame(notebook, style="App.TFrame", padding=12)
        notebook.add(editor, text="Scripts y cambios")
        script_card = ttk.Frame(editor, style="Panel.TFrame", padding=14)
        script_card.pack(fill="x", pady=(0, 10))
        ttk.Label(script_card, text="1. Selecciona un script existente", style="PanelTitle.TLabel").pack(anchor="w")
        script_row = ttk.Frame(script_card, style="Panel.TFrame")
        script_row.pack(fill="x", pady=(8, 0))
        self.script_box = ttk.Combobox(script_row, textvariable=self.selected_script, state="readonly")
        self.script_box.pack(side="left", fill="x", expand=True, padx=(0, 8))
        ttk.Button(script_row, text="Cargar script", command=self.load_script).pack(side="left")

        new_card = ttk.Frame(editor, style="Panel.TFrame", padding=14)
        new_card.pack(fill="x", pady=(0, 10))
        ttk.Label(new_card, text="2. Crear un script nuevo", style="PanelTitle.TLabel").pack(anchor="w")
        new_row = ttk.Frame(new_card, style="Panel.TFrame")
        new_row.pack(fill="x", pady=(8, 4))
        ttk.Entry(new_row, textvariable=self.new_script_path).pack(side="left", fill="x", expand=True)
        ttk.Label(new_row, text="Ruta relativa", style="Muted.TLabel").pack(side="left", padx=8)
        template_row = ttk.Frame(new_card, style="Panel.TFrame")
        template_row.pack(fill="x")
        ttk.Label(template_row, text="Plantilla:", style="Body.TLabel").pack(side="left")
        self.template_box = ttk.Combobox(
            template_row, textvariable=self.script_template, state="readonly",
            values=("Server Script", "LocalScript", "ModuleScript"), width=18
        )
        self.template_box.pack(side="left", padx=8)
        ttk.Button(template_row, text="Insertar plantilla", command=self.insert_template).pack(side="left")
        ttk.Button(template_row, text="Previsualizar nuevo", command=self.preview_new).pack(side="left", padx=8)
        ttk.Button(template_row, text="Crear con aprobación", command=self.create_new).pack(side="left")

        proposal_card = ttk.Frame(editor, style="Panel.TFrame", padding=14)
        proposal_card.pack(fill="both", expand=True)
        ttk.Label(
            proposal_card, text="3. Contenido propuesto — no se guarda sin aprobación",
            style="PanelTitle.TLabel"
        ).pack(anchor="w")
        proposal_frame = ttk.Frame(proposal_card, style="Panel.TFrame")
        proposal_frame.pack(fill="both", expand=True, pady=8)
        self.proposal = tk.Text(
            proposal_frame, wrap="none", height=9, font=("Consolas", 9), padx=10, pady=10,
            bg="#0b1420", fg="#dce5f2", insertbackground="#ffffff",
            selectbackground="#294a78", relief="flat", highlightthickness=1,
            highlightbackground="#26364b", undo=True, maxundo=50
        )
        proposal_y = ttk.Scrollbar(proposal_frame, orient="vertical", command=self.proposal.yview)
        proposal_x = ttk.Scrollbar(proposal_frame, orient="horizontal", command=self.proposal.xview)
        self.proposal.configure(yscrollcommand=proposal_y.set, xscrollcommand=proposal_x.set)
        self.proposal.grid(row=0, column=0, sticky="nsew")
        proposal_y.grid(row=0, column=1, sticky="ns")
        proposal_x.grid(row=1, column=0, sticky="ew")
        proposal_frame.rowconfigure(0, weight=1)
        proposal_frame.columnconfigure(0, weight=1)
        action_row = ttk.Frame(proposal_card, style="Panel.TFrame")
        action_row.pack(fill="x")
        ttk.Button(action_row, text="Previsualizar diferencias", command=self.preview_diff).pack(side="left")
        ttk.Button(action_row, text="Aplicar cambio aprobado", style="Accent.TButton",
                   command=self.apply_change).pack(side="left", padx=8)
        ttk.Button(action_row, text="Actualizar copias", command=self.refresh_backups).pack(side="left")
        ttk.Label(proposal_card, text="Vista de diferencias", style="PanelTitle.TLabel").pack(anchor="w", pady=(12, 5))
        diff_frame = ttk.Frame(proposal_card, style="Panel.TFrame")
        diff_frame.pack(fill="both", expand=True)
        self.diff_output = tk.Text(
            diff_frame, wrap="none", height=8, state="disabled", font=("Consolas", 9),
            padx=10, pady=10, bg="#0b1420", fg="#dce5f2",
            insertbackground="#ffffff", relief="flat", highlightthickness=1,
            highlightbackground="#26364b"
        )
        diff_y = ttk.Scrollbar(diff_frame, orient="vertical", command=self.diff_output.yview)
        diff_x = ttk.Scrollbar(diff_frame, orient="horizontal", command=self.diff_output.xview)
        self.diff_output.configure(yscrollcommand=diff_y.set, xscrollcommand=diff_x.set)
        self.diff_output.grid(row=0, column=0, sticky="nsew")
        diff_y.grid(row=0, column=1, sticky="ns")
        diff_x.grid(row=1, column=0, sticky="ew")
        diff_frame.rowconfigure(0, weight=1)
        diff_frame.columnconfigure(0, weight=1)

        # Studio connection and report export actions.
        studio = ttk.Frame(notebook, style="App.TFrame", padding=12)
        notebook.add(studio, text="Roblox Studio e informes")
        studio_card = ttk.Frame(studio, style="Panel.TFrame", padding=16)
        studio_card.pack(fill="x", pady=(0, 12))
        ttk.Label(studio_card, text="Conexión local con Roblox Studio", style="PanelTitle.TLabel").pack(anchor="w")
        ttk.Label(
            studio_card, text="El companion local usa 127.0.0.1:8765. El plugin de Studio debe estar instalado y conectado.",
            style="Muted.TLabel", wraplength=1000
        ).pack(anchor="w", pady=(5, 10))
        ttk.Label(studio_card, textvariable=self.connection, style="Body.TLabel",
                  wraplength=1000).pack(anchor="w", pady=(0, 10))
        studio_actions = ttk.Frame(studio_card, style="Panel.TFrame")
        studio_actions.pack(fill="x")
        ttk.Button(studio_actions, text="Comprobar conexión", command=self.refresh_connection).pack(side="left")
        ttk.Button(studio_actions, text="Cargar último escaneo", command=self.load_studio_scan).pack(side="left", padx=7)
        self.export_button = ttk.Button(studio_actions, text="Exportar informe JSON",
                                        command=self.export_studio_scan)
        self.export_button.pack(side="left", padx=7)
        self.sarif_export_button = ttk.Button(studio_actions, text="Exportar SARIF",
                                              command=self.export_studio_sarif)
        self.sarif_export_button.pack(side="left")

        project_export_card = ttk.Frame(studio, style="Panel.TFrame", padding=16)
        project_export_card.pack(fill="x")
        ttk.Label(project_export_card, text="Informe del proyecto local", style="PanelTitle.TLabel").pack(anchor="w")
        ttk.Label(
            project_export_card, text="Exporta los hallazgos del último escaneo local sin incluir código fuente ni rutas absolutas.",
            style="Muted.TLabel", wraplength=1000
        ).pack(anchor="w", pady=(5, 10))
        self.project_sarif_export_button = ttk.Button(
            project_export_card, text="Exportar proyecto SARIF",
            command=self.export_project_sarif, state="disabled"
        )
        self.project_sarif_export_button.pack(anchor="w")

        # Backup and restore controls.
        backups = ttk.Frame(notebook, style="App.TFrame", padding=12)
        notebook.add(backups, text="Copias y restauración")
        backup_card = ttk.Frame(backups, style="Panel.TFrame", padding=16)
        backup_card.pack(fill="x")
        ttk.Label(backup_card, text="Copias de seguridad", style="PanelTitle.TLabel").pack(anchor="w")
        ttk.Label(
            backup_card, text="Revisa las copias disponibles antes de restaurar un archivo.",
            style="Muted.TLabel"
        ).pack(anchor="w", pady=(5, 10))
        backup_row = ttk.Frame(backup_card, style="Panel.TFrame")
        backup_row.pack(fill="x")
        self.backup_box = ttk.Combobox(
            backup_row, textvariable=self.selected_backup, state="readonly", width=48
        )
        self.backup_box.pack(side="left", padx=(0, 8))
        ttk.Button(backup_row, text="Actualizar copias", command=self.refresh_backups).pack(side="left")
        ttk.Button(backup_row, text="Restaurar copia seleccionada", style="Accent.TButton",
                   command=self.restore).pack(side="left", padx=8)

        footer = ttk.Frame(outer, style="App.TFrame")
        footer.pack(fill="x", pady=(14, 0))
        ttk.Label(
            footer, text="BloxBot • Solo lectura al analizar • Cambios siempre con aprobación",
            style="Sub.TLabel"
        ).pack(side="left")
        ttk.Button(footer, text="Cerrar", command=self.close).pack(side="right")

        # Keyboard shortcuts keep common actions accessible without extra dependencies.
        self.root.bind("<Control-o>", lambda _event: self.choose_folder())
        self.root.bind("<Control-r>", lambda _event: self.scan())
        self.root.bind("<Control-1>", lambda _event: notebook.select(overview))
        self.root.bind("<Control-2>", lambda _event: notebook.select(editor))
        self.root.bind("<Control-3>", lambda _event: notebook.select(studio))
        self.root.bind("<Control-4>", lambda _event: notebook.select(backups))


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

            for script in data.get("scripts", []):
                lines.append(f"{script.get('class_name', 'Script')}: {script.get('path', '—')}")
                lines.append(
                    f"  {script.get('line_count', 0)} lines | "
                    f"{script.get('byte_count', 0)} bytes | SHA-256 {script.get('sha256', '—')}"
                )
                findings = script.get("findings") or []
                if not findings:
                    lines.append("  No automated review hints.")
                for finding in findings:
                    lines.append(
                        f"  [{finding.get('severity', 'info').upper()}] "
                        f"Line {finding.get('line', '?')}: {finding.get('message', 'Review this script.')}"
                    )
                omitted = script.get("findings_truncated", 0)
                if omitted:
                    lines.append(f"  Additional hints omitted by safety limit: {omitted}")
                lines.append("")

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
            f"Luau scripts found: {result['script_count']}",
            f"Source bytes read: {result.get('total_source_bytes', 0):,}",
            f"Review warnings: {finding_counts.get('warning', 0)}",
            f"Informational hints: {finding_counts.get('info', 0)}",
            "",
            "SCRIPTS",
            "-" * 50,
        ]
        lines.extend(f"  • {name}" for name in result["scripts"] or ["No .lua or .luau files found."])

        review_items = [
            (report["path"], finding)
            for report in result.get("analysis", [])
            for finding in report.get("findings", [])
        ]
        lines.extend(["", "STATIC REVIEW HINTS", "-" * 50])
        if not review_items:
            lines.append("No automated review hints found.")
        for path, finding in review_items[:100]:
            lines.append(
                f"  [{finding.get('severity', 'info').upper()}] "
                f"{path}:{finding.get('line', '?')} — {finding.get('message', 'Review this script.')}"
            )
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
        self.script_box["values"] = result["scripts"]
        self.status.set(f"Scan complete: {result['script_count']} script(s) found.")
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
            target = (root / relative).resolve(strict=True)
            target.relative_to(root)
            if target.is_symlink() or target.suffix.lower() not in {".lua", ".luau"}:
                raise ValueError("Invalid script selection.")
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
        except (OSError, ValueError, PermissionError) as exc:
            self.reviewed_sha256 = None
            self.reviewed_proposal_sha256 = None
            self.reviewed_script_path = None
            messagebox.showerror("Change not applied", str(exc))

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
        except (OSError, ValueError, PermissionError) as exc:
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
        except (OSError, ValueError, PermissionError) as exc:
            messagebox.showerror("Restore failed", str(exc))


def main():
    root = tk.Tk()
    BloxBotWindow(root)
    root.mainloop()


if __name__ == "__main__":
    main()
