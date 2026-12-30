"""Small offline heuristics for Roblox Luau scripts.

This module never executes code and never attempts to rewrite Luau.
Findings are review hints, not proof of a bug.
"""
import hashlib
import re
from collections import Counter

MAX_FINDINGS_PER_SCRIPT = 20
LONG_BRACKET_OPEN = re.compile(r"\[(=*)\[")
BLOCK_EVENT_PATTERN = re.compile(
    r"(?P<loop>\bwhile\s+true\s+do\b)"
    r"|(?P<keyword>\bfunction\b|\bif\b|\bdo\b|\brepeat\b|\bend\b|\buntil\b)"
    r"|(?P<yield>\btask\.wait\s*\(|(?<![\w.:])wait\s*\(|:Wait\s*\()"
)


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
        re.compile(r"(?<![\w.:])wait\s*\("),
        "Uses wait(); consider task.wait() for modern scheduling.",
    ),
    (
        "legacy-spawn",
        "info",
        re.compile(r"(?<![\w.:])spawn\s*\("),
        "Uses spawn(); consider task.spawn() where appropriate.",
    ),
    (
        "legacy-delay",
        "info",
        re.compile(r"(?<![\w.:])delay\s*\("),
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
                    if source.startswith("\r\n", index + 1):
                        index += 3
                    else:
                        index += 2
                    continue
                if char == quote:
                    index += 1
                    break
                if char in "\r\n":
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

    block_stack = []
    yield_count = 0
    current_line = 1
    previous_position = 0

    def report_busy_loop(loop_line):
        add_finding({
            "code": "possible-busy-loop",
            "severity": "warning",
            "line": loop_line,
            "message": "Infinite loop has no obvious yield; review to avoid freezing or high CPU use.",
        })

    for event_match in BLOCK_EVENT_PATTERN.finditer(code_only):
        current_line += code_only.count("\n", previous_position, event_match.start())
        event_line = current_line
        current_line += code_only.count("\n", event_match.start(), event_match.end())
        previous_position = event_match.end()

        if event_match.group("loop"):
            block_stack.append({
                "keyword": "do",
                "loop_line": event_line,
                "yield_count": yield_count,
            })
        elif event_match.group("yield"):
            yield_count += 1
        else:
            keyword = event_match.group("keyword")
            if keyword in {"function", "if", "do", "repeat"}:
                block_stack.append({"keyword": keyword})
            elif keyword == "until":
                if block_stack and block_stack[-1]["keyword"] == "repeat":
                    block_stack.pop()
            elif keyword == "end" and block_stack:
                block = block_stack.pop()
                if (
                    "loop_line" in block
                    and block["yield_count"] == yield_count
                ):
                    report_busy_loop(block["loop_line"])

    for block in block_stack:
        if (
            "loop_line" in block
            and block["yield_count"] == yield_count
        ):
            report_busy_loop(block["loop_line"])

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
    source_records = []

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

        source_records.append(record)
        report = analyze_source(path, class_name, source)
        reports.append(report)
        hashes.setdefault(report["sha256"], []).append(path)

    possible_unreferenced_modules = []
    for record in source_records:
        if record.get("class_name") != "ModuleScript":
            continue
        path = record["path"]
        name = path.rsplit(".", 1)[-1]
        if name and not any(
            other["path"] != path and name in other.get("source", "")
            for other in source_records
        ):
            possible_unreferenced_modules.append(path)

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
        "possible_unreferenced_modules": sorted(possible_unreferenced_modules),
        "finding_counts": {
            "warning": counts.get("warning", 0),
            "info": counts.get("info", 0),
        },
    }
