"""Read-only inventory for Luau, Python, JavaScript, and TypeScript source files.

Usage: py -3 bloxbot_scan.py "C:\\path\\to\\your\\project"
No files are created, changed, or deleted. Heuristic findings are review hints,
not proof of a defect or full language syntax validation.
"""
import argparse
import hashlib
import os
from collections import Counter
from pathlib import Path

from bloxbot_analysis import analyze_source
from bloxbot_multilang import LANGUAGE_BY_EXTENSION, analyze_multilang_source

LUA_EXTENSIONS = {".lua", ".luau"}
EXTENSIONS = LUA_EXTENSIONS | set(LANGUAGE_BY_EXTENSION)
SKIP_DIRS = {".git", ".svn", "node_modules", "__pycache__"}
MAX_FILE_BYTES = 1_000_000
MAX_PROJECT_SCRIPTS = 5_000
MAX_TOTAL_SOURCE_BYTES = 50 * 1024 * 1024
MAX_CLI_FINDINGS = 50


def scan_project(root):
    root = Path(root).expanduser().resolve(strict=True)
    if not root.is_dir():
        raise ValueError("The selected path is not a folder.")

    files = []
    oversized = []
    unreadable = []
    hashes = {}
    analysis = []
    finding_counts = Counter()
    language_counts = Counter()
    omitted_findings = 0
    total_source_bytes = 0
    scan_limit_reached = False

    def record_walk_error(error):
        filename = getattr(error, "filename", None)
        if filename:
            try:
                filename = Path(filename).relative_to(root).as_posix()
            except ValueError:
                filename = Path(filename).name
        unreadable.append(str(filename or error))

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
            name = path.relative_to(root).as_posix()
            if len(files) >= MAX_PROJECT_SCRIPTS:
                scan_limit_reached = True
                break
            try:
                if not path.is_file():
                    continue
                if path.stat().st_size > MAX_FILE_BYTES:
                    oversized.append(name)
                    continue

                # Bound the actual read as well as checking stat size: a file
                # can grow after stat() and must never cause an unbounded read.
                with path.open("rb") as handle:
                    raw = handle.read(MAX_FILE_BYTES + 1)
                if len(raw) > MAX_FILE_BYTES:
                    oversized.append(name)
                    continue
                if total_source_bytes + len(raw) > MAX_TOTAL_SOURCE_BYTES:
                    scan_limit_reached = True
                    break
                total_source_bytes += len(raw)
                source = raw.decode("utf-8")
                digest = hashlib.sha256(raw).hexdigest()
                extension = path.suffix.lower()
                if extension in LUA_EXTENSIONS:
                    language = "Luau"
                    report = analyze_source(name, "Script file", source)
                else:
                    language = LANGUAGE_BY_EXTENSION[extension]
                    report = analyze_multilang_source(name, source, language)
                report["language"] = language
                # Keep the digest calculated from the exact bytes read from disk.
                report["sha256"] = digest

                files.append(name)
                language_counts[language] += 1
                hashes.setdefault(digest, []).append(name)
                analysis.append(report)
                omitted_findings += report["findings_truncated"]
                finding_counts.update(
                    finding["severity"] for finding in report["findings"]
                )
            except (OSError, ValueError, UnicodeError):
                unreadable.append(name)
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
        "language_counts": dict(sorted(language_counts.items())),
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
        description="Scan a project for supported source files, duplicates, and static review hints (read-only)."
    )
    parser.add_argument("folder", help="Project folder to scan")
    args = parser.parse_args()
    try:
        result = scan_project(args.folder)
    except (OSError, ValueError) as exc:
        parser.error(str(exc))
    print(f"Project: {result['root']}")
    print(f"Source files found: {result['script_count']}")
    print(f"Source bytes analysed: {result['total_source_bytes']}")
    print("Languages: " + ", ".join(
        f"{language} ({count})"
        for language, count in result["language_counts"].items()
    ))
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
    risk_order = {"alto": 0, "medio": 1, "bajo": 2}
    findings.sort(key=lambda item: (
        risk_order.get(item[1].get("nivel", "bajo"), 3),
        item[0], item[1].get("line", 0),
    ))
    print("Static review:")
    if not findings:
        print("  No automated review hints found.")
    for path, finding in findings[:MAX_CLI_FINDINGS]:
        print(
            f"  [{finding.get('nivel', 'bajo').upper()}] "
            f"{finding.get('titulo', finding['code'])} — "
            f"{path}:{finding['line']}"
        )
        print(f"      {finding.get('explicacion', finding['message'])}")
        print(f"      Qué revisar: {finding.get('que_revisar', 'Revisa manualmente el aviso.')}")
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
    print("Analysis is heuristic only; no source code was executed and no project files were changed.")


if __name__ == "__main__":
    main()
