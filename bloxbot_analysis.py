"""Small offline heuristics for Roblox Luau scripts.

This module never executes code and never attempts to rewrite Luau.
Findings are review hints, not proof of a bug.
"""
import hashlib
import re
from bisect import bisect_right
from collections import Counter, OrderedDict
from copy import deepcopy

MAX_FINDINGS_PER_SCRIPT = 20
MAX_ANALYSIS_CACHE_ENTRIES = 128
LONG_BRACKET_OPEN = re.compile(r"\[(=*)\[")
BUSY_LOOP = re.compile(r"\bwhile\s+true\s+do\b")
BLOCK_KEYWORD = re.compile(r"\b(?:while|for|function|if|do|repeat|end|until)\b")
IF_EXPRESSION_PREFIX = re.compile(
    r"(?:[=({\[,+\-*/%^<>.]|\b(?:return|and|or|not))\s*$"
)
YIELD_CALL = re.compile(
    r"\btask\.wait\s*\(|(?<![\w.])wait\s*\(|:Wait\s*\(|\.Heartbeat:Wait\s*\("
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
        if source[index] in ("'", '"', "`"):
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
                if char in "\r\n" and quote != "`":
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


def _busy_loop_bodies(code_only):
    """Return body spans for while-true blocks using balanced Luau block keywords."""
    stack = []
    bodies = []
    for token in BLOCK_KEYWORD.finditer(code_only):
        keyword = token.group()
        if keyword in {"while", "for"}:
            match = BUSY_LOOP.match(code_only, token.start()) if keyword == "while" else None
            stack.append({
                "kind": keyword,
                "busy": match is not None,
                "body_start": None,
                "match": match,
                "awaiting_do": True,
            })
        elif keyword == "function":
            stack.append({"kind": keyword, "busy": False})
        elif keyword == "if":
            prefix = code_only[max(0, token.start() - 80):token.start()]
            if not IF_EXPRESSION_PREFIX.search(prefix):
                stack.append({"kind": keyword, "busy": False})
        elif keyword == "repeat":
            stack.append({"kind": "repeat", "busy": False})
        elif keyword == "do":
            if stack and stack[-1]["kind"] in {"while", "for"} and stack[-1]["awaiting_do"]:
                stack[-1]["awaiting_do"] = False
                stack[-1]["body_start"] = token.end()
            else:
                stack.append({"kind": "do", "busy": False})
        elif keyword == "end":
            if stack and stack[-1]["kind"] != "repeat":
                block = stack.pop()
                if block["busy"] and block["body_start"] is not None:
                    bodies.append((
                        block["match"].start(),
                        block["body_start"],
                        token.start(),
                    ))
        elif keyword == "until" and stack and stack[-1]["kind"] == "repeat":
            stack.pop()

    for block in stack:
        if block["busy"] and block["body_start"] is not None:
            bodies.append((block["match"].start(), block["body_start"], len(code_only)))
    return sorted(bodies)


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

    newline_offsets = [index for index, char in enumerate(code_only) if char == "\n"]
    for loop_start, body_start, body_end in _busy_loop_bodies(code_only):
        loop_line_number = bisect_right(newline_offsets, loop_start) + 1
        has_obvious_yield = YIELD_CALL.search(code_only, body_start, body_end)
        if not has_obvious_yield:
            add_finding({
                "code": "possible-busy-loop",
                "severity": "warning",
                "line": loop_line_number,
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
