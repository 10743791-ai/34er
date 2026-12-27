"""Read-only Luau inventory, static review hints, and exact-duplicate scanner.

Usage: py -3 bloxbot_scan.py "C:\\path\\to\\your\\project"
No files are created, changed, or deleted. Heuristic findings are review hints,
not proof of a defect or Luau syntax validation.
"""
import argparse
import hashlib
import os
from collections import Counter, OrderedDict
from copy import deepcopy
from pathlib import Path

from bloxbot_analysis import analyze_source

EXTENSIONS = {".lua", ".luau"}
SKIP_DIRS = {".git", ".svn", "node_modules", "__pycache__"}
MAX_FILE_BYTES = 1_000_000
MAX_PROJECT_SCRIPTS = 5_000
MAX_TOTAL_SOURCE_BYTES = 50 * 1024 * 1024
MAX_CLI_FINDINGS = 50
MAX_ANALYSIS_CACHE_ENTRIES = 128


def _read_bounded_file(path, max_bytes):
    """Read a stable file snapshot without exceeding a per-file or scan budget."""
    with path.open("rb") as handle:
        before = os.fstat(handle.fileno())
        if before.st_size > MAX_FILE_BYTES:
            return "oversized", None
        if before.st_size > max_bytes:
            return "total_limit", None

        content = handle.read(max_bytes + 1)
        after = os.fstat(handle.fileno())

    if len(content) > MAX_FILE_BYTES or after.st_size > MAX_FILE_BYTES:
        return "oversized", None
    if len(content) > max_bytes or after.st_size > max_bytes:
        return "total_limit", None
    if (
        before.st_size != after.st_size
        or len(content) != after.st_size
        or before.st_mtime_ns != after.st_mtime_ns
        or before.st_ctime_ns != after.st_ctime_ns
    ):
        raise OSError("File changed while it was being scanned.")
    return None, content


def scan_project(root):
    root = Path(root).expanduser().resolve(strict=True)
    if not root.is_dir():
        raise ValueError("The selected path is not a folder.")

    files = []
    oversized = []
    unreadable = []
    hashes = {}
    analysis = []
    cached_analysis = OrderedDict()
    finding_counts = Counter()
    omitted_findings = 0
    total_source_bytes = 0
    scan_limit_reached = False
    scanned_script_count = 0

    def record_walk_error(error):
        unreadable.append(str(getattr(error, "filename", None) or error))

    # Prune ignored and symbolic-link directories before descending into them.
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
            if scanned_script_count >= MAX_PROJECT_SCRIPTS:
                scan_limit_reached = True
                break
            scanned_script_count += 1
            try:
                if not path.is_file():
                    continue
                relative = path.relative_to(root)
                remaining_bytes = MAX_TOTAL_SOURCE_BYTES - total_source_bytes
                read_status, raw = _read_bounded_file(
                    path, min(MAX_FILE_BYTES, remaining_bytes)
                )
                if read_status == "oversized":
                    oversized.append(relative.as_posix())
                    continue
                if read_status == "total_limit":
                    scan_limit_reached = True
                    break
                total_source_bytes += len(raw)
                source = raw.decode("utf-8")
                digest = hashlib.sha256(raw).hexdigest()
                name = relative.as_posix()
                if digest in cached_analysis:
                    report = deepcopy(cached_analysis[digest])
                    cached_analysis.move_to_end(digest)
                    report["path"] = name
                else:
                    report = analyze_source(name, "Script file", source)
                    cached_analysis[digest] = deepcopy(report)
                    if len(cached_analysis) > MAX_ANALYSIS_CACHE_ENTRIES:
                        cached_analysis.popitem(last=False)
                # Keep the digest calculated from the exact bytes read from disk.
                report["sha256"] = digest

                files.append(name)
                hashes.setdefault(digest, []).append(name)
                analysis.append(report)
                omitted_findings += report["findings_truncated"]
                finding_counts.update(
                    finding["severity"] for finding in report["findings"]
                )
            except (OSError, ValueError, UnicodeError):
                unreadable.append(str(path))
        if scan_limit_reached:
            break

    files.sort()
    oversized.sort()
    unreadable.sort()
    analysis.sort(key=lambda report: report["path"])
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
        "analysis": analysis,
        "finding_counts": {
            "warning": finding_counts.get("warning", 0),
            "info": finding_counts.get("info", 0),
        },
        "truncated_finding_count": omitted_findings,
        "total_source_bytes": total_source_bytes,
        "scan_limit_reached": scan_limit_reached,
        "scan_limits": {
            "max_scripts": MAX_PROJECT_SCRIPTS,
            "max_total_source_bytes": MAX_TOTAL_SOURCE_BYTES,
            "max_file_bytes": MAX_FILE_BYTES,
        },
        "read_only": True,
    }


def main():
    parser = argparse.ArgumentParser(
        description="Scan a Roblox project for Luau files, duplicates, and static review hints (read-only)."
    )
    parser.add_argument("folder", help="Project folder to scan")
    args = parser.parse_args()
    try:
        result = scan_project(args.folder)
    except (OSError, ValueError) as exc:
        parser.error(str(exc))
    print(f"Project: {result['root']}")
    print(f"Luau scripts found: {result['script_count']}")
    print(f"Source bytes analysed: {result['total_source_bytes']}")
    if result["scan_limit_reached"]:
        print("Scan stopped at a safety limit. The project may contain more scripts.")
    print(
        "Static review hints: "
        f"{result['finding_counts']['warning']} warning(s), "
        f"{result['finding_counts']['info']} info hint(s)"
    )
    findings = [
        (report["path"], finding)
        for report in result["analysis"]
        for finding in report["findings"]
    ]
    print("Static review:")
    if not findings:
        print("  No automated review hints found.")
    for path, finding in findings[:MAX_CLI_FINDINGS]:
        print(
            f"  [{finding['severity'].upper()}] {path}:{finding['line']} "
            f"{finding['message']}"
        )
    omitted = max(0, len(findings) - MAX_CLI_FINDINGS) + result["truncated_finding_count"]
    if omitted:
        print(f"  {omitted} additional hint(s) not displayed.")
    print("Exact duplicate groups:")
    if not result["duplicate_groups"]:
        print("  None found")
    for group in result["duplicate_groups"]:
        print("  - " + " = ".join(group))
    if result["skipped_large_files"]:
        print(f"Skipped files over 1 MB: {len(result['skipped_large_files'])}")
    if result["unreadable_files"]:
        print(f"Unreadable files: {len(result['unreadable_files'])}")
    print("Analysis is heuristic only; no Luau code was executed and no project files were changed.")


if __name__ == "__main__":
    main()
