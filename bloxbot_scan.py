"""Read-only Luau inventory and exact-duplicate scanner.

Usage: py -3 bloxbot_scan.py "C:\\path\\to\\your\\project"
No files are created, changed, or deleted.
"""
import argparse
import hashlib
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
    for path in sorted(root.rglob("*")):
        try:
            if path.is_symlink() or not path.is_file():
                continue
            relative = path.relative_to(root)
            if any(part in SKIP_DIRS or part.startswith(".") for part in relative.parts[:-1]):
                continue
            if path.suffix.lower() not in EXTENSIONS:
                continue
            if path.stat().st_size > MAX_FILE_BYTES:
                oversized.append(relative.as_posix())
                continue
            content = path.read_bytes()
            digest = hashlib.sha256(content).hexdigest()
            name = relative.as_posix()
            files.append(name)
            hashes.setdefault(digest, []).append(name)
        except (OSError, ValueError):
            unreadable.append(str(path))

    duplicates = [group for group in hashes.values() if len(group) > 1]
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
