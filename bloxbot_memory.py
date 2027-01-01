"""Notes the user chooses to keep for one project, plus a short project summary.

Only what the user types as a note is stored, in ``.bloxbot_memory.json``
inside the project folder. Questions and answers are never saved.
"""
import json
import re

from bloxbot_changes import _atomic_write, _project_root, _read_limited

MEMORY_FILE = ".bloxbot_memory.json"
MAX_NOTES = 30
MAX_NOTE_CHARS = 300
MAX_FILE_BYTES = 64_000
MAX_SUMMARY_CHARS = 4_000
# A safety net for common key formats, not a guarantee.
LOOKS_SECRET = re.compile(r"(sk-|gsk_|AIza|ghp_|github_pat_)[A-Za-z0-9_-]{16,}|\.ROBLOSECURITY|_\|WARNING:")


def _memory_path(root):
    path = _project_root(root) / MEMORY_FILE
    if path.is_symlink():
        raise ValueError("El archivo de memoria no puede ser un enlace simbólico.")
    return path


def load_notes(root):
    path = _memory_path(root)
    if not path.exists():
        return []
    damaged = ValueError(f"No se puede leer {MEMORY_FILE}. BloxBot no lo cambió.")
    try:
        notes = json.loads(_read_limited(path, MAX_FILE_BYTES, MEMORY_FILE).decode("utf-8"))["notes"]
    except (UnicodeDecodeError, KeyError, TypeError, ValueError):
        raise damaged from None
    if (not isinstance(notes, list) or len(notes) > MAX_NOTES
            or not all(isinstance(n, str) and len(n) <= MAX_NOTE_CHARS for n in notes)):
        raise damaged
    return notes


def _save(root, notes):
    data = json.dumps({"notes": notes}, ensure_ascii=False, indent=2)
    _atomic_write(_memory_path(root), data.encode("utf-8"))
    return notes


def add_note(root, text):
    note = " ".join(text.split())
    if not note:
        raise ValueError("Escribe la nota primero.")
    if len(note) > MAX_NOTE_CHARS:
        raise ValueError(f"La nota es muy larga (máximo {MAX_NOTE_CHARS} letras).")
    if LOOKS_SECRET.search(note):
        raise ValueError("Eso parece una clave o contraseña. No la guardes en las notas.")
    notes = load_notes(root)
    if len(notes) >= MAX_NOTES:
        raise ValueError(f"Ya hay {MAX_NOTES} notas. Borra alguna.")
    return _save(root, notes + [note])


def delete_note(root, index):
    notes = load_notes(root)
    if not 0 <= index < len(notes):
        raise ValueError("Elige una nota de la lista.")
    return _save(root, notes[:index] + notes[index + 1:])


def project_summary(scan):
    """Script names and warning titles from a project scan. No code."""
    warnings = {
        report["path"]: [f"línea {f.get('line', '?')}: {f.get('titulo', 'Aviso')}"
                         for f in report.get("findings", [])]
        for report in scan.get("analysis", [])
    }
    scripts = [name for name in scan.get("scripts", []) if name.lower().endswith((".lua", ".luau"))]
    # Scripts with warnings first, so a large project keeps the useful lines.
    scripts.sort(key=lambda name: (not warnings.get(name), name))
    lines, size = [], 0
    for number, name in enumerate(scripts):
        line = f"- {name}" + ("".join(f"\n    {w}" for w in warnings.get(name, [])[:5]))
        size += len(line) + 1
        if size > MAX_SUMMARY_CHARS:
            lines.append(f"(y {len(scripts) - number} scripts más que no caben)")
            break
        lines.append(line)
    return "\n".join(lines)
