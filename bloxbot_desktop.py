"""BloxBot desktop window.

Uses only Python's standard library. Scanning is read-only; edits require
reviewing a diff and confirming an explicit approval prompt.
"""
import hashlib
import json
import os
import queue
import sys
import tempfile
import threading
import tkinter as tk
from tkinter import filedialog, messagebox, ttk
from pathlib import Path
from urllib.request import urlopen
from urllib.error import HTTPError

from bloxbot_scan import scan_project
from bloxbot_changes import MAX_FILE_BYTES, apply_proposal, create_script, list_backups, make_diff, match_newlines, preview_new_script, restore_backup
from bloxbot_report import prepare_report_export
from bloxbot_sarif import prepare_project_sarif_export, prepare_sarif_export
from bloxbot_ui_format import format_project_scan
from bloxbot_gemini import (
    GeminiAPIError,
    MAX_SOURCE_BYTES as MAX_GEMINI_SOURCE_BYTES,
    propose_change,
)


def _read_script_bytes_limited(path):
    """Read a local script without allowing file growth to cause an unbounded read."""
    with Path(path).open("rb") as handle:
        content = handle.read(MAX_FILE_BYTES + 1)
    if len(content) > MAX_FILE_BYTES:
        raise ValueError("El archivo supera el límite de seguridad de 1 MB.")
    return content


def _wheel_scroll_units(delta):
    if not delta:
        return 0
    steps = max(1, abs(delta) // 120)
    return -steps if delta > 0 else steps


class BloxBotWindow:
    def __init__(self, root):
        self.root = root
        self.root.title("BloxBot — Asistente de Roblox Studio")
        self.root.geometry("980x660")
        self.root.minsize(700, 480)
        self.folder = tk.StringVar()
        self.status = tk.StringVar(value="Elige la carpeta de un proyecto de Roblox para empezar.")
        self.selected_script = tk.StringVar()
        self.ai_instruction = tk.StringVar()
        self.selected_backup = tk.StringVar()
        self.reviewed_sha256 = None
        self.reviewed_proposal_sha256 = None
        self.reviewed_script_path = None
        self.new_script_path = tk.StringVar()
        self.script_template = tk.StringVar(value="Script de servidor")
        self.reviewed_new_path = None
        self.reviewed_new_sha256 = None
        self.connection = tk.StringVar(value="Studio: comprobando conexión local…")
        self._connection_results = queue.Queue()
        self._studio_scan_results = queue.Queue()
        self._export_results = queue.Queue()
        self._sarif_export_results = queue.Queue()
        self._project_scan_results = queue.Queue()
        self._project_sarif_export_results = queue.Queue()
        self._ai_proposal_results = queue.Queue()
        self._last_project_scan = None
        self._studio_scan_fetch_running = False
        self._export_running = False
        self._project_scan_running = False
        self._project_sarif_export_running = False
        self._ai_generation_running = False
        self._connection_check_running = False
        self._connection_timer_id = None
        self._closing = False
        self._configure_style()
        self._build()
        self.root.bind_all("<MouseWheel>", self._on_mousewheel, add="+")
        self.root.bind_all("<Button-4>", self._on_mousewheel_linux, add="+")
        self.root.bind_all("<Button-5>", self._on_mousewheel_linux, add="+")
        self.root.bind_all(
            "<Prior>", lambda event: self._on_page_scroll(event, -1), add="+"
        )
        self.root.bind_all(
            "<Next>", lambda event: self._on_page_scroll(event, 1), add="+"
        )
        self.root.protocol("WM_DELETE_WINDOW", self.close)
        self._schedule_connection_check(500)

    def _configure_style(self):
        style = ttk.Style(self.root)
        try:
            style.theme_use("clam")
        except tk.TclError:
            pass
        self.root.configure(background="#f4f6f8")
        style.configure(".", background="#f4f6f8", foreground="#1f2933",
                        font=("Segoe UI", 9))
        style.configure("Title.TLabel", background="#f4f6f8",
                        foreground="#172033", font=("Segoe UI", 20, "bold"))
        style.configure("Subtitle.TLabel", background="#f4f6f8",
                        foreground="#64748b", font=("Segoe UI", 9))
        style.configure("Section.TLabel", background="#f4f6f8",
                        foreground="#334155", font=("Segoe UI", 10, "bold"))
        style.configure("Card.TFrame", background="#ffffff",
                        borderwidth=1, relief="solid")
        style.configure("Status.TLabel", background="#e8eef7",
                        foreground="#334155", padding=(10, 7),
                        font=("Segoe UI", 9))
        style.configure("TButton", padding=(8, 4))
        style.configure("TEntry", padding=(7, 5))
        style.configure("TCombobox", padding=(6, 4))
        style.configure("Primary.TButton", padding=(10, 6),
                        font=("Segoe UI", 9, "bold"),
                        background="#2563eb", foreground="#ffffff")
        style.map("Primary.TButton",
                  background=[("active", "#1d4ed8"), ("disabled", "#cbd5e1")],
                  foreground=[("disabled", "#64748b")])

    def _build(self):
        shell = ttk.Frame(self.root)
        shell.pack(fill="both", expand=True)
        self.canvas = tk.Canvas(
            shell,
            background="#f4f6f8",
            borderwidth=0,
            highlightthickness=0,
            takefocus=True,
        )
        self.page_scrollbar = ttk.Scrollbar(
            shell, orient="vertical", command=self.canvas.yview
        )
        self.canvas.configure(yscrollcommand=self.page_scrollbar.set)
        self.page_scrollbar.pack(side="right", fill="y")
        self.canvas.pack(side="left", fill="both", expand=True)

        outer = ttk.Frame(self.canvas, padding=14)
        self._page_window = self.canvas.create_window(
            (0, 0), window=outer, anchor="nw"
        )
        outer.bind("<Configure>", self._update_scroll_region)
        self.canvas.bind("<Configure>", self._resize_page)

        header = ttk.Frame(outer)
        header.pack(fill="x", pady=(0, 12))
        ttk.Label(header, text="BloxBot", style="Title.TLabel").pack(anchor="w")
        ttk.Label(
            header,
            text="Revisión del proyecto • Cambios revisados • Copias antes de escribir",
            style="Subtitle.TLabel",
        ).pack(anchor="w")

        choose = ttk.Frame(outer, style="Card.TFrame", padding=10)
        choose.pack(fill="x")
        ttk.Label(choose, text="Proyecto local", style="Section.TLabel").pack(
            anchor="w", pady=(0, 6)
        )
        ttk.Entry(choose, textvariable=self.folder).pack(side="left", fill="x", expand=True)
        ttk.Button(choose, text="Elegir carpeta…", command=self.choose_folder).pack(side="left", padx=(8, 0))
        self.project_scan_button = ttk.Button(
            choose, text="Analizar proyecto", command=self.scan, style="Primary.TButton"
        )
        self.project_scan_button.pack(side="left", padx=(8, 0))

        studio_card = ttk.Frame(outer, style="Card.TFrame", padding=8)
        studio_card.pack(fill="x", pady=(8, 4))
        ttk.Label(studio_card, text="Conexión con Studio", style="Section.TLabel").pack(
            anchor="w", pady=(0, 4)
        )
        ttk.Label(studio_card, textvariable=self.connection).pack(fill="x", anchor="w")
        connection_row = ttk.Frame(studio_card)
        connection_row.pack(fill="x", pady=(6, 0))
        self.sarif_export_button = ttk.Button(
            connection_row, text="Exportar SARIF", command=self.export_studio_sarif
        )
        self.sarif_export_button.pack(side="right", padx=(6, 0))
        self.export_button = ttk.Button(
            connection_row, text="Exportar informe de Studio", command=self.export_studio_scan
        )
        self.export_button.pack(side="right", padx=(6, 0))
        ttk.Button(connection_row, text="Cargar análisis de Studio", command=self.load_studio_scan).pack(side="right", padx=(6, 0))
        ttk.Button(connection_row, text="Actualizar conexión", command=self.refresh_connection).pack(side="right")

        project_export_row = ttk.Frame(outer)
        project_export_row.pack(fill="x", pady=(0, 4))
        ttk.Label(project_export_row, text="Último análisis local del proyecto:").pack(side="left")
        self.project_sarif_export_button = ttk.Button(
            project_export_row, text="Exportar SARIF del proyecto", command=self.export_project_sarif,
            state="disabled",
        )
        self.project_sarif_export_button.pack(side="right")
        status_card = ttk.Frame(outer, style="Card.TFrame", padding=(2, 2))
        status_card.pack(fill="x", pady=(4, 6))
        ttk.Label(status_card, textvariable=self.status, style="Status.TLabel").pack(
            fill="x"
        )
        self.scan_progress = ttk.Progressbar(status_card, mode="indeterminate")

        ttk.Label(outer, text="Resultados del análisis", style="Section.TLabel").pack(
            anchor="w", pady=(4, 5)
        )
        output_card = ttk.Frame(outer, style="Card.TFrame", padding=2)
        output_card.pack(fill="both", expand=True)
        output_frame = ttk.Frame(output_card)
        output_frame.pack(fill="both", expand=True)
        self.output = tk.Text(
            output_frame,
            wrap="word",
            height=8,
            state="disabled",
            font=("Consolas", 9),
            background="#ffffff",
            foreground="#1f2933",
            selectbackground="#bfdbfe",
            relief="flat",
            borderwidth=0,
            highlightthickness=0,
            padx=10,
            pady=9,
        )
        output_scrollbar = ttk.Scrollbar(output_frame, orient="vertical", command=self.output.yview)
        self.output.configure(yscrollcommand=output_scrollbar.set)
        self.output.pack(side="left", fill="both", expand=True)
        output_scrollbar.pack(side="right", fill="y")
        ttk.Separator(outer).pack(fill="x", pady=10)

        ttk.Label(outer, text="1. Elige un script existente", style="Section.TLabel").pack(anchor="w", pady=(6, 0))
        script_row = ttk.Frame(outer)
        script_row.pack(fill="x", pady=4)
        self.script_box = ttk.Combobox(script_row, textvariable=self.selected_script, state="readonly")
        self.script_box.pack(side="left", fill="x", expand=True)
        ttk.Button(script_row, text="Cargar script", command=self.load_script).pack(side="left", padx=6)

        ttk.Label(
            outer,
            text="2. Crea un script nuevo",
            style="Section.TLabel",
        ).pack(anchor="w", pady=(4, 0))
        new_row = ttk.Frame(outer)
        new_row.pack(fill="x", pady=4)
        ttk.Entry(new_row, textvariable=self.new_script_path).pack(side="left", fill="x", expand=True)
        ttk.Label(
            outer,
            text="Ruta relativa; la carpeta de destino debe existir.",
            style="Subtitle.TLabel",
        ).pack(anchor="w")
        template_row = ttk.Frame(outer)
        template_row.pack(fill="x", pady=2)
        ttk.Label(template_row, text="Plantilla inicial:").pack(side="left")
        self.template_box = ttk.Combobox(
            template_row, textvariable=self.script_template, state="readonly",
            values=("Script de servidor", "LocalScript", "Script de módulo"), width=22
        )
        self.template_box.pack(side="left", padx=6)
        ttk.Button(template_row, text="Insertar plantilla", command=self.insert_template).pack(side="left")
        new_actions = ttk.Frame(outer)
        new_actions.pack(fill="x", pady=2)
        ttk.Button(new_actions, text="Previsualizar script nuevo", command=self.preview_new).pack(side="left")
        ttk.Button(new_actions, text="Crear script aprobado", command=self.create_new).pack(side="left", padx=6)

        ttk.Label(
            outer,
            text="3. Contenido propuesto — no se cambia ningún archivo sin aprobación",
            style="Section.TLabel",
        ).pack(anchor="w", pady=(6, 0))
        self.proposal = tk.Text(
            outer,
            wrap="none",
            height=7,
            font=("Consolas", 9),
            background="#ffffff",
            foreground="#1f2933",
            selectbackground="#bfdbfe",
            relief="flat",
            highlightthickness=1,
            highlightbackground="#d5dce5",
            highlightcolor="#2563eb",
            padx=9,
            pady=8,
        )
        self.proposal.pack(fill="both", expand=True, pady=4)

        ttk.Label(
            outer,
            text="Propuesta opcional con IA — Google Gemini",
            style="Section.TLabel",
        ).pack(anchor="w", pady=(4, 0))
        ttk.Label(
            outer,
            text="Describe el cambio que quieres proponer:",
            style="Subtitle.TLabel",
        ).pack(anchor="w")
        ai_row = ttk.Frame(outer)
        ai_row.pack(fill="x", pady=4)
        self.ai_instruction_entry = ttk.Entry(
            ai_row,
            textvariable=self.ai_instruction,
        )
        self.ai_instruction_entry.pack(side="left", fill="x", expand=True)
        self.generate_ai_button = ttk.Button(
            ai_row,
            text="Proponer con Gemini",
            command=self.generate_ai_proposal,
        )
        self.generate_ai_button.pack(side="left", padx=(8, 0))
        ttk.Label(
            outer,
            text="El script y tu solicitud solo se envían a Google tras confirmarlo; no se aplica ningún cambio automáticamente.",
            style="Subtitle.TLabel",
        ).pack(anchor="w")

        action_row = ttk.Frame(outer)
        action_row.pack(fill="x", pady=4)
        ttk.Button(action_row, text="Ver diferencias", command=self.preview_diff).pack(side="left")
        ttk.Button(action_row, text="Aplicar cambio aprobado", command=self.apply_change).pack(side="left", padx=6)
        ttk.Button(action_row, text="Actualizar copias", command=self.refresh_backups).pack(side="left")

        ttk.Label(
            outer,
            text="4. Vista previa de diferencias",
            style="Section.TLabel",
        ).pack(anchor="w", pady=(6, 0))
        self.diff_output = tk.Text(
            outer,
            wrap="none",
            height=6,
            state="disabled",
            font=("Consolas", 9),
            background="#ffffff",
            foreground="#1f2933",
            selectbackground="#bfdbfe",
            relief="flat",
            highlightthickness=1,
            highlightbackground="#d5dce5",
            highlightcolor="#2563eb",
            padx=9,
            pady=8,
        )
        self.diff_output.pack(fill="both", expand=True, pady=4)

        restore_row = ttk.Frame(outer)
        restore_row.pack(fill="x", pady=4)
        ttk.Label(restore_row, text="Copia de seguridad:").pack(side="left")
        self.backup_box = ttk.Combobox(restore_row, textvariable=self.selected_backup, state="readonly", width=35)
        self.backup_box.pack(side="left", padx=6)
        ttk.Button(restore_row, text="Restaurar copia elegida", command=self.restore).pack(side="left")

        footer = ttk.Frame(outer)
        footer.pack(fill="x", pady=(8, 0))
        ttk.Label(footer, text="Prototipo de BloxBot • No se ejecuta código Luau").pack(side="left")
        ttk.Button(footer, text="Cerrar", command=self.close).pack(side="right")

    def _update_scroll_region(self, _event=None):
        self.canvas.configure(scrollregion=self.canvas.bbox("all"))

    def _resize_page(self, event):
        self.canvas.itemconfigure(self._page_window, width=event.width)

    def _scroll_content(self, units):
        if units:
            self.canvas.yview_scroll(units, "units")
        return "break"

    def _on_mousewheel(self, event):
        if isinstance(event.widget, tk.Text):
            return None
        return self._scroll_content(_wheel_scroll_units(event.delta))

    def _on_mousewheel_linux(self, event):
        if isinstance(event.widget, tk.Text):
            return None
        units = -1 if event.num == 4 else 1
        return self._scroll_content(units)

    def _on_page_scroll(self, event, direction):
        if isinstance(event.widget, tk.Text):
            return None
        self.canvas.yview_scroll(direction, "pages")
        return "break"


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
        self.connection.set("Servicio BloxBot: comprobando conexión local…")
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
                raise ValueError("Respuesta inesperada del servicio local")

            if data.get("studio_connected") is True:
                place = data.get("place_id")
                game = data.get("game_id")
                version = data.get("place_version")
                place_text = place if place is not None else "—"
                game_text = game if game is not None else "—"
                version_text = version if version is not None else "—"
                result = (
                    f"Studio: CONECTADO | Place ID: {place_text} | "
                    f"Game ID: {game_text} | Versión: {version_text}"
                )
            else:
                result = "Studio: SIN CONEXIÓN | Inicia app.py y pulsa BloxBot en Studio."
        except (OSError, ValueError, TypeError):
            result = "Servicio BloxBot: APAGADO | Inicia app.py en la carpeta del proyecto."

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
            title="Exportar informe de Studio de BloxBot",
            defaultextension=".json",
            filetypes=(("Informe JSON", "*.json"), ("Todos los archivos", "*.*")),
            initialfile="bloxbot-studio-report.json",
            confirmoverwrite=True,
        )
        if not destination:
            return

        self._export_running = True
        self.export_button.configure(state="disabled")
        self.sarif_export_button.configure(state="disabled")
        self.status.set("Exportando informe. Se excluyen el código y los tokens…")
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
                raise ValueError("El informe de Studio supera el límite de exportación de 8 MB.")

            report = json.loads(raw.decode("utf-8"))
            cleaned = prepare_report_export(report)
            target = Path(destination).expanduser().resolve()
            if not target.parent.is_dir():
                raise ValueError("La carpeta de destino no existe.")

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
                message = "Aún no hay un análisis de Studio. Ejecuta primero el análisis de Explorer y scripts."
            else:
                message = f"No se pudo exportar el análisis de Studio (HTTP {exc.code})."
            self._export_results.put(("error", message))
        except (OSError, ValueError, TypeError, json.JSONDecodeError) as exc:
            self._export_results.put(("error", f"La exportación falló: {exc}"))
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
            title="Exportar hallazgos SARIF de BloxBot",
            defaultextension=".sarif",
            filetypes=(("Informe SARIF", "*.sarif"), ("Informe JSON", "*.json"), ("Todos los archivos", "*.*")),
            initialfile="bloxbot-studio-findings.sarif",
            confirmoverwrite=True,
        )
        if not destination:
            return

        self._export_running = True
        self.export_button.configure(state="disabled")
        self.sarif_export_button.configure(state="disabled")
        self.status.set("Preparando SARIF. Se excluyen el código y los tokens…")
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
                raise ValueError("El informe de Studio supera el límite de exportación de 8 MB.")

            report = json.loads(raw.decode("utf-8"))
            sarif = prepare_sarif_export(report)
            target = Path(destination).expanduser().resolve()
            if not target.parent.is_dir():
                raise ValueError("La carpeta de destino no existe.")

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
                message = "Aún no hay un análisis de Studio. Ejecuta primero el análisis de Explorer y scripts."
            else:
                message = f"No se pudieron exportar los hallazgos de Studio (HTTP {exc.code})."
            self._sarif_export_results.put(("error", message))
        except (OSError, ValueError, TypeError, json.JSONDecodeError) as exc:
            self._sarif_export_results.put(("error", f"La exportación SARIF falló: {exc}"))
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
            self.status.set("SARIF exportado. Contiene avisos de revisión, no código.")
            messagebox.showinfo("SARIF exportado", f"Informe guardado en:\n{result}")
        else:
            self.status.set("La exportación SARIF falló.")
            messagebox.showerror("Exportación SARIF", result)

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
            self.status.set("Informe de Studio exportado. El JSON no contiene código ni tokens.")
            messagebox.showinfo("Informe exportado", f"Informe guardado en:\n{result}")
        else:
            self.status.set("La exportación del informe de Studio falló.")
            messagebox.showerror("Exportación del informe", result)

    def load_studio_scan(self):
        """Load the latest read-only Studio report without blocking the Tkinter UI."""
        if self._closing or self._studio_scan_fetch_running:
            return
        self._studio_scan_fetch_running = True
        self.status.set("Cargando el último análisis de Studio (solo lectura)…")
        threading.Thread(target=self._fetch_studio_scan, daemon=True).start()
        self.root.after(100, self._poll_studio_scan)

    def _fetch_studio_scan(self):
        try:
            with urlopen("http://127.0.0.1:8765/studio/scan/latest", timeout=3.0) as response:
                if response.status != 200:
                    raise OSError(f"HTTP {response.status}")
                raw = response.read(8_000_001)
            if len(raw) > 8_000_000:
                raise ValueError("El informe de Studio supera el límite de 8 MB para mostrarlo.")
            data = json.loads(raw.decode("utf-8"))
            if not isinstance(data, dict) or data.get("ok") is not True:
                raise ValueError("El servicio local devolvió un informe no válido.")

            metadata = data.get("metadata") or {}
            summary = data.get("summary") or {}
            lines = [
                "ROBLOX STUDIO — ANÁLISIS DE SOLO LECTURA",
                "=" * 60,
                f"Place ID: {metadata.get('place_id') if metadata.get('place_id') is not None else '—'}",
                f"Game ID: {metadata.get('game_id') if metadata.get('game_id') is not None else '—'}",
                f"Versión del lugar: {metadata.get('place_version') if metadata.get('place_version') is not None else '—'}",
                f"Completado: {data.get('completed_at', '—')}",
                "",
                "RESUMEN",
                "-" * 60,
                f"Objetos del Explorer: {summary.get('instance_count', 0)}",
                f"Objetos del Explorer omitidos por el límite: {metadata.get('omitted_instance_count', 0)}",
                f"Scripts encontrados: {summary.get('script_count', 0)}",
                f"Scripts analizados: {summary.get('analyzed_scripts', 0)}",
                f"Scripts omitidos: {summary.get('skipped_scripts', 0)}",
                f"Advertencias: {summary.get('warning_count', 0)}",
                f"Avisos de revisión: {summary.get('info_count', 0)}",
                f"Avisos adicionales omitidos por el límite: {summary.get('omitted_finding_count', 0)}",
                f"Grupos de scripts duplicados: {summary.get('duplicate_script_group_count', 0)}",
                "",
                "CAMBIOS DESDE EL ANÁLISIS ANTERIOR",
                "-" * 60,
            ]
            changes = data.get("changes") or {}
            counts = changes.get("counts") or {}
            if not changes.get("available"):
                lines.append(
                    f"Primer análisis: referencia guardada para {changes.get('baseline_scripts', 0)} script(s)."
                )
            else:
                lines.append(
                    "Añadidos: {added} | Eliminados: {removed} | Modificados: {modified} | "
                    "Sin cambios: {unchanged} | No disponibles: {unavailable} | Recuperados: {recovered}".format(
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
                    lines.append("No se detectaron cambios en los scripts.")
            lines.extend([
                "",
                "ANÁLISIS DE SCRIPTS",
                "-" * 60,
            ])

            for script in data.get("scripts", []):
                lines.append(f"{script.get('class_name', 'Script')}: {script.get('path', '—')}")
                lines.append(
                    f"  {script.get('line_count', 0)} líneas | "
                    f"{script.get('byte_count', 0)} bytes | SHA-256 {script.get('sha256', '—')}"
                )
                findings = script.get("findings") or []
                if not findings:
                    lines.append("  Sin avisos automáticos.")
                for finding in findings:
                    lines.append(
                        f"  [{finding.get('severity', 'info').upper()}] "
                        f"Línea {finding.get('line', '?')}: {finding.get('message', 'Revisa este script.')}"
                    )
                omitted = script.get("findings_truncated", 0)
                if omitted:
                    lines.append(f"  Avisos adicionales omitidos por el límite: {omitted}")
                lines.append("")

            skipped = data.get("skipped_scripts", [])
            if skipped:
                lines.extend(["SCRIPTS OMITIDOS", "-" * 60])
                for script in skipped:
                    lines.append(f"  {script.get('path', '—')}: {script.get('reason', 'código no disponible')}")

            duplicates = data.get("duplicate_script_groups", [])
            if duplicates:
                lines.extend(["", "SCRIPTS DUPLICADOS EXACTOS", "-" * 60])
                for group in duplicates:
                    lines.append("  =  ".join(group))

            lines.extend(["", "INVENTARIO DEL EXPLORER", "-" * 60])
            for item in data.get("inventory", []):
                depth = max(0, min(20, int(item.get("depth", 0))))
                indent = "  " * depth
                lines.append(
                    f"{indent}{item.get('name', '—')} "
                    f"[{item.get('class_name', 'Instance')}] — {item.get('path', '—')}"
                )

            lines.extend([
                "",
                "El análisis es heurístico: los avisos no demuestran que haya un error.",
                "El servicio local no conserva el código después del análisis.",
                "No se cambió ningún script ni objeto de Studio.",
            ])
            self._studio_scan_results.put(("success", "\n".join(lines)))
        except HTTPError as exc:
            if exc.code == 404:
                message = "No hay ningún análisis. Abre Roblox Studio, conecta BloxBot y pulsa Analizar Explorer y scripts."
            else:
                message = f"No se pudo cargar el análisis de Studio (HTTP {exc.code})."
            self._studio_scan_results.put(("error", message))
        except (OSError, ValueError, TypeError, json.JSONDecodeError) as exc:
            self._studio_scan_results.put(("error", f"No se pudo cargar el análisis de Studio: {exc}"))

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
            self.status.set("Análisis de Studio cargado. Es de solo lectura.")
        else:
            self.status.set("Análisis de Studio no disponible.")
            messagebox.showerror("Análisis de Studio", result)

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
        selected = filedialog.askdirectory(title="Elige la carpeta de tu proyecto de Roblox")
        if selected:
            self.folder.set(selected)
            self._last_project_scan = None
            self.project_sarif_export_button.configure(state="disabled")
            self.reviewed_sha256 = None
            self.reviewed_proposal_sha256 = None
            self.reviewed_script_path = None
            self.reviewed_new_path = None
            self.reviewed_new_sha256 = None
            self._write(self.diff_output, "Elige un script y previsualiza los cambios.")
            self.status.set("Carpeta elegida. Pulsa Analizar proyecto.")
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
            raise ValueError("Primero elige una carpeta de proyecto.")
        return Path(folder).expanduser().resolve(strict=True)

    def scan(self):
        """Run local folder scanning in a worker so large projects do not freeze Tkinter."""
        if self._closing or self._project_scan_running:
            return
        try:
            root = self._root()
        except (OSError, ValueError) as exc:
            messagebox.showerror("No se pudo analizar la carpeta", str(exc))
            self.status.set("El análisis falló.")
            return

        self._project_scan_running = True
        self.project_scan_button.configure(state="disabled")
        self.status.set("Analizando scripts…")
        self.scan_progress.pack(fill="x", padx=10, pady=(0, 8))
        self.scan_progress.start(10)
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
            self._project_scan_results.put(("error", f"Error inesperado al analizar: {exc}"))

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
        self.scan_progress.stop()
        self.scan_progress.pack_forget()
        if status == "error":
            messagebox.showerror("No se pudo analizar la carpeta", result)
            self.status.set("El análisis falló.")
            return
        self._display_project_scan(result)

    def _display_project_scan(self, result):
        self._last_project_scan = result
        self.project_sarif_export_button.configure(state="normal")
        self._write(self.output, format_project_scan(result))
        self.script_box["values"] = result["scripts"]
        self.status.set(f"Análisis completo: {result['script_count']} script(s) encontrados.")
        self.refresh_backups()


    def export_project_sarif(self):
        """Export the most recent local folder scan without exposing absolute paths."""
        if self._closing or self._project_sarif_export_running:
            return
        if not isinstance(self._last_project_scan, dict):
            messagebox.showerror(
                "Exportación SARIF del proyecto",
                "Primero analiza una carpeta de proyecto.",
            )
            return

        destination = filedialog.asksaveasfilename(
            title="Exportar hallazgos SARIF del proyecto",
            defaultextension=".sarif",
            filetypes=(("Informe SARIF", "*.sarif"), ("Informe JSON", "*.json"), ("Todos los archivos", "*.*")),
            initialfile="bloxbot-project-findings.sarif",
            confirmoverwrite=True,
        )
        if not destination:
            return

        # Snapshot the completed result so a later scan cannot change this export.
        scan_snapshot = self._last_project_scan
        self._project_sarif_export_running = True
        self.project_sarif_export_button.configure(state="disabled")
        self.status.set("Exportando hallazgos. Se excluyen la ruta absoluta y el código…")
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
                raise ValueError("La carpeta de destino no existe.")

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
            self._project_sarif_export_results.put(("error", f"La exportación SARIF del proyecto falló: {exc}"))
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
            self.status.set("SARIF del proyecto exportado. Contiene avisos, no código.")
            messagebox.showinfo("SARIF del proyecto exportado", f"Informe guardado en:\n{result}")
        else:
            self.status.set("La exportación SARIF del proyecto falló.")
            messagebox.showerror("Exportación SARIF del proyecto", result)

    def load_script(self):
        try:
            root = self._root()
            relative = self.selected_script.get()
            if not relative:
                raise ValueError("Elige un script de la lista.")
            target = (root / relative).resolve(strict=True)
            target.relative_to(root)
            if target.is_symlink() or target.suffix.lower() not in {".lua", ".luau"}:
                raise ValueError("La selección de script no es válida.")
            content = _read_script_bytes_limited(target).decode("utf-8")
            self.proposal.delete("1.0", "end")
            self.proposal.insert("1.0", content)
            self.reviewed_sha256 = None
            self.status.set(f"{relative} cargado. El archivo original no se ha modificado.")
            self.preview_diff()
        except (OSError, ValueError) as exc:
            messagebox.showerror("No se puede cargar el script", str(exc))

    def generate_ai_proposal(self):
        """Request a bounded Gemini suggestion after explicit per-request consent."""
        if self._closing or self._ai_generation_running:
            return
        if not os.environ.get("GEMINI_API_KEY"):
            messagebox.showerror(
                "Falta la clave de Gemini",
                "Configura GEMINI_API_KEY en el entorno de Windows y vuelve a abrir BloxBot. "
                "No guardes la clave en el repositorio.",
            )
            return

        try:
            root = self._root()
            relative = self.selected_script.get()
            if not relative:
                raise ValueError("Selecciona y carga un script antes de pedir una propuesta.")
            instruction = self.ai_instruction.get().strip()
            if not instruction:
                raise ValueError("Describe el cambio que quieres que proponga Gemini.")

            unresolved_target = root / relative
            if unresolved_target.is_symlink():
                raise ValueError("No se pueden enviar archivos que sean enlaces simbólicos.")
            target = unresolved_target.resolve(strict=True)
            target.relative_to(root)
            if target.suffix.lower() not in {".lua", ".luau"} or not target.is_file():
                raise ValueError("Selecciona un archivo .lua o .luau válido.")

            source_bytes = _read_script_bytes_limited(target)
            if len(source_bytes) > MAX_GEMINI_SOURCE_BYTES:
                raise ValueError("Gemini admite propuestas para scripts de hasta 64 KB.")
            source_bytes.decode("utf-8")
            source = self.proposal.get("1.0", "end-1c")
            if not source.strip():
                raise ValueError("Carga el script antes de pedir una propuesta.")
            if len(source.encode("utf-8")) > MAX_GEMINI_SOURCE_BYTES:
                raise ValueError("El contenido del editor supera el límite de 64 KB para Gemini.")
            source_hash = hashlib.sha256(source_bytes).hexdigest()
            editor_hash = hashlib.sha256(source.encode("utf-8")).hexdigest()
        except (OSError, ValueError, UnicodeDecodeError) as exc:
            messagebox.showerror("No se pudo preparar la solicitud", str(exc))
            return

        consent = messagebox.askyesno(
            "Enviar código a Google Gemini",
            f"Se enviarán a Google Gemini el contenido actual del editor para {relative} y tu solicitud. "
            "Google procesará esos datos según sus condiciones y puede aplicarse la cuota "
            "de tu cuenta. No se modifica ningún archivo. No incluyas secretos.\n\n"
            "¿Quieres continuar?",
        )
        if not consent:
            return

        self._ai_generation_running = True
        self.generate_ai_button.configure(state="disabled")
        self.status.set("Enviando una solicitud confirmada a Gemini…")
        threading.Thread(
            target=self._request_ai_proposal,
            args=(root, relative, source, source_hash, editor_hash, instruction),
            daemon=True,
        ).start()
        self.root.after(100, self._poll_ai_proposal)

    def _request_ai_proposal(
        self, root, relative, source, source_hash, editor_hash, instruction
    ):
        try:
            result = propose_change(source, instruction)
            self._ai_proposal_results.put(
                ("success", (root, relative, source_hash, editor_hash, result))
            )
        except ValueError as exc:
            self._ai_proposal_results.put(("error", str(exc)))

    def _poll_ai_proposal(self):
        if self._closing:
            return
        try:
            status, result = self._ai_proposal_results.get_nowait()
        except queue.Empty:
            self.root.after(100, self._poll_ai_proposal)
            return

        self._ai_generation_running = False
        self.generate_ai_button.configure(state="normal")
        if status == "error":
            self.status.set("No se pudo obtener la propuesta de Gemini.")
            messagebox.showerror("Error de Gemini", result)
            return

        root, relative, source_hash, editor_hash, proposal = result
        try:
            if self._root() != root or self.selected_script.get() != relative:
                raise ValueError("El proyecto o script seleccionado cambió durante la solicitud.")
            current_editor = self.proposal.get("1.0", "end-1c").encode("utf-8")
            if hashlib.sha256(current_editor).hexdigest() != editor_hash:
                raise ValueError("El contenido del editor cambió durante la solicitud.")
            target = root / relative
            if target.is_symlink():
                raise ValueError("El script ahora es un enlace simbólico.")
            current = _read_script_bytes_limited(target.resolve(strict=True))
            if hashlib.sha256(current).hexdigest() != source_hash:
                raise ValueError(
                    "El script cambió mientras Gemini preparaba la propuesta. "
                    "Cárgalo de nuevo y vuelve a intentarlo."
                )
        except (OSError, ValueError) as exc:
            self.status.set("La propuesta no se cargó porque el script cambió.")
            messagebox.showerror("Propuesta desactualizada", str(exc))
            return

        self.proposal.delete("1.0", "end")
        self.proposal.insert("1.0", proposal["proposal"])
        self.reviewed_sha256 = None
        self.reviewed_proposal_sha256 = None
        self.reviewed_script_path = None
        if not self.preview_diff():
            return
        summary = " ".join(proposal["summary"].split())
        self.status.set(
            f"Propuesta de Gemini lista: {summary[:180]} "
            "Revisa la diferencia antes de aprobar."
        )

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
                raise ValueError("Primero elige y carga un script.")

            unresolved_target = root / relative
            if unresolved_target.is_symlink():
                raise ValueError("No se permiten enlaces simbólicos como destino de edición.")
            target = unresolved_target.resolve(strict=True)
            target.relative_to(root)
            if target.suffix.lower() not in {".lua", ".luau"} or not target.is_file():
                raise ValueError("Elige un archivo .lua o .luau normal.")

            original_bytes = _read_script_bytes_limited(target)
            original = original_bytes.decode("utf-8")
            proposed = self.proposal.get("1.0", "end-1c")
            diff = make_diff(relative, original, match_newlines(original, proposed))

            self.reviewed_sha256 = hashlib.sha256(original_bytes).hexdigest()
            self.reviewed_proposal_sha256 = hashlib.sha256(proposed.encode("utf-8")).hexdigest()
            self.reviewed_script_path = relative
            self._write(self.diff_output, diff or "No hay diferencias.")
            self.status.set("Vista previa lista. Revisa estas diferencias antes de aplicarlas.")
            return True
        except (OSError, ValueError, UnicodeDecodeError) as exc:
            self.reviewed_sha256 = None
            self.reviewed_proposal_sha256 = None
            self.reviewed_script_path = None
            self._write(self.diff_output, "Vista previa no disponible. No hay cambios aprobados.")
            messagebox.showerror("No se pueden mostrar las diferencias", str(exc))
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
                raise ValueError("Previsualiza las diferencias de este script antes de aprobar el cambio.")

            proposed = self.proposal.get("1.0", "end-1c")
            proposed_hash = hashlib.sha256(proposed.encode("utf-8")).hexdigest()
            if proposed_hash != self.reviewed_proposal_sha256:
                raise ValueError("El código propuesto cambió después de la vista previa. Revísalo de nuevo.")

            unresolved_target = root / relative
            if unresolved_target.is_symlink():
                raise ValueError("No se permiten enlaces simbólicos como destino de edición.")
            target = unresolved_target.resolve(strict=True)
            target.relative_to(root)
            current_bytes = _read_script_bytes_limited(target)
            current_hash = hashlib.sha256(current_bytes).hexdigest()
            if current_hash != self.reviewed_sha256:
                raise ValueError("El archivo original cambió después de la vista previa. Revisa las diferencias de nuevo.")

            if self.diff_output.get("1.0", "end-1c") == "No hay diferencias.":
                self.status.set("No hay cambios que aplicar.")
                return

            approved = messagebox.askyesno(
                "Confirmar modificación del archivo",
                f"¿Aplicar la propuesta revisada a:\n{relative}\n\n"
                "Primero se creará una copia verificada. Esta acción modifica el archivo del proyecto. ¿Continuar?"
            )
            if not approved:
                self.status.set("Cambio cancelado. El archivo original no se ha modificado.")
                return

            proposed = match_newlines(current_bytes.decode("utf-8"), proposed)
            result = apply_proposal(
                root, relative, proposed,
                approved=True, expected_original_sha256=self.reviewed_sha256
            )
            self.reviewed_sha256 = None
            self.reviewed_proposal_sha256 = None
            self.reviewed_script_path = None
            self.status.set(f"Se aplicó el cambio a {result['target']}. Copia: {result['backup_id']}")
            messagebox.showinfo("Cambio aplicado", f"Copia verificada creada en:\n{result['backup_file']}")
            self.refresh_backups()
            self.preview_diff()
        except (OSError, ValueError, PermissionError) as exc:
            self.reviewed_sha256 = None
            self.reviewed_proposal_sha256 = None
            self.reviewed_script_path = None
            messagebox.showerror("No se aplicó el cambio", str(exc))

    def insert_template(self):
        templates = {
            "Script de servidor": (
                "ServerScriptService/NewServer.server.lua",
                "-- Script del servidor\nlocal Players = game:GetService(\"Players\")\n\n"
                "Players.PlayerAdded:Connect(function(player)\n"
                "    print(player.Name .. \" se unió al juego\")\n"
                "end)\n"
            ),
            "LocalScript": (
                "StarterPlayer/StarterPlayerScripts/NewClient.client.lua",
                "-- LocalScript del cliente\nlocal Players = game:GetService(\"Players\")\n"
                "local player = Players.LocalPlayer\n\n"
                "print(\"Cliente listo para\", player.Name)\n"
            ),
            "Script de módulo": (
                "ReplicatedStorage/Modules/NewModule.lua",
                "-- Script de módulo reutilizable\nlocal NewModule = {}\n\n"
                "function NewModule.hello()\n"
                "    print(\"Hola desde NewModule\")\n"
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
        self.status.set(
            f"Plantilla {self.script_template.get()} insertada. "
            "Revisa la ruta y el código antes de previsualizar."
        )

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
            self.status.set("Diferencias del nuevo script listas. Revísalas antes de crear el archivo.")
        except (OSError, ValueError) as exc:
            self.reviewed_new_path = None
            self.reviewed_new_sha256 = None
            messagebox.showerror("No se puede previsualizar el nuevo script", str(exc))

    def create_new(self):
        try:
            relative = self.new_script_path.get().strip().replace("\\", "/")
            proposed = self.proposal.get("1.0", "end-1c")
            if not self.reviewed_new_path or self.reviewed_new_path != relative:
                raise ValueError("Previsualiza esta ruta exacta antes de crear el script.")
            current_hash = hashlib.sha256(proposed.encode("utf-8")).hexdigest()
            if current_hash != self.reviewed_new_sha256:
                raise ValueError("El código propuesto cambió después de revisarlo. Previsualízalo de nuevo.")
            if not messagebox.askyesno(
                "Confirmar nuevo script",
                f"¿Crear este archivo nuevo?\n{relative}\n\n"
                "BloxBot no sobrescribirá archivos existentes. ¿Continuar?"
            ):
                self.status.set("Creación cancelada. No se creó ningún archivo.")
                return
            result = create_script(self._root(), relative, proposed, approved=True,
                                   expected_proposed_sha256=self.reviewed_new_sha256)
            self.reviewed_new_path = None
            self.reviewed_new_sha256 = None
            self.status.set(f"Se creó {result['target']} y se verificó su SHA-256.")
            messagebox.showinfo("Script creado", f"Creado y verificado:\n{result['target']}")
            self.scan()
        except (OSError, ValueError, PermissionError) as exc:
            self.reviewed_new_path = None
            self.reviewed_new_sha256 = None
            messagebox.showerror("No se creó el script", str(exc))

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
                raise ValueError("No hay copias para restaurar.")
            if not messagebox.askyesno(
                "Confirmar restauración",
                f"¿Restaurar la copia seleccionada ({backup_id})?\nSe reemplazará el archivo actual."
            ):
                return
            relative = restore_backup(root, backup_id, approved=True)
            self.status.set(f"Se restauró {relative} desde la copia {backup_id}.")
            messagebox.showinfo("Restauración completa", f"Restaurado: {relative}")
            self.scan()
            if self.selected_script.get() == relative:
                self.load_script()
        except (OSError, ValueError, PermissionError) as exc:
            messagebox.showerror("Falló la restauración", str(exc))


def main():
    try:
        root = tk.Tk()
    except tk.TclError as exc:
        print(
            "No se pudo iniciar la interfaz gráfica de BloxBot. "
            "Repara Python incluyendo Tcl/Tk e IDLE. "
            f"Detalle: {exc}",
            file=sys.stderr,
        )
        raise SystemExit(1) from exc
    BloxBotWindow(root)
    root.mainloop()


if __name__ == "__main__":
    main()
