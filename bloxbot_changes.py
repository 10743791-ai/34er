"""Approval-gated Luau file operations with atomic writes and recoverable backups."""
import difflib
import hashlib
import json
import os
import shutil
import tempfile
import uuid
from datetime import datetime, timezone
from pathlib import Path, PureWindowsPath

ALLOWED_EXTENSIONS = {".lua", ".luau"}
MAX_FILE_BYTES = 1_000_000
BACKUP_DIR = ".bloxbot_backups"
BACKUP_MANIFEST = ".bloxbot-manifest.json"
MAX_MANIFEST_BYTES = 16_384


def _project_root(root):
    root = Path(root).expanduser().resolve(strict=True)
    if not root.is_dir():
        raise ValueError("La ruta del proyecto debe ser una carpeta.")
    return root


def _safe_target(root, relative_path):
    candidate_text = str(relative_path).replace("\\", "/")
    candidate = Path(candidate_text)
    windows_candidate = PureWindowsPath(candidate_text)
    if (
        not candidate_text
        or "\x00" in candidate_text
        or candidate.is_absolute()
        or windows_candidate.is_absolute()
        or bool(windows_candidate.drive)
        or any(part in {"", ".", ".."} for part in candidate.parts)
        or any(part == ".." for part in windows_candidate.parts)
    ):
        raise ValueError("Elige una ruta relativa dentro del proyecto.")
    if candidate.suffix.lower() not in ALLOWED_EXTENSIONS:
        raise ValueError("Solo se pueden cambiar archivos .lua y .luau.")

    target = (root / candidate).resolve(strict=False)
    try:
        target.relative_to(root)
    except ValueError:
        raise ValueError("El archivo debe permanecer dentro del proyecto seleccionado.") from None

    current = root
    for part in candidate.parts:
        current = current / part
        if current.is_symlink():
            raise ValueError("No se permiten enlaces simbólicos como destino de edición.")
    return target, candidate.as_posix()


def _sha256(content):
    return hashlib.sha256(content).hexdigest()


def _read_limited(path, limit, description):
    """Read at most limit + 1 bytes so concurrent file growth stays bounded."""
    with Path(path).open("rb") as handle:
        content = handle.read(limit + 1)
    if len(content) > limit:
        raise ValueError(f"{description} supera el límite de seguridad de {limit:,} bytes.")
    return content


def _write_temp(target, content):
    """Write beside target so os.replace remains on the same filesystem."""
    fd, temporary_name = tempfile.mkstemp(
        prefix=f".{target.name}.bloxbot-",
        suffix=".tmp",
        dir=str(target.parent),
    )
    temporary = Path(temporary_name)
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(content)
            handle.flush()
            os.fsync(handle.fileno())
        return temporary
    except Exception:
        temporary.unlink(missing_ok=True)
        raise


def _atomic_write(target, content):
    temporary = _write_temp(target, content)
    try:
        os.replace(temporary, target)
    finally:
        temporary.unlink(missing_ok=True)


def _store_backup(root, relative, content):
    backup_base = root / BACKUP_DIR
    if backup_base.is_symlink():
        raise ValueError("La carpeta de copias no puede ser un enlace simbólico.")
    backup_base.mkdir(exist_ok=True)
    backup_id = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ") + "_" + uuid.uuid4().hex[:8]
    backup_dir = backup_base / backup_id
    backup_dir.mkdir()
    backup_file = backup_dir / relative
    try:
        backup_file.parent.mkdir(parents=True, exist_ok=True)
        with backup_file.open("xb") as handle:
            handle.write(content)
            handle.flush()
            os.fsync(handle.fileno())
        digest = _sha256(_read_limited(backup_file, MAX_FILE_BYTES, "La copia de seguridad"))
        if digest != _sha256(content):
            raise OSError("No se pudo verificar la copia de seguridad.")

        manifest = {
            "format": 1,
            "path": relative,
            "sha256": digest,
            "size_bytes": len(content),
        }
        manifest_path = backup_dir / BACKUP_MANIFEST
        with manifest_path.open("x", encoding="utf-8", newline="") as handle:
            json.dump(manifest, handle, ensure_ascii=True, sort_keys=True)
            handle.write(chr(10))
            handle.flush()
            os.fsync(handle.fileno())
    except Exception:
        shutil.rmtree(backup_dir, ignore_errors=True)
        raise
    return backup_id, backup_file


def match_newlines(original, proposed):
    """Use CRLF throughout the proposal when the original file uses only CRLF."""
    crlf = original.count("\r\n")
    if not crlf or crlf != original.count("\n"):
        return proposed
    return proposed.replace("\r\n", "\n").replace("\n", "\r\n")


def make_diff(relative_path, original, proposed):
    return "".join(difflib.unified_diff(
        original.splitlines(keepends=True),
        proposed.splitlines(keepends=True),
        fromfile=f"a/{relative_path}",
        tofile=f"b/{relative_path}",
    ))


def preview_new_script(root, relative_path, proposed_text):
    """Validate and show a diff for a script that does not exist yet."""
    if not isinstance(proposed_text, str):
        raise ValueError("El contenido propuesto debe ser texto.")
    content = proposed_text.encode("utf-8")
    if len(content) > MAX_FILE_BYTES:
        raise ValueError("El archivo propuesto supera el límite de seguridad de 1 MB.")
    root = _project_root(root)
    target, relative = _safe_target(root, relative_path)
    if not target.parent.is_dir():
        raise ValueError("La carpeta de destino debe existir dentro del proyecto.")
    if target.exists():
        raise FileExistsError("Ya existe un archivo en esta ruta. BloxBot no lo sobrescribirá.")
    diff = "".join(difflib.unified_diff([], proposed_text.splitlines(keepends=True),
        fromfile="/dev/null", tofile=f"b/{relative}"))
    return {"target": relative, "diff": diff or "El archivo nuevo está vacío."}


def create_script(root, relative_path, proposed_text, approved=False, expected_proposed_sha256=None):
    """Create a new Luau file only after approval; never overwrite an existing path."""
    if approved is not True:
        raise PermissionError("Se requiere aprobación explícita para crear un script.")
    if not isinstance(proposed_text, str):
        raise ValueError("El contenido propuesto debe ser texto.")
    content = proposed_text.encode("utf-8")
    if len(content) > MAX_FILE_BYTES:
        raise ValueError("El archivo propuesto supera el límite de seguridad de 1 MB.")
    proposed_hash = _sha256(content)
    if expected_proposed_sha256 is not None and proposed_hash != expected_proposed_sha256:
        raise ValueError("El contenido propuesto cambió después de revisarlo. Previsualízalo antes de aprobar.")

    root = _project_root(root)
    target, relative = _safe_target(root, relative_path)
    if not target.parent.is_dir():
        raise ValueError("La carpeta de destino debe existir dentro del proyecto.")

    created = False
    try:
        with target.open("xb") as handle:
            created = True
            handle.write(content)
            handle.flush()
            os.fsync(handle.fileno())
        saved_hash = _sha256(_read_limited(target, MAX_FILE_BYTES, "El archivo guardado"))
        if saved_hash != proposed_hash:
            raise OSError("No se pudo verificar el archivo creado.")
    except FileExistsError:
        raise FileExistsError("Ya existe un archivo en esta ruta. BloxBot no lo sobrescribirá.") from None
    except Exception:
        if created:
            target.unlink(missing_ok=True)
        raise
    return {"target": relative, "sha256": saved_hash}


def apply_proposal(root, relative_path, proposed_text, approved=False, expected_original_sha256=None):
    """Back up, then atomically replace an existing file after approval."""
    if approved is not True:
        raise PermissionError("Se requiere aprobación explícita antes de escribir.")
    if not isinstance(proposed_text, str):
        raise ValueError("El contenido propuesto debe ser texto.")
    proposed_bytes = proposed_text.encode("utf-8")
    if len(proposed_bytes) > MAX_FILE_BYTES:
        raise ValueError("El archivo propuesto supera el límite de seguridad de 1 MB.")

    root = _project_root(root)
    target, relative = _safe_target(root, relative_path)
    if not target.is_file():
        raise ValueError("El archivo de destino debe existir. Créalo manualmente primero.")
    original_bytes = _read_limited(target, MAX_FILE_BYTES, "El archivo existente")
    original_hash = _sha256(original_bytes)
    if expected_original_sha256 is not None and original_hash != expected_original_sha256:
        raise ValueError("El archivo cambió después de revisar las diferencias. Vuelve a previsualizarlas antes de aprobar.")
    try:
        original_text = original_bytes.decode("utf-8")
    except UnicodeDecodeError:
        raise ValueError("El archivo de destino no es texto UTF-8 válido.") from None
    if original_text == proposed_text:
        raise ValueError("No hay cambios que aplicar.")

    backup_id, backup_file = _store_backup(root, relative, original_bytes)
    temporary = None
    replaced = False
    try:
        temporary = _write_temp(target, proposed_bytes)

        # Detect a concurrent edit made while the backup/temp file was prepared.
        if _sha256(_read_limited(target, MAX_FILE_BYTES, "El archivo actual")) != original_hash:
            raise ValueError("El archivo cambió durante la aprobación. Revisa otra vez las diferencias.")

        os.replace(temporary, target)
        replaced = True
        saved_hash = _sha256(_read_limited(target, MAX_FILE_BYTES, "El archivo guardado"))
        if saved_hash != _sha256(proposed_bytes):
            raise OSError("No se pudo verificar el contenido guardado.")
    except Exception:
        if replaced:
            try:
                _atomic_write(target, original_bytes)
            except OSError as rollback_error:
                raise OSError(
                    "Falló la escritura y también la restauración automática. "
                    f"El original verificado se conserva en: {backup_file}"
                ) from rollback_error
        raise
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)

    return {
        "target": relative,
        "backup_id": backup_id,
        "backup_file": str(backup_file),
        "sha256": saved_hash,
    }


def list_backups(root):
    root = _project_root(root)
    folder = root / BACKUP_DIR
    if folder.is_symlink():
        raise ValueError("La carpeta de copias no puede ser un enlace simbólico.")
    if not folder.is_dir():
        return []
    return sorted(
        [path for path in folder.iterdir() if path.is_dir() and not path.is_symlink()],
        key=lambda path: path.name,
        reverse=True,
    )


def restore_backup(root, backup_id, approved=False):
    """Restore a verified backup, first preserving the current file for undo."""
    if approved is not True:
        raise PermissionError("Se requiere aprobación explícita antes de restaurar.")
    root = _project_root(root)

    windows_backup_id = PureWindowsPath(str(backup_id))
    if (
        not backup_id
        or Path(backup_id).name != backup_id
        or "/" in str(backup_id)
        or "\\" in str(backup_id)
        or windows_backup_id.drive
        or windows_backup_id.is_absolute()
        or backup_id in {".", ".."}
    ):
        raise ValueError("La copia seleccionada no es válida.")

    backup_base = root / BACKUP_DIR
    if backup_base.is_symlink():
        raise ValueError("La carpeta de copias no puede ser un enlace simbólico.")
    backup_root = backup_base.resolve(strict=True)
    try:
        backup_root.relative_to(root)
    except ValueError:
        raise ValueError("La carpeta de copias debe permanecer dentro del proyecto.") from None

    backup_candidate = backup_root / backup_id
    if backup_candidate.is_symlink():
        raise ValueError("La copia seleccionada no puede ser un enlace simbólico.")
    backup_dir = backup_candidate.resolve(strict=True)
    try:
        backup_dir.relative_to(backup_root)
    except ValueError:
        raise ValueError("La copia debe pertenecer a este proyecto.") from None
    if not backup_dir.is_dir():
        raise ValueError("La copia seleccionada no es una carpeta.")

    files = [
        path for path in backup_dir.rglob("*")
        if path.is_file()
        and not path.is_symlink()
        and path.name != BACKUP_MANIFEST
    ]
    if len(files) != 1:
        raise ValueError("La copia está incompleta o contiene archivos ambiguos.")
    backup_file = files[0]
    manifest_path = backup_dir / BACKUP_MANIFEST
    if manifest_path.is_symlink():
        raise ValueError("El manifiesto de integridad no puede ser un enlace simbólico.")
    current = backup_dir
    for part in backup_file.relative_to(backup_dir).parts:
        current = current / part
        if current.is_symlink():
            raise ValueError("No se permiten enlaces simbólicos dentro de las copias.")

    relative = backup_file.relative_to(backup_dir).as_posix()
    target, _ = _safe_target(root, relative)
    if backup_file.stat().st_size > MAX_FILE_BYTES:
        raise ValueError("La copia seleccionada supera el límite de seguridad de 1 MB.")

    restore_bytes = _read_limited(backup_file, MAX_FILE_BYTES, "La copia seleccionada")
    try:
        restore_bytes.decode("utf-8")
    except UnicodeDecodeError:
        raise ValueError("La copia seleccionada no es texto UTF-8 válido.") from None

    # New backups carry a persistent checksum manifest. Older backups remain
    # restorable for compatibility, but cannot provide post-creation integrity
    # verification because earlier versions did not save a checksum.
    if manifest_path.exists():
        try:
            manifest = json.loads(_read_limited(manifest_path, MAX_MANIFEST_BYTES, "El manifiesto de integridad").decode("utf-8"))
        except (OSError, ValueError, json.JSONDecodeError):
            raise ValueError("Falta el manifiesto de integridad o no es válido.") from None
        expected_path = backup_file.relative_to(backup_dir).as_posix()
        if (
            not isinstance(manifest, dict)
            or manifest.get("format") != 1
            or manifest.get("path") != expected_path
            or manifest.get("size_bytes") != len(restore_bytes)
            or not isinstance(manifest.get("sha256"), str)
            or manifest.get("sha256") != _sha256(restore_bytes)
        ):
            raise ValueError("Falló la verificación de integridad; la copia podría haberse modificado.")

    target.parent.mkdir(parents=True, exist_ok=True)
    current_bytes = None
    if target.exists():
        if target.is_symlink() or not target.is_file():
            raise ValueError("El destino de restauración no es un archivo normal.")
        current_bytes = _read_limited(target, MAX_FILE_BYTES, "El archivo actual")
        try:
            current_bytes.decode("utf-8")
        except UnicodeDecodeError:
            raise ValueError("El archivo actual no es texto UTF-8 válido.") from None

    # Every restore is itself reversible: preserve the file being replaced.
    # Compare the target again immediately before replacement so a concurrent
    # edit (or a newly-created file) is not silently overwritten.
    current_hash = _sha256(current_bytes) if current_bytes is not None else None
    undo_backup_file = None
    if current_bytes is not None:
        _, undo_backup_file = _store_backup(root, relative, current_bytes)

    temporary = None
    replaced = False
    try:
        temporary = _write_temp(target, restore_bytes)
        if current_hash is None:
            if target.exists() or target.is_symlink():
                raise ValueError(
                    "Apareció un archivo en el destino. No se sobrescribió; revísalo primero."
                )
        else:
            try:
                latest_bytes = _read_limited(target, MAX_FILE_BYTES, "El archivo actual")
            except OSError:
                raise ValueError(
                    "El destino cambió o desapareció durante la restauración. Revísalo primero."
                ) from None
            if _sha256(latest_bytes) != current_hash:
                raise ValueError(
                    "El destino cambió durante la restauración. No se sobrescribió; revísalo primero."
                )

        os.replace(temporary, target)
        temporary = None
        replaced = True
        if _sha256(_read_limited(target, MAX_FILE_BYTES, "El archivo restaurado")) != _sha256(restore_bytes):
            raise OSError("No se pudo verificar el contenido restaurado.")
    except Exception as restore_error:
        if replaced and current_bytes is not None:
            try:
                _atomic_write(target, current_bytes)
            except OSError as rollback_error:
                raise OSError(
                    "Falló la restauración y también la reversión automática. "
                    f"La copia previa se conserva en: {undo_backup_file}"
                ) from rollback_error
        raise restore_error
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)

    return relative
