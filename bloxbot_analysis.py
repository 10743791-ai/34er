"""Small offline heuristics for Roblox Luau scripts.

This module never executes code and never attempts to rewrite Luau.
Findings are review hints, not proof of a bug.
"""
import hashlib
import re
from copy import deepcopy
from collections import Counter, OrderedDict

MAX_FINDINGS_PER_SCRIPT = 20
MAX_ANALYSIS_CACHE_ENTRIES = 128
LONG_BRACKET_OPEN = re.compile(r"\[(=*)\[")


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
)


def _mask_region(chars, source, start, end):
    """Replace non-newline characters in a region, preserving offsets and lines."""
    for index in range(start, end):
        if source[index] not in "\r\n":
            chars[index] = " "


def _mask_non_code(source):
    """Return (code_only, comments_only), preserving source length and newlines.

    Handles quoted strings, escaped quotes, Lua long-bracket strings, line
    comments, and long-bracket comments with any number of equals signs.
    The scanner is deliberately lexical and conservative, not a full parser.
    """
    code_chars = list(source)
    comment_chars = ["\n" if char == "\n" else "\r" if char == "\r" else " "
                     for char in source]
    length = len(source)
    index = 0

    while index < length:
        # Quoted string: contents must not be treated as executable source.
        if source[index] in ("'", '"'):
            quote = source[index]
            start = index
            index += 1
            while index < length:
                char = source[index]
                if char == "\\":
                    index += 2
                    continue
                if char == quote:
                    index += 1
                    break
                index += 1
            _mask_region(code_chars, source, start, min(index, length))
            continue

        # Line or long-bracket comment.
        if source.startswith("--", index):
            start = index
            long_open = LONG_BRACKET_OPEN.match(source, index + 2)
            if long_open:
                close_token = "]" + long_open.group(1) + "]"
                close_start = source.find(close_token, long_open.end())
                end = length if close_start < 0 else close_start + len(close_token)
            else:
                newline = source.find("\n", index)
                end = length if newline < 0 else newline
            _mask_region(code_chars, source, start, end)
            for position in range(start, end):
                if source[position] not in "\r\n":
                    comment_chars[position] = source[position]
            index = end
            continue

        # Lua long-bracket string (e.g. [[...]] or [=[...]=]).
        if source[index] == "[":
            long_open = LONG_BRACKET_OPEN.match(source, index)
            if long_open:
                close_token = "]" + long_open.group(1) + "]"
                close_start = source.find(close_token, long_open.end())
                end = length if close_start < 0 else close_start + len(close_token)
                _mask_region(code_chars, source, index, end)
                index = end
                continue

        index += 1

    return "".join(code_chars), "".join(comment_chars)


def analyze_source(path, class_name, source):
    if not isinstance(source, str):
        raise ValueError("Source must be text.")
    encoded = source.encode("utf-8")
    findings = []
    findings_truncated = 0
    lines = source.splitlines()
    code_only, comments_only = _mask_non_code(source)
    code_lines = code_only.splitlines()
    comment_lines = comments_only.splitlines()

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

    for line_number, code_line in enumerate(code_lines, start=1):
        comment_line = comment_lines[line_number - 1] if line_number <= len(comment_lines) else ""
        for code, severity, pattern, message in RULES:
            if pattern.search(code_line):
                add_finding({
                    "code": code,
                    "severity": severity,
                    "line": line_number,
                    "message": message,
                })
        if re.search(r"\b(TODO|FIXME|HACK)\b", comment_line, re.IGNORECASE):
            add_finding({
                "code": "todo-marker",
                "severity": "info",
                "line": line_number,
                "message": "Contains a TODO/FIXME/HACK marker that may need attention.",
            })

    for loop_match in re.finditer(r"\bwhile\s+true\s+do\b", code_only):
        loop_line_index = code_only.count("\n", 0, loop_match.start())
        if loop_line_index >= len(code_lines):
            continue
        loop_line = code_lines[loop_line_index]
        loop_indent = len(loop_line) - len(loop_line.lstrip(" \t"))
        body_lines = []

        inline_text = code_only[loop_match.end():].split("\n", 1)[0]
        inline_end = re.search(r"\bend\b", inline_text)
        if inline_end:
            inline_text = inline_text[:inline_end.start()]
        if inline_text.strip():
            body_lines.append(inline_text)

        for body_line in code_lines[loop_line_index + 1:]:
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
    cached_reports = OrderedDict()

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

        digest = hashlib.sha256(source.encode("utf-8")).hexdigest()
        if digest in cached_reports:
            report = deepcopy(cached_reports[digest])
            cached_reports.move_to_end(digest)
            report["path"] = path
            report["class_name"] = class_name
        else:
            report = analyze_source(path, class_name, source)
            cached_reports[digest] = deepcopy(report)
            if len(cached_reports) > MAX_ANALYSIS_CACHE_ENTRIES:
                cached_reports.popitem(last=False)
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
