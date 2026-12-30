"""Read-only static hints for Python, JavaScript, and TypeScript source files.

This module never imports, executes, evaluates, or rewrites scanned source.
Its results are heuristic review hints, not proof of a security issue.
"""
import hashlib
import re

from bloxbot_analysis import MAX_FINDINGS_PER_SCRIPT


LANGUAGE_BY_EXTENSION = {
    ".py": "Python",
    ".js": "JavaScript",
    ".jsx": "JavaScript",
    ".mjs": "JavaScript",
    ".cjs": "JavaScript",
    ".ts": "TypeScript",
    ".tsx": "TypeScript",
}

RISK_ORDER = {"alto": 0, "medio": 1, "bajo": 2}

RULE_METADATA = {
    "dynamic-code": (
        "alto",
        "Ejecución de código dinámico",
        "Este archivo puede ejecutar instrucciones construidas durante la ejecución.",
        "Comprueba de dónde vienen esas instrucciones y si realmente necesitas ejecutarlas.",
    ),
    "network-request": (
        "medio",
        "Conexión a internet",
        "Este archivo puede solicitar datos o contenido a un servidor remoto.",
        "Revisa el destino, los datos enviados y el contenido que recibe.",
    ),
    "process-execution": (
        "medio",
        "Ejecución de comandos externos",
        "Este archivo puede iniciar comandos o programas fuera del propio código.",
        "Comprueba qué comando se ejecuta y quién controla sus argumentos.",
    ),
    "todo-marker": (
        "bajo",
        "Nota pendiente",
        "Este comentario contiene una tarea o recordatorio pendiente.",
        "Comprueba si la tarea sigue pendiente y quién debe resolverla.",
    ),
    "empty-script": (
        "bajo",
        "Archivo vacío",
        "Este archivo no contiene texto.",
        "Confirma que esté vacío intencionadamente.",
    ),
}


def _blank(chars, source, start, end):
    for position in range(start, end):
        if source[position] not in "\r\n":
            chars[position] = " "


def _mask_python(source):
    """Mask Python strings and comments while preserving offsets and lines."""
    code = list(source)
    comments = ["\n" if c == "\n" else "\r" if c == "\r" else " " for c in source]
    index = 0
    length = len(source)

    while index < length:
        if source[index] == "#":
            end = source.find("\n", index)
            end = length if end < 0 else end
            for position in range(index, end):
                if source[position] not in "\r\n":
                    code[position] = " "
                    comments[position] = source[position]
            index = end
            continue

        if source[index] in ("'", '"'):
            quote = source[index]
            delimiter = quote * 3 if source.startswith(quote * 3, index) else quote
            start = index
            index += len(delimiter)
            while index < length:
                if source.startswith(delimiter, index):
                    index += len(delimiter)
                    break
                if source[index] == "\\":
                    index += 2
                elif len(delimiter) == 1 and source[index] in "\r\n":
                    break
                else:
                    index += 1
            _blank(code, source, start, min(index, length))
            continue

        index += 1

    return "".join(code), "".join(comments)


def _mask_javascript(source):
    """Mask JavaScript/TypeScript comments and quoted/template strings."""
    code = list(source)
    comments = ["\n" if c == "\n" else "\r" if c == "\r" else " " for c in source]
    index = 0
    length = len(source)

    while index < length:
        if source[index] in ("'", '"', chr(96)):
            quote = source[index]
            start = index
            index += 1
            while index < length:
                if source[index] == "\\":
                    index += 2
                    continue
                if source[index] == quote:
                    index += 1
                    break
                # Only template literals span lines. A stray quote (for example
                # inside a regex) must not hide the rest of the file.
                if quote != chr(96) and source[index] in "\r\n":
                    break
                index += 1
            _blank(code, source, start, min(index, length))
            continue

        if source.startswith("//", index):
            start = index
            end = source.find("\n", index)
            end = length if end < 0 else end
            for position in range(start, end):
                if source[position] not in "\r\n":
                    code[position] = " "
                    comments[position] = source[position]
            index = end
            continue

        if source.startswith("/*", index):
            start = index
            close = source.find("*/", index + 2)
            end = length if close < 0 else close + 2
            for position in range(start, end):
                if source[position] not in "\r\n":
                    code[position] = " "
                    comments[position] = source[position]
            index = end
            continue

        index += 1

    return "".join(code), "".join(comments)


def analyze_multilang_source(path, source, language):
    """Analyze supported non-Luau source without executing or importing it."""
    if not isinstance(source, str):
        raise ValueError("Source must be text.")
    if language not in {"Python", "JavaScript", "TypeScript"}:
        raise ValueError("Unsupported source language.")

    if language == "Python":
        code_only, comments_only = _mask_python(source)
        dynamic_pattern = re.compile(r"\b(?:eval|exec)\s*\(")
        network_pattern = re.compile(
            r"\b(?:requests|httpx)\s*\.\s*(?:get|post|put|patch|delete|request)\s*\("
            r"|\burllib\s*\.\s*request\s*\.\s*urlopen\s*\("
        )
        process_pattern = re.compile(
            r"\bsubprocess\s*\.\s*(?:run|Popen|call|check_output)\s*\("
            r"|\bos\s*\.\s*(?:system|popen)\s*\("
        )
    else:
        code_only, comments_only = _mask_javascript(source)
        dynamic_pattern = re.compile(r"\beval\s*\(|\bnew\s+Function\s*\(")
        network_pattern = re.compile(
            r"\bfetch\s*\("
            r"|\baxios\s*\.\s*(?:get|post|put|patch|delete|request)\s*\("
            r"|\bhttps?\s*\.\s*(?:request|get)\s*\("
        )
        process_pattern = re.compile(
            r"\bchild_process\s*\.\s*(?:exec|execSync|spawn|spawnSync|fork)\s*\("
        )

    findings = []
    truncated = 0

    def add_finding(code, severity, line, message):
        nonlocal truncated
        if len(findings) >= MAX_FINDINGS_PER_SCRIPT:
            truncated += 1
            return
        level, title, explanation, review = RULE_METADATA[code]
        findings.append({
            "code": code,
            "severity": severity,
            "line": line,
            "message": message,
            "nivel": level,
            "titulo": title,
            "explicacion": explanation,
            "que_revisar": review,
        })

    if not source.strip():
        add_finding("empty-script", "info", 1, "Source file is empty.")

    for code, pattern, severity, message in (
        ("dynamic-code", dynamic_pattern, "warning",
         "Uses a dynamic code execution function."),
        ("network-request", network_pattern, "info",
         "Uses a network request function."),
        ("process-execution", process_pattern, "info",
         "Uses a function that can start an external process."),
    ):
        for match in pattern.finditer(code_only):
            line = code_only.count("\n", 0, match.start()) + 1
            add_finding(code, severity, line, message)

    for line_number, comment in enumerate(comments_only.splitlines(), start=1):
        if re.search(r"\b(TODO|FIXME|HACK)\b", comment, re.IGNORECASE):
            add_finding(
                "todo-marker", "info", line_number,
                "Contains a TODO/FIXME/HACK comment marker.",
            )

    has_dynamic = bool(dynamic_pattern.search(code_only))
    has_network = bool(network_pattern.search(code_only))
    if has_dynamic and has_network:
        for finding in findings:
            if finding["code"] in {"dynamic-code", "network-request"}:
                finding.update({
                    "nivel": "alto",
                    "titulo": "Código dinámico y conexión a internet",
                    "explicacion": (
                        "Este archivo combina peticiones de internet con ejecución de código dinámico."
                    ),
                    "que_revisar": (
                        "Verifica el servidor, el contenido recibido y por qué se ejecuta."
                    ),
                })

    findings.sort(key=lambda item: (
        RISK_ORDER.get(item["nivel"], 3), item["line"], item["code"]
    ))
    encoded = source.encode("utf-8")
    return {
        "path": path,
        "class_name": "Source file",
        "language": language,
        "line_count": len(source.splitlines()),
        "byte_count": len(encoded),
        "sha256": hashlib.sha256(encoded).hexdigest(),
        "findings": findings,
        "findings_truncated": truncated,
    }
