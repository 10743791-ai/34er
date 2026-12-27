"""Read-only Luau inventory and exact-duplicate scanner.

Usage: py -3 bloxbot_scan.py "C:\\path\\to\\your\\project"
No files are created, changed, or deleted.
"""
import argparse
import hashlib
import os
from pathlib import Path

EXTENSIONS = {".lua", ".luau"}
SKIP_DIRS = {".git", ".svn", "node_modules", "__pycache__"}
MAX_FILE_BYTES = 1_000_000


def scan_project(root):
    root = Path(root).expanduser().resolve(strict=True)
    if not root.is_dir():
        raise ValueError("The selected path is not a folder.")

    files = []
    oversized = []
    unreadable = []
    hashes = {}

    def record_walk_error(error):
        unreadable.append(str(getattr(error, "filename", None) or error))

    # Prune ignored and symbolic-link directories before descending into them.
    # This is more efficient than recursively listing a folder and filtering
    # its contents afterward, especially in large Roblox projects.
    for current_name, directory_names, file_names in os.walk(
        root, topdown=True, followlinks=False, onerror=record_walk_error
    ):
        current = Path(current_name)
        directory_names[:] = sorted(
            name for name in directory_names
            if name not in SKIP_DIRS
            and not name.startswith(".")
            and not (current / name).is_symlink()
        )

        for filename in sorted(file_names):
            path = current / filename
            if path.is_symlink() or path.suffix.lower() not in EXTENSIONS:
                continue
            try:
                if not path.is_file():
                    continue
                relative = path.relative_to(root)
                if path.stat().st_size > MAX_FILE_BYTES:
                    oversized.append(relative.as_posix())
                    continue
                digest = hashlib.sha256(path.read_bytes()).hexdigest()
                name = relative.as_posix()
                files.append(name)
                hashes.setdefault(digest, []).append(name)
            except (OSError, ValueError) as error:
                unreadable.append(str(path))

    files.sort()
    oversized.sort()
    unreadable.sort()
    duplicates = sorted(
        (sorted(group) for group in hashes.values() if len(group) > 1),
        key=lambda group: group[0],
    )
    return {
        "root": str(root),
        "script_count": len(files),
        "scripts": files,
        "duplicate_groups": duplicates,
        "skipped_large_files": oversized,
        "unreadable_files": unreadable,
        "read_only": True,
    }


def main():
    parser = argparse.ArgumentParser(description="Scan a Roblox project for Luau scripts and exact duplicates (read-only).")
    parser.add_argument("folder", help="Project folder to scan")
    args = parser.parse_args()
    try:
        result = scan_project(args.folder)
    except (OSError, ValueError) as exc:
        parser.error(str(exc))
    print(f"Project: {result['root']}")
    print(f"Luau scripts found: {result['script_count']}")
    print("Exact duplicate groups:")
    if not result["duplicate_groups"]:
        print("  None found")
    for group in result["duplicate_groups"]:
        print("  - " + " = ".join(group))
    if result["skipped_large_files"]:
        print(f"Skipped files over 1 MB: {len(result['skipped_large_files'])}")
    if result["unreadable_files"]:
        print(f"Unreadable files: {len(result['unreadable_files'])}")
    print("Read-only scan complete; no project files were changed.")


if __name__ == "__main__":
    main()
