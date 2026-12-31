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
    """Mask Python strings/comments while preserving offsets and lines.

    String literal text is blanked, but f-string substitution expressions
    (``{...}``) are real code, so they stay visible to the pattern rules.
    """
    code = list(source)
    comments = ["\n" if c == "\n" else "\r" if c == "\r" else " " for c in source]
    length = len(source)

    def scan_comment(index):
        end = source.find("\n", index)
        end = length if end < 0 else end
        for position in range(index, end):
            if source[position] not in "\r\n":
                code[position] = " "
                comments[position] = source[position]
        return end

    def scan_string(index, is_fstring):
        quote = source[index]
        triple = source.startswith(quote * 3, index)
        delimiter = quote * 3 if triple else quote
        segment_start = index
        index += len(delimiter)
        while index < length:
            if is_fstring and source[index] == "{":
                if source.startswith("{{", index):
                    index += 2
                    continue
                _blank(code, source, segment_start, index + 1)
                index += 1
                index = scan_code(index, in_expression=True)
                if index < length and source[index] == "}":
                    _blank(code, source, index, index + 1)
                    index += 1
                segment_start = index
                continue
            if is_fstring and source.startswith("}}", index):
                index += 2
                continue
            if source.startswith(delimiter, index):
                index += len(delimiter)
                _blank(code, source, segment_start, index)
                return index
            if source[index] == "\\":
                index += 2
                continue
            if not triple and source[index] in "\r\n":
                _blank(code, source, segment_start, index)
                return index
            index += 1
        _blank(code, source, segment_start, min(index, length))
        return min(index, length)

    def scan_string_at(index):
        # An f-string prefix (f, rf, fr, ...) immediately precedes the quote.
        prefix = ""
        cursor = index - 1
        while cursor >= 0 and source[cursor] in "fFrRbBuU":
            prefix = source[cursor] + prefix
            cursor -= 1
            if cursor < 0 or not (source[cursor].isalnum() or source[cursor] == "_"):
                break
        return scan_string(index, "f" in prefix.lower())

    def scan_code(index, in_expression=False):
        depth = 0
        while index < length:
            char = source[index]
            if in_expression and char == "{":
                depth += 1
                index += 1
                continue
            if in_expression and char == "}":
                if depth == 0:
                    return index
                depth -= 1
                index += 1
                continue
            if char == "#":
                index = scan_comment(index)
                continue
            if char in ("'", '"'):
                index = scan_string_at(index)
                continue
            index += 1
        return index

    scan_code(0)
    return "".join(code), "".join(comments)


_REGEX_ALLOWED_KEYWORDS = {
    "return", "typeof", "instanceof", "in", "new", "delete", "void",
    "yield", "await", "case", "do", "else",
}


def _mask_javascript(source):
    """Mask JS/TS comments and strings while preserving offsets and lines.

    Template-literal substitutions (``${...}``) are real code, so they stay
    visible. Regex literals are blanked too, which requires telling them
    apart from division by looking at the previous significant token.
    """
    code = list(source)
    comments = ["\n" if c == "\n" else "\r" if c == "\r" else " " for c in source]
    length = len(source)

    def blank_comment(start, end, copy_to_comments=True):
        for position in range(start, end):
            if source[position] not in "\r\n":
                code[position] = " "
                if copy_to_comments:
                    comments[position] = source[position]

    def scan_line_comment(index):
        end = source.find("\n", index)
        end = length if end < 0 else end
        blank_comment(index, end)
        return end

    def scan_block_comment(index):
        close = source.find("*/", index + 2)
        end = length if close < 0 else close + 2
        blank_comment(index, end)
        return end

    def scan_quoted(index):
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
            if char in "\r\n":
                break
            index += 1
        _blank(code, source, start, min(index, length))
        return min(index, length)

    def scan_regex(index):
        start = index
        index += 1
        in_class = False
        while index < length:
            char = source[index]
            if char == "\\":
                index += 2
                continue
            if char in "\r\n":
                break
            if char == "[":
                in_class = True
            elif char == "]":
                in_class = False
            elif char == "/" and not in_class:
                index += 1
                break
            index += 1
        while index < length and source[index].isalpha():
            index += 1
        _blank(code, source, start, min(index, length))
        return min(index, length)

    def scan_template(index):
        segment_start = index
        index += 1
        while index < length:
            char = source[index]
            if char == "\\":
                index += 2
                continue
            if char == "`":
                index += 1
                _blank(code, source, segment_start, index)
                return index
            if source.startswith("${", index):
                _blank(code, source, segment_start, index + 2)
                index += 2
                index = scan_code(index, in_substitution=True)
                if index < length and source[index] == "}":
                    _blank(code, source, index, index + 1)
                    index += 1
                segment_start = index
                continue
            index += 1
        _blank(code, source, segment_start, min(index, length))
        return min(index, length)

    def scan_code(index, in_substitution=False):
        depth = 0
        last = "operator"  # At an expression start a "/" opens a regex.
        while index < length:
            char = source[index]
            if in_substitution and char == "{":
                depth += 1
                last = "operator"
                index += 1
                continue
            if in_substitution and char == "}":
                if depth == 0:
                    return index
                depth -= 1
                last = "operand"
                index += 1
                continue
            if char in " \t\r\n\v\f":
                index += 1
                continue
            if source.startswith("//", index):
                index = scan_line_comment(index)
                continue
            if source.startswith("/*", index):
                index = scan_block_comment(index)
                continue
            if char in ("'", '"'):
                index = scan_quoted(index)
                last = "operand"
                continue
            if char == chr(96):
                index = scan_template(index)
                last = "operand"
                continue
            if char == "/" and last == "operator":
                index = scan_regex(index)
                last = "operand"
                continue
            if char.isalpha() or char in "_$":
                end = index + 1
                while end < length and (source[end].isalnum() or source[end] in "_$"):
                    end += 1
                word = source[index:end]
                last = "operator" if word in _REGEX_ALLOWED_KEYWORDS else "operand"
                index = end
                continue
            if char.isdigit():
                end = index + 1
                while end < length and (source[end].isalnum() or source[end] in "._"):
                    end += 1
                last = "operand"
                index = end
                continue
            if char in ")]}":
                last = "operand"
            else:
                # Operators, punctuation, division "/" and member-access "."
                # all leave the scanner expecting an operand next.
                last = "operator"
            index += 1
        return index

    scan_code(0)
    return "".join(code), "".join(comments)


def _python_import_aliases(code_only):
    """Map local names to imported modules/names in masked Python code.

    Returns (module_aliases, from_imports): ``import subprocess as sp`` maps
    ``sp -> subprocess``; ``from subprocess import run as r`` maps
    ``r -> (subprocess, run)``.
    """
    module_aliases = {}
    from_imports = {}
    for raw_line in code_only.splitlines():
        for line in raw_line.split(";"):
            match = re.match(r"\s*import\s+(.+)$", line)
            if match:
                for entry in match.group(1).split(","):
                    entry = entry.strip()
                    parts = re.split(r"\s+as\s+", entry)
                    module = parts[0].strip()
                    if not re.fullmatch(r"[\w.]+", module):
                        continue
                    alias = parts[1].strip() if len(parts) > 1 else module.split(".")[0]
                    if re.fullmatch(r"[A-Za-z_]\w*", alias):
                        module_aliases[alias] = module
                continue
            match = re.match(r"\s*from\s+([\w.]+)\s+import\s+(.+)$", line)
            if match:
                module = match.group(1)
                for entry in match.group(2).strip("()").split(","):
                    entry = entry.strip()
                    parts = re.split(r"\s+as\s+", entry)
                    original = parts[0].strip()
                    alias = parts[1].strip() if len(parts) > 1 else original
                    if re.fullmatch(r"[A-Za-z_]\w*", original) and re.fullmatch(r"[A-Za-z_]\w*", alias):
                        from_imports[alias] = (module, original)
    return module_aliases, from_imports


def _javascript_child_process_names(code_only):
    """Local names bound to child_process functions in masked JS/TS code.

    String contents (module names) are masked, so this recognizes the
    destructuring/import shapes themselves:
    ``const { exec } = require(...)`` and ``import { exec as run } from ...``.
    """
    dangerous = {"exec", "execSync", "spawn", "spawnSync", "fork"}
    names = set()
    shapes = (
        r"\{\s*([^{}]+)\}\s*=\s*require\s*\(",
        r"\bimport\s*(?:type\s*)?\{([^{}]+)\}\s*from\b",
    )
    for shape in shapes:
        for match in re.finditer(shape, code_only):
            for entry in match.group(1).split(","):
                entry = entry.strip()
                if not entry:
                    continue
                if ":" in entry:  # {exec: local}
                    original, local = (part.strip() for part in entry.split(":", 1))
                elif " as " in entry:  # {exec as local}
                    original, local = (part.strip() for part in entry.split(" as ", 1))
                else:
                    original = local = entry
                if original in dangerous and re.fullmatch(r"[A-Za-z_$][\w$]*", local):
                    names.add(local)
    return names


def _names_pattern(names):
    if not names:
        return None
    return r"\b(?:" + "|".join(re.escape(name) for name in sorted(names)) + r")\s*\("


def analyze_multilang_source(path, source, language):
    """Analyze supported non-Luau source without executing or importing it."""
    if not isinstance(source, str):
        raise ValueError("Source must be text.")
    if language not in {"Python", "JavaScript", "TypeScript"}:
        raise ValueError("Unsupported source language.")

    def _compile(*parts):
        combined = "|".join(f"(?:{part})" for part in parts if part)
        return re.compile(combined) if combined else re.compile(r"(?!)")

    if language == "Python":
        code_only, comments_only = _mask_python(source)
        module_aliases, from_imports = _python_import_aliases(code_only)

        def module_pattern(modules, methods):
            alternates = [
                rf"\b{re.escape(alias)}\s*\.\s*(?:{methods})\s*\("
                for alias, module in module_aliases.items()
                if module.split(".")[0] in modules or module in modules
            ]
            return "|".join(alternates) or None

        dynamic_names = {
            alias for alias, (module, original) in from_imports.items()
            if module in {"builtins", "__builtin__"} and original in {"eval", "exec"}
        }
        network_names = {
            alias for alias, (module, original) in from_imports.items()
            if module.split(".")[0] in {"requests", "httpx"} and alias != original
        }
        # A from-import in this same file makes the bare name a strong hint
        # even without a rename (``from subprocess import run``); that is
        # only trusted for distinctive subprocess/os entry points, not for
        # generic HTTP verbs like ``get`` handled above.
        process_names = {
            alias for alias, (module, original) in from_imports.items()
            if (
                (module.split(".")[0] == "subprocess"
                 and original in {"run", "Popen", "call", "check_output", "check_call"})
                or (module.split(".")[0] == "os"
                    and original in {"system", "popen"})
            )
        }
        dynamic_pattern = _compile(
            r"\b(?:eval|exec)\s*\(",
            r"\b__import__\s*\(",
            r"\bimportlib\s*\.\s*import_module\s*\(",
            module_pattern({"importlib"}, "import_module"),
            _names_pattern(dynamic_names),
        )
        network_pattern = _compile(
            r"\b(?:requests|httpx)\s*\.\s*(?:get|post|put|patch|delete|request|head|options)\s*\(",
            r"\burllib\s*\.\s*request\s*\.\s*urlopen\s*\(",
            module_pattern({"requests", "httpx"}, "get|post|put|patch|delete|request|head|options"),
            module_pattern({"urllib.request"}, "urlopen"),
            _names_pattern(network_names),
        )
        process_pattern = _compile(
            r"\bsubprocess\s*\.\s*(?:run|Popen|call|check_output|check_call)\s*\(",
            r"\bos\s*\.\s*(?:system|popen)\s*\(",
            module_pattern({"subprocess"}, "run|Popen|call|check_output|check_call"),
            module_pattern({"os"}, "system|popen"),
            _names_pattern(process_names),
        )
    else:
        code_only, comments_only = _mask_javascript(source)
        dynamic_pattern = re.compile(r"\beval\s*\(|\bnew\s+Function\s*\(")
        network_pattern = re.compile(
            r"\bfetch\s*\("
            r"|\baxios\s*\.\s*(?:get|post|put|patch|delete|request)\s*\("
            r"|\bhttps?\s*\.\s*(?:request|get)\s*\("
        )
        process_pattern = _compile(
            r"\bchild_process\s*\.\s*(?:exec|execSync|spawn|spawnSync|fork)\s*\(",
            _names_pattern(_javascript_child_process_names(code_only)),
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
