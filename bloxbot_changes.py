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
WINDOWS_RESERVED_NAMES = {
    "CON", "PRN", "AUX", "NUL",
    *(f"COM{number}" for number in range(1, 10)),
    *(f"LPT{number}" for number in range(1, 10)),
}


def _project_root(root):
    root = Path(root).expanduser().resolve(strict=True)
    if not root.is_dir():
        raise ValueError("Project path must be a folder.")
    return root


def _safe_target(root, relative_path):
    candidate_text = str(relative_path).replace("\\", "/")
    candidate = Path(candidate_text)
    windows_candidate = PureWindowsPath(candidate_text)
    invalid_windows_component = any(
        ":" in part
        or part.rstrip(" .").split(".", 1)[0].upper() in WINDOWS_RESERVED_NAMES
        for part in candidate.parts
    )
    if (
        not candidate_text
        or "\x00" in candidate_text
        or invalid_windows_component
        or candidate.is_absolute()
        or windows_candidate.is_absolute()
        or bool(windows_candidate.drive)
        or any(part in {"", ".", ".."} for part in candidate.parts)
        or any(part == ".." for part in windows_candidate.parts)
    ):
        raise ValueError("Choose a relative file path inside the project.")
    if candidate.suffix.lower() not in ALLOWED_EXTENSIONS:
        raise ValueError("Only .lua and .luau files can be changed.")

    target = (root / candidate).resolve(strict=False)
    try:
        target.relative_to(root)
    except ValueError:
        raise ValueError("The target must stay inside the selected project.") from None

    current = root
    for part in candidate.parts:
        current = current / part
        if current.is_symlink():
            raise ValueError("Symbolic links are not allowed as edit targets.")
    return target, candidate.as_posix()


def _sha256(content):
    return hashlib.sha256(content).hexdigest()


def _read_limited(path, limit, description):
    """Read at most limit + 1 bytes so concurrent file growth stays bounded."""
    with Path(path).open("rb") as handle:
        content = handle.read(limit + 1)
    if len(content) > limit:
        raise ValueError(f"{description} exceeds the {limit:,}-byte safety limit.")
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
        raise ValueError("The backup folder cannot be a symbolic link.")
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
        digest = _sha256(_read_limited(backup_file, MAX_FILE_BYTES, "Backup"))
        if digest != _sha256(content):
            raise OSError("Backup verification failed.")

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


def make_diff(relative_path, original, proposed):
    lines = difflib.unified_diff(
        original.splitlines(keepends=True),
        proposed.splitlines(keepends=True),
        fromfile=f"a/{relative_path}",
        tofile=f"b/{relative_path}",
    )
    # A last line without a newline would otherwise be glued to the next one.
    return "".join(
        line if line.endswith(("\n", "\r")) else line + "\n\\ No newline at end of file\n"
        for line in lines
    )


def preview_new_script(root, relative_path, proposed_text):
    """Validate and show a diff for a script that does not exist yet."""
    if not isinstance(proposed_text, str):
        raise ValueError("Proposed content must be text.")
    content = proposed_text.encode("utf-8")
    if len(content) > MAX_FILE_BYTES:
        raise ValueError("The proposed file exceeds the 1 MB safety limit.")
    root = _project_root(root)
    target, relative = _safe_target(root, relative_path)
    if not target.parent.is_dir():
        raise ValueError("The destination folder must already exist inside the project.")
    if target.exists():
        raise FileExistsError("A file already exists at this path. BloxBot will not overwrite it.")
    diff = "".join(difflib.unified_diff([], proposed_text.splitlines(keepends=True),
        fromfile="/dev/null", tofile=f"b/{relative}"))
    return {"target": relative, "diff": diff or "The new file is empty."}


def create_script(root, relative_path, proposed_text, approved=False, expected_proposed_sha256=None):
    """Create a new Luau file only after approval; never overwrite an existing path."""
    if approved is not True:
        raise PermissionError("Explicit approval is required before creating a script.")
    if not isinstance(proposed_text, str):
        raise ValueError("Proposed content must be text.")
    content = proposed_text.encode("utf-8")
    if len(content) > MAX_FILE_BYTES:
        raise ValueError("The proposed file exceeds the 1 MB safety limit.")
    proposed_hash = _sha256(content)
    if expected_proposed_sha256 is not None and proposed_hash != expected_proposed_sha256:
        raise ValueError("The proposed content changed after review. Preview it again before approving.")

    root = _project_root(root)
    target, relative = _safe_target(root, relative_path)
    if not target.parent.is_dir():
        raise ValueError("The destination folder must already exist inside the project.")

    created = False
    try:
        with target.open("xb") as handle:
            created = True
            handle.write(content)
            handle.flush()
            os.fsync(handle.fileno())
        saved_hash = _sha256(_read_limited(target, MAX_FILE_BYTES, "Saved file"))
        if saved_hash != proposed_hash:
            raise OSError("Created file verification failed.")
    except FileExistsError:
        raise FileExistsError("A file already exists at this path. BloxBot will not overwrite it.") from None
    except Exception:
        if created:
            target.unlink(missing_ok=True)
        raise
    return {"target": relative, "sha256": saved_hash}


def apply_proposal(root, relative_path, proposed_text, approved=False, expected_original_sha256=None):
    """Back up, then atomically replace an existing file after approval."""
    if approved is not True:
        raise PermissionError("Explicit approval is required before writing.")
    if not isinstance(proposed_text, str):
        raise ValueError("Proposed content must be text.")
    proposed_bytes = proposed_text.encode("utf-8")
    if len(proposed_bytes) > MAX_FILE_BYTES:
        raise ValueError("The proposed file exceeds the 1 MB safety limit.")

    root = _project_root(root)
    target, relative = _safe_target(root, relative_path)
    if not target.is_file():
        raise ValueError("The target file must already exist. Create it manually for now.")
    original_bytes = _read_limited(target, MAX_FILE_BYTES, "The existing file")
    original_hash = _sha256(original_bytes)
    if expected_original_sha256 is not None and original_hash != expected_original_sha256:
        raise ValueError("The file changed after the diff was reviewed. Preview the diff again before approving.")
    try:
        original_text = original_bytes.decode("utf-8")
    except UnicodeDecodeError:
        raise ValueError("The target file is not valid UTF-8 text.") from None
    if original_text == proposed_text:
        raise ValueError("There are no changes to apply.")

    backup_id, backup_file = _store_backup(root, relative, original_bytes)
    temporary = None
    replaced = False
    try:
        temporary = _write_temp(target, proposed_bytes)

        # Detect a concurrent edit made while the backup/temp file was prepared.
        if _sha256(_read_limited(target, MAX_FILE_BYTES, "Current target")) != original_hash:
            raise ValueError("The file changed during approval. Review the diff again before applying.")

        os.replace(temporary, target)
        replaced = True
        saved_hash = _sha256(_read_limited(target, MAX_FILE_BYTES, "Saved file"))
        if saved_hash != _sha256(proposed_bytes):
            raise OSError("Saved content verification failed.")
    except Exception:
        if replaced:
            try:
                _atomic_write(target, original_bytes)
            except OSError as rollback_error:
                raise OSError(
                    "The write failed and automatic rollback also failed. "
                    f"The verified original is preserved at: {backup_file}"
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
        raise ValueError("The backup folder cannot be a symbolic link.")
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
        raise PermissionError("Explicit approval is required before restoring.")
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
        raise ValueError("Invalid backup selection.")

    backup_base = root / BACKUP_DIR
    if backup_base.is_symlink():
        raise ValueError("The backup folder cannot be a symbolic link.")
    backup_root = backup_base.resolve(strict=True)
    try:
        backup_root.relative_to(root)
    except ValueError:
        raise ValueError("Backup folder must remain inside the project.") from None

    backup_candidate = backup_root / backup_id
    if backup_candidate.is_symlink():
        raise ValueError("A backup selection cannot be a symbolic link.")
    backup_dir = backup_candidate.resolve(strict=True)
    try:
        backup_dir.relative_to(backup_root)
    except ValueError:
        raise ValueError("Backup must belong to this project.") from None
    if not backup_dir.is_dir():
        raise ValueError("Selected backup is not a folder.")

    files = [
        path for path in backup_dir.rglob("*")
        if path.is_file()
        and not path.is_symlink()
        and path.name != BACKUP_MANIFEST
    ]
    if len(files) != 1:
        raise ValueError("Backup is incomplete or ambiguous.")
    backup_file = files[0]
    manifest_path = backup_dir / BACKUP_MANIFEST
    if manifest_path.is_symlink():
        raise ValueError("Backup integrity manifest cannot be a symbolic link.")
    current = backup_dir
    for part in backup_file.relative_to(backup_dir).parts:
        current = current / part
        if current.is_symlink():
            raise ValueError("Symbolic links are not allowed inside backups.")

    relative = backup_file.relative_to(backup_dir).as_posix()
    target, _ = _safe_target(root, relative)
    if backup_file.stat().st_size > MAX_FILE_BYTES:
        raise ValueError("Selected backup exceeds the 1 MB safety limit.")

    restore_bytes = _read_limited(backup_file, MAX_FILE_BYTES, "Selected backup")
    try:
        restore_bytes.decode("utf-8")
    except UnicodeDecodeError:
        raise ValueError("Selected backup is not valid UTF-8 text.") from None

    # New backups carry a persistent checksum manifest. Older backups remain
    # restorable for compatibility, but cannot provide post-creation integrity
    # verification because earlier versions did not save a checksum.
    if manifest_path.exists():
        try:
            manifest = json.loads(_read_limited(manifest_path, MAX_MANIFEST_BYTES, "Backup integrity manifest").decode("utf-8"))
        except (OSError, ValueError, json.JSONDecodeError):
            raise ValueError("Backup integrity manifest is missing or invalid.") from None
        expected_path = backup_file.relative_to(backup_dir).as_posix()
        if (
            not isinstance(manifest, dict)
            or manifest.get("format") != 1
            or manifest.get("path") != expected_path
            or manifest.get("size_bytes") != len(restore_bytes)
            or not isinstance(manifest.get("sha256"), str)
            or manifest.get("sha256") != _sha256(restore_bytes)
        ):
            raise ValueError("Backup integrity verification failed; the backup may have been modified.")

    target.parent.mkdir(parents=True, exist_ok=True)
    current_bytes = None
    if target.exists():
        if target.is_symlink() or not target.is_file():
            raise ValueError("Restore target is not a regular file.")
        current_bytes = _read_limited(target, MAX_FILE_BYTES, "Current target")
        try:
            current_bytes.decode("utf-8")
        except UnicodeDecodeError:
            raise ValueError("Current target is not valid UTF-8 text.") from None

    # Every restore is itself reversible: preserve the file being replaced.
    # Compare the target again immediately before replacement so a concurrent
    # edit (or a newly-created file) is not silently overwritten.
    current_hash = _sha256(current_bytes) if current_bytes is not None else None
    undo_backup_file = None
    if current_bytes is not None:
        _, undo_backup_file = _store_backup(root, relative, current_bytes)

    temporary = None
    replaced = False
    replaced_signature = None
    try:
        temporary = _write_temp(target, restore_bytes)
        if current_hash is None:
            if target.exists() or target.is_symlink():
                raise ValueError(
                    "A file appeared at the restore target. Nothing was overwritten; review it first."
                )
        else:
            try:
                latest_bytes = _read_limited(target, MAX_FILE_BYTES, "Current target")
            except OSError:
                raise ValueError(
                    "The restore target changed or disappeared during restore. Review it first."
                ) from None
            if _sha256(latest_bytes) != current_hash:
                raise ValueError(
                    "The restore target changed during restore. Nothing was overwritten; review it first."
                )

        os.replace(temporary, target)
        temporary = None
        replaced = True
        replaced_stat = target.stat()
        replaced_signature = (
            replaced_stat.st_dev,
            replaced_stat.st_ino,
            replaced_stat.st_size,
            replaced_stat.st_mtime_ns,
            replaced_stat.st_ctime_ns,
        )
        if _sha256(_read_limited(target, MAX_FILE_BYTES, "Restored file")) != _sha256(restore_bytes):
            raise OSError("Restored content verification failed.")
    except Exception as restore_error:
        if replaced:
            if current_bytes is not None:
                try:
                    _atomic_write(target, current_bytes)
                except OSError as rollback_error:
                    raise OSError(
                        "The restore failed and automatic rollback also failed. "
                        f"The pre-restore copy is preserved at: {undo_backup_file}"
                    ) from rollback_error
            else:
                try:
                    current_stat = target.stat()
                    current_signature = (
                        current_stat.st_dev,
                        current_stat.st_ino,
                        current_stat.st_size,
                        current_stat.st_mtime_ns,
                        current_stat.st_ctime_ns,
                    )
                    if current_signature != replaced_signature:
                        raise OSError(
                            "The new restore target changed during verification and was left in place."
                        )
                    target.unlink()
                except FileNotFoundError:
                    pass
                except OSError as cleanup_error:
                    raise OSError(
                        "The restore failed and its new target could not be safely removed. "
                        "Check the target path before continuing."
                    ) from cleanup_error
        raise restore_error
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)

    return relative
