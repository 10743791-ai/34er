"""Safe, approval-gated edits for Luau project files.

This module never executes Luau. Writes require an explicit approved=True flag.
"""
import difflib
import hashlib
import os
import shutil
import uuid
from datetime import datetime, timezone
from pathlib import Path

ALLOWED_EXTENSIONS = {".lua", ".luau"}
MAX_FILE_BYTES = 1_000_000
BACKUP_DIR = ".bloxbot_backups"


def _project_root(root):
    root = Path(root).expanduser().resolve(strict=True)
    if not root.is_dir():
        raise ValueError("Project path must be a folder.")
    return root


def _safe_target(root, relative_path):
    candidate_text = str(relative_path).replace("\\", "/")
    candidate = Path(candidate_text)
    if candidate.is_absolute() or not candidate_text or any(part in {"", ".", ".."} for part in candidate.parts):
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
        raise ValueError("Proposed content must be text.")
    if len(proposed_text.encode("utf-8")) > MAX_FILE_BYTES:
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
    content_bytes = proposed_text.encode("utf-8")
    if len(content_bytes) > MAX_FILE_BYTES:
        raise ValueError("The proposed file exceeds the 1 MB safety limit.")
    proposed_hash = hashlib.sha256(content_bytes).hexdigest()
    if expected_proposed_sha256 is not None and proposed_hash != expected_proposed_sha256:
        raise ValueError("The proposed content changed after review. Preview it again before approving.")
    root = _project_root(root)
    target, relative = _safe_target(root, relative_path)
    if not target.parent.is_dir():
        raise ValueError("The destination folder must already exist inside the project.")
    if target.exists():
        raise FileExistsError("A file already exists at this path. BloxBot will not overwrite it.")
    try:
        with target.open("x", encoding="utf-8", newline="") as handle:
            handle.write(proposed_text)
    except FileExistsError:
        raise FileExistsError("A file already exists at this path. BloxBot will not overwrite it.") from None
    saved_hash = hashlib.sha256(target.read_bytes()).hexdigest()
    if saved_hash != proposed_hash:
        target.unlink(missing_ok=True)
        raise OSError("Created file verification failed; the incomplete file was removed.")
    return {"target": relative, "sha256": saved_hash}


def apply_proposal(root, relative_path, proposed_text, approved=False, expected_original_sha256=None):
    if approved is not True:
        raise PermissionError("Explicit approval is required before writing.")
    if not isinstance(proposed_text, str):
        raise ValueError("Proposed content must be text.")
    if len(proposed_text.encode("utf-8")) > MAX_FILE_BYTES:
        raise ValueError("The proposed file exceeds the 1 MB safety limit.")
    root = _project_root(root)
    target, relative = _safe_target(root, relative_path)
    if not target.is_file():
        raise ValueError("The target file must already exist. Create it manually for now.")
    if target.stat().st_size > MAX_FILE_BYTES:
        raise ValueError("The existing file exceeds the 1 MB safety limit.")
    original_bytes = target.read_bytes()
    original_hash = hashlib.sha256(original_bytes).hexdigest()
    if expected_original_sha256 is not None and original_hash != expected_original_sha256:
        raise ValueError("The file changed after the diff was reviewed. Preview the diff again before approving.")
    try:
        original = original_bytes.decode("utf-8")
    except UnicodeDecodeError:
        raise ValueError("The target file is not valid UTF-8 text.") from None
    if original == proposed_text:
        raise ValueError("There are no changes to apply.")
    backup_id = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ") + "_" + uuid.uuid4().hex[:8]
    backup_base = root / BACKUP_DIR
    if backup_base.is_symlink():
        raise ValueError("The backup folder cannot be a symbolic link.")
    backup_base.mkdir(exist_ok=True)
    backup_dir = backup_base / backup_id
    backup_file = backup_dir / relative
    backup_file.parent.mkdir(parents=True, exist_ok=False)
    shutil.copy2(target, backup_file)
    try:
        temporary = target.with_name(target.name + ".bloxbot-tmp")
        temporary.write_text(proposed_text, encoding="utf-8", newline="")
        os.replace(temporary, target)
        saved_hash = hashlib.sha256(target.read_bytes()).hexdigest()
        expected_saved_hash = hashlib.sha256(proposed_text.encode("utf-8")).hexdigest()
        if saved_hash != expected_saved_hash:
            shutil.copy2(backup_file, target)
            raise OSError("Saved content verification failed; original file was restored from backup.")
    except Exception:
        if temporary.exists():
            temporary.unlink()
        raise
    return {"target": relative, "backup_id": backup_id, "backup_file": str(backup_file), "sha256": saved_hash}


def list_backups(root):
    root = _project_root(root)
    folder = root / BACKUP_DIR
    if folder.is_symlink():
        raise ValueError("The backup folder cannot be a symbolic link.")
    if not folder.is_dir():
        return []
    return sorted(
        [p for p in folder.iterdir() if p.is_dir() and not p.is_symlink()],
        key=lambda p: p.name,
        reverse=True,
    )


def restore_backup(root, backup_id, approved=False):
    if approved is not True:
        raise PermissionError("Explicit approval is required before restoring.")
    root = _project_root(root)
    if not backup_id or Path(backup_id).name != backup_id or backup_id in {".", ".."}:
        raise ValueError("Invalid backup selection.")
    backup_base = root / BACKUP_DIR
    if backup_base.is_symlink():
        raise ValueError("The backup folder cannot be a symbolic link.")
    backup_root = backup_base.resolve(strict=True)
    try:
        backup_root.relative_to(root)
    except ValueError:
        raise ValueError("Backup folder must remain inside the project.") from None
    backup_dir = (backup_root / backup_id).resolve(strict=True)
    try:
        backup_dir.relative_to(backup_root)
    except ValueError:
        raise ValueError("Backup must belong to this project.") from None
    if not backup_dir.is_dir() or backup_dir.is_symlink():
        raise ValueError("Selected backup is not a folder.")
    files = [p for p in backup_dir.rglob("*") if p.is_file() and not p.is_symlink()]
    if len(files) != 1:
        raise ValueError("Backup is incomplete or ambiguous.")
    backup_file = files[0]
    relative = backup_file.relative_to(backup_dir)
    target, _ = _safe_target(root, relative.as_posix())
    target.parent.mkdir(parents=True, exist_ok=True)
    if target.exists():
        if target.is_symlink() or not target.is_file():
            raise ValueError("Restore target is not a regular file.")
        if target.stat().st_size > MAX_FILE_BYTES:
            raise ValueError("Current target exceeds the 1 MB safety limit.")
    restore_copy = backup_file.read_bytes()
    temporary = target.with_name(target.name + ".bloxbot-restore-tmp")
    temporary.write_bytes(restore_copy)
    os.replace(temporary, target)
    return relative.as_posix()
