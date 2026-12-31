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


RULE_METADATA = {
    "dynamic-code": ("alto", "Ejecución de código dinámico", "Este script puede ejecutar código creado durante la ejecución.", "Comprueba quién proporciona el código y si realmente necesitas esta función."),
    "require-asset": ("alto", "Carga un módulo externo", "Este script intenta cargar un módulo por número o ID de Roblox.", "Verifica el propietario, el contenido y el motivo de esa dependencia."),
    "network-request": ("medio", "Conexión a internet", "Este script puede traer datos o código desde internet.", "Revisa la dirección de destino y qué datos envía o recibe."),
    "insertservice-loadasset": ("medio", "Carga de un recurso externo", "Este script puede insertar un recurso publicado en Roblox.", "Comprueba el ID, el origen y el contenido del recurso."),
    "encoded-string": ("medio", "Texto posiblemente oculto", "Este script contiene texto construido u oculto mediante muchos códigos.", "Decodifica el texto con cuidado y revisa qué intenta representar."),
    "possible-busy-loop": ("medio", "Bucle que puede bloquear", "Este bucle podría consumir demasiados recursos si no espera.", "Comprueba que el bucle tenga una espera o condición de salida."),
    "legacy-wait": ("bajo", "Espera antigua", "Este script usa wait(), una forma antigua de esperar.", "Valora cambiarlo por task.wait() si corresponde."),
    "legacy-spawn": ("bajo", "Tarea antigua", "Este script usa spawn(), una forma antigua de iniciar tareas.", "Valora cambiarlo por task.spawn() si corresponde."),
    "legacy-delay": ("bajo", "Retraso antiguo", "Este script usa delay(), una forma antigua de programar tareas.", "Valora cambiarlo por task.delay() si corresponde."),
    "todo-marker": ("bajo", "Nota pendiente", "Este comentario contiene una tarea o recordatorio pendiente.", "Comprueba si la tarea sigue pendiente y quién debe resolverla."),
    "empty-script": ("bajo", "Script vacío", "Este script no contiene texto ejecutable.", "Confirma que esté vacío intencionadamente."),
}
RISK_ORDER = {"alto": 0, "medio": 1, "bajo": 2}


def _enrich_finding(finding):
    level, title, explanation, review = RULE_METADATA.get(
        finding["code"], ("bajo", finding["code"].replace("-", " ").title(),
                          finding.get("message", "Revisa este aviso."),
                          "Revisa manualmente este aviso.")
    )
    finding.update({"nivel": level, "titulo": title,
                    "explicacion": explanation, "que_revisar": review})


def _encoded_string_lines(source, comments_only):
    # API-name patterns stay masked in strings. This targeted exception counts
    # only dense encoded escapes in ordinary quoted literals, never comments.
    pattern = re.compile(r"""(["'])(?:\\.|(?!\1)[^\\])*?\1""")
    for match in pattern.finditer(source):
        if comments_only[match.start()] not in ("'", '"'):
            escapes = re.findall(r"\\x[0-9a-fA-F]{2}|\\[0-9]{3}", match.group(0), re.I)
            if len(escapes) >= 8:
                yield source.count("\n", 0, match.start()) + 1, len(escapes)


def _sort_findings(findings):
    return sorted(findings, key=lambda item: (
        RISK_ORDER.get(item.get("nivel", "bajo"), 3),
        item.get("line", 0), item.get("code", "")
    ))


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
        _enrich_finding(finding)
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

        if re.search(r"\bInsertService\s*[:.]\s*LoadAsset\s*\(", code_line, re.I):
            add_finding({"code": "insertservice-loadasset", "severity": "info",
                         "line": line_number, "message": "Uses InsertService:LoadAsset() to load a Roblox asset."})

        for char_call in re.finditer(r"\bstring\s*\.\s*char\s*\(([^()\n]*)\)", code_line, re.I):
            args = [part.strip() for part in char_call.group(1).split(",")]
            if len(args) >= 8 and all(re.fullmatch(r"\d+", part) for part in args):
                add_finding({"code": "encoded-string", "severity": "info",
                             "line": line_number, "message": "Uses string.char() with eight or more numeric values."})

    # High-risk require() of a numeric asset ID; local ModuleScripts stay
    # valid. Searched over the whole masked source so calls split across
    # lines are found too. String contents are blank in code_only, so the
    # rbxassetid:// form is checked against the original slice (offsets are
    # preserved by the masker); requires in strings/comments never match.
    for require_match in re.finditer(r"\brequire\s*\(\s*(?P<arg>[^()]*)\)", code_only, re.I):
        argument = require_match.group("arg").strip()
        original_segment = source[require_match.start():require_match.end()]
        asset_uri = re.match(
            r"""\brequire\s*\(\s*["']rbxassetid://\d+["']\s*\)""",
            original_segment, re.I,
        )
        if re.fullmatch(r"\d+", argument) or asset_uri:
            require_line = code_only.count("\n", 0, require_match.start()) + 1
            add_finding({"code": "require-asset", "severity": "warning",
                         "line": require_line, "message": "Uses require() with a numeric Roblox asset ID."})

    for string_line, escape_count in _encoded_string_lines(source, comments_only):
        add_finding({"code": "encoded-string", "severity": "info", "line": string_line,
                     "message": f"Contains a quoted string with {escape_count} encoded escapes."})

    for http_match in re.finditer(r"\b(?:HttpGet|HttpPost|RequestAsync)\s*\(", code_only, re.I):
        http_line = code_only.count("\n", 0, http_match.start()) + 1
        add_finding({"code": "network-request", "severity": "info", "line": http_line,
                     "message": "Uses an HTTP request method; review the remote destination."})

    # Alias indirection: ``local f = loadstring`` followed by ``f(code)``.
    loadstring_alias_calls = []
    alias_names = {
        match.group(1)
        for match in re.finditer(
            r"(?<![\w.])local\s+([A-Za-z_]\w*)\s*=\s*loadstring\b", code_only, re.I)
    }
    for alias in sorted(alias_names):
        if alias.lower() == "loadstring":
            continue
        for call in re.finditer(rf"(?<![\w.:]){re.escape(alias)}\s*\(", code_only, re.I):
            loadstring_alias_calls.append(call)
            alias_line = code_only.count("\n", 0, call.start()) + 1
            add_finding({"code": "dynamic-code", "severity": "warning",
                         "line": alias_line,
                         "message": "Uses a local alias of loadstring to execute dynamic code."})

    has_loadstring = bool(
        re.search(r"\bloadstring\s*\(", code_only, re.I) or loadstring_alias_calls
    )
    has_http = bool(re.search(r"\b(?:HttpGet|HttpPost|RequestAsync)\s*\(", code_only, re.I))
    if has_loadstring and has_http:
        for finding in findings:
            if finding["code"] in {"dynamic-code", "network-request"}:
                finding.update({"nivel": "alto", "titulo": "Descarga y ejecución de código",
                                "explicacion": "Este script podría bajar código de internet y ejecutarlo.",
                                "que_revisar": "Verifica el destino, el contenido descargado y por qué se ejecuta."})

    block_stack = []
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
                "has_yield": False,
            })
        elif event_match.group("yield"):
            # A yield only excuses loops enclosing it in the same function:
            # stop at the nearest enclosing function boundary so a wait()
            # inside a nested function definition cannot hide a busy loop.
            for block in reversed(block_stack):
                if block.get("keyword") == "function":
                    break
                if "loop_line" in block:
                    block["has_yield"] = True
        else:
            keyword = event_match.group("keyword")
            if keyword in {"function", "if", "do", "repeat"}:
                block_stack.append({"keyword": keyword})
            elif keyword == "until":
                if block_stack and block_stack[-1]["keyword"] == "repeat":
                    block_stack.pop()
            elif keyword == "end" and block_stack:
                block = block_stack.pop()
                if "loop_line" in block and not block["has_yield"]:
                    report_busy_loop(block["loop_line"])

    for block in block_stack:
        if "loop_line" in block and not block.get("has_yield", False):
            report_busy_loop(block["loop_line"])

    return {
        "path": path,
        "class_name": class_name,
        "line_count": len(lines),
        "byte_count": len(encoded),
        "sha256": hashlib.sha256(encoded).hexdigest(),
        "findings": _sort_findings(findings),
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
