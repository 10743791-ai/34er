"""Small offline heuristics for Roblox Luau scripts.

This module never executes code and never attempts to parse or rewrite Luau.
Findings are review hints, not proof of a bug.
"""
import hashlib
import re
from collections import Counter

MAX_FINDINGS_PER_SCRIPT = 20


RULES = (
    (
        "dynamic-code",
        "warning",
        re.compile(r"\bloadstring\s*\("),
        "Uses loadstring; review dynamic code execution and trust boundaries.",
    ),
    (
        "legacy-wait",
        "info",
        re.compile(r"(?<![\w.])wait\s*\("),
        "Uses wait(); consider task.wait() for modern scheduling.",
    ),
    (
        "legacy-spawn",
        "info",
        re.compile(r"(?<![\w.])spawn\s*\("),
        "Uses spawn(); consider task.spawn() where appropriate.",
    ),
    (
        "legacy-delay",
        "info",
        re.compile(r"(?<![\w.])delay\s*\("),
        "Uses delay(); consider task.delay() where appropriate.",
    ),
    (
        "todo-marker",
        "info",
        re.compile(r"\b(TODO|FIXME|HACK)\b", re.IGNORECASE),
        "Contains a TODO/FIXME/HACK marker that may need attention.",
    ),
)


def analyze_source(path, class_name, source):
    if not isinstance(source, str):
        raise ValueError("Source must be text.")
    encoded = source.encode("utf-8")
    findings = []
    findings_truncated = 0
    lines = source.splitlines()

    def add_finding(finding):
        nonlocal findings_truncated
        if len(findings) < MAX_FINDINGS_PER_SCRIPT:
            findings.append(finding)
        else:
            findings_truncated += 1

    if not source.strip():
        add_finding({
            "code": "empty-script",
            "severity": "info",
            "line": 1,
            "message": "Script is empty.",
        })

    for line_number, line in enumerate(lines, start=1):
        for code, severity, pattern, message in RULES:
            if pattern.search(line):
                add_finding({
                    "code": code,
                    "severity": severity,
                    "line": line_number,
                    "message": message,
                })

    loop_match = re.search(r"\bwhile\s+true\s+do\b", source)
    if loop_match:
        loop_line_index = source.count("\n", 0, loop_match.start())
        loop_line = lines[loop_line_index]
        loop_indent = len(loop_line) - len(loop_line.lstrip(" \t"))
        body_lines = []
        for body_line in lines[loop_line_index + 1:]:
            end_match = re.match(r"^([ \t]*)end\b", body_line)
            if end_match:
                end_indent = len(end_match.group(1))
                if end_indent <= loop_indent:
                    break
            body_lines.append(body_line)

        loop_body = "\n".join(body_lines)
        has_obvious_yield = re.search(
            r"\btask\.wait\s*\(|(?<![\w.])wait\s*\(|:Wait\s*\(|\.Heartbeat:Wait\s*\(",
            loop_body,
        )
        if not has_obvious_yield:
            add_finding({
                "code": "possible-busy-loop",
                "severity": "warning",
                "line": loop_line_index + 1,
                "message": "Infinite loop has no obvious yield; review to avoid freezing or high CPU use.",
            })

    return {
        "path": path,
        "class_name": class_name,
        "line_count": len(lines),
        "byte_count": len(encoded),
        "sha256": hashlib.sha256(encoded).hexdigest(),
        "findings": findings,
        "findings_truncated": findings_truncated,
    }


def analyze_scripts(records):
    """Analyze source-bearing script records and report exact duplicate sources."""
    reports = []
    skipped = []
    hashes = {}

    for record in records:
        path = record["path"]
        class_name = record.get("class_name", "LuaSourceContainer")
        source = record.get("source")
        if source is None:
            skipped.append({
                "path": path,
                "class_name": class_name,
                "reason": record.get("skip_reason", "source_unavailable"),
            })
            continue

        report = analyze_source(path, class_name, source)
        reports.append(report)
        hashes.setdefault(report["sha256"], []).append(path)

    duplicate_groups = sorted(
        (sorted(paths) for paths in hashes.values() if len(paths) > 1),
        key=lambda group: group[0],
    )
    counts = Counter(
        finding["severity"]
        for report in reports
        for finding in report["findings"]
    )
    return {
        "scripts": reports,
        "truncated_finding_count": sum(report["findings_truncated"] for report in reports),
        "skipped_scripts": skipped,
        "duplicate_script_groups": duplicate_groups,
        "finding_counts": {
            "warning": counts.get("warning", 0),
            "info": counts.get("info", 0),
        },
    }
