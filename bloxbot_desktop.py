"""BloxBot desktop window.

Uses only Python's standard library. Project scanning is read-only.
"""
import tkinter as tk
from tkinter import filedialog, messagebox, ttk
from pathlib import Path

from bloxbot_scan import scan_project


class BloxBotWindow:
    def __init__(self, root):
        self.root = root
        self.root.title("BloxBot — Roblox Studio Assistant")
        self.root.geometry("760x560")
        self.root.minsize(560, 420)
        self.folder = tk.StringVar()
        self.status = tk.StringVar(value="Choose a Roblox project folder to begin.")
        self._build()

    def _build(self):
        outer = ttk.Frame(self.root, padding=14)
        outer.pack(fill="both", expand=True)

        ttk.Label(outer, text="BloxBot", font=("Segoe UI", 20, "bold")).pack(anchor="w")
        ttk.Label(
            outer,
            text="Project inspection • Read-only mode • No files will be changed",
            foreground="#555555"
        ).pack(anchor="w", pady=(0, 14))

        choose = ttk.Frame(outer)
        choose.pack(fill="x")
        ttk.Entry(choose, textvariable=self.folder).pack(side="left", fill="x", expand=True)
        ttk.Button(choose, text="Choose folder…", command=self.choose_folder).pack(side="left", padx=(8, 0))
        ttk.Button(choose, text="Scan project", command=self.scan).pack(side="left", padx=(8, 0))

        ttk.Label(outer, textvariable=self.status).pack(anchor="w", pady=10)

        self.output = tk.Text(outer, wrap="word", height=20, state="disabled",
                              font=("Consolas", 10), padx=8, pady=8)
        self.output.pack(fill="both", expand=True)
        self.output.tag_configure("heading", font=("Segoe UI", 11, "bold"))
        self.output.tag_configure("warning", foreground="#9b4b00")

        footer = ttk.Frame(outer)
        footer.pack(fill="x", pady=(10, 0))
        ttk.Label(footer, text="BloxBot prototype • Scanning is read-only").pack(side="left")
        ttk.Button(footer, text="Close", command=self.root.destroy).pack(side="right")

    def choose_folder(self):
        selected = filedialog.askdirectory(title="Select your Roblox project folder")
        if selected:
            self.folder.set(selected)
            self.status.set("Folder selected. Click Scan project.")

    def _write(self, text, tag=None):
        self.output.configure(state="normal")
        self.output.delete("1.0", "end")
        self.output.insert("end", text, tag)
        self.output.configure(state="disabled")

    def scan(self):
        folder = self.folder.get().strip()
        if not folder:
            messagebox.showinfo("Choose a folder", "First choose the folder of your Roblox project.")
            return
        self.status.set("Scanning…")
        self.root.update_idletasks()
        try:
            result = scan_project(Path(folder))
        except (OSError, ValueError) as exc:
            self.status.set("Scan failed.")
            messagebox.showerror("Could not scan folder", str(exc))
            return

        lines = [
            "PROJECT SCAN — READ ONLY",
            "=" * 56,
            f"Folder: {result['root']}",
            f"Luau scripts found: {result['script_count']}",
            "",
            "SCRIPTS",
            "-" * 56,
        ]
        lines.extend(f"  • {name}" for name in result["scripts"] or ["No .lua or .luau files found."])
        lines.extend(["", "EXACT DUPLICATES", "-" * 56])
        if result["duplicate_groups"]:
            for group in result["duplicate_groups"]:
                lines.append("  • " + "  =  ".join(group))
        else:
            lines.append("  None found.")
        if result["skipped_large_files"]:
            lines.extend(["", f"Files skipped (over 1 MB): {len(result['skipped_large_files'])}"])
        if result["unreadable_files"]:
            lines.extend(["", f"Files that could not be read: {len(result['unreadable_files'])}"])
        lines.extend(["", "No files were created, edited, moved, or deleted."])
        self._write("\n".join(lines))
        self.status.set(f"Scan complete: {result['script_count']} script(s) found.")


def main():
    root = tk.Tk()
    BloxBotWindow(root)
    root.mainloop()


if __name__ == "__main__":
    main()
