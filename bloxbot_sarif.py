"""SARIF 2.1.0 export for BloxBot's static review findings.

Only finding metadata is exported. Script source, hashes, tokens, and place
metadata are deliberately not copied into the SARIF document.
"""
import hashlib
from pathlib import PureWindowsPath
from urllib.parse import quote


SARIF_SCHEMA = "https://json.schemastore.org/sarif-2.1.0.json"
RULE_DETAILS = {
    "dynamic-code": (
        "Dynamic code execution",
        "The script uses loadstring().",
        "Review dynamic code execution and its trust boundaries.",
    ),
    "legacy-wait": (
        "Legacy wait scheduling",
        "The script uses wait().",
        "Consider task.wait() for modern scheduling where appropriate.",
    ),
    "legacy-spawn": (
        "Legacy spawn scheduling",
        "The script uses spawn().",
        "Consider task.spawn() where appropriate.",
    ),
    "legacy-delay": (
        "Legacy delay scheduling",
        "The script uses delay().",
        "Consider task.delay() where appropriate.",
    ),
    "todo-marker": (
        "Unresolved comment marker",
        "The script contains a TODO, FIXME, or HACK comment marker.",
        "Review the comment and decide whether the work should be completed.",
    ),
    "empty-script": (
        "Empty script",
        "The script contains no non-whitespace source text.",
        "Confirm that the empty script is intentional.",
    ),
    "possible-busy-loop": (
        "Possible non-yielding infinite loop",
        "The script contains a while true loop without an obvious yield.",
        "Check whether the loop yields or can consume excessive CPU.",
    ),
    "require-asset": (
        "External module require",
        "The script uses require() with a numeric Roblox asset ID.",
        "Verify the owner, contents, and reason for this external dependency.",
    ),
    "network-request": (
        "Network request",
        "The script uses an HTTP request method; review the remote destination.",
        "Review the destination and what data it sends or receives.",
    ),
    "insertservice-loadasset": (
        "InsertService asset load",
        "The script uses InsertService:LoadAsset() to load a Roblox asset.",
        "Check the asset ID, its origin, and its contents.",
    ),
    "encoded-string": (
        "Encoded string",
        "The script contains potentially encoded text (dense escapes or many string.char values).",
        "Decode the text carefully and review what it represents.",
    ),
    "process-execution": (
        "External process execution",
        "The script uses a function that can start an external command or process.",
        "Check what command runs and who controls its arguments.",
    ),
}

# Highest-severity-first ordering for SARIF levels, so a rule's
# defaultConfiguration reflects the most severe finding seen for it.
_LEVEL_RANK = {"error": 0, "warning": 1, "note": 2}


def _positive_line(value):
    if isinstance(value, bool) or not isinstance(value, int) or value < 1:
        return 1
    return value


def _finding_fingerprint(rule_id, path, line, message):
    """Create a stable deduplication key without including source code."""
    identity = "\0".join((rule_id, path.replace("\\", "/"), str(line), message))
    return hashlib.sha256(identity.encode("utf-8")).hexdigest()


def prepare_sarif_export(report):
    """Convert a completed Studio scan to SARIF without copying private fields."""
    if not isinstance(report, dict) or report.get("ok") is not True:
        raise ValueError("A completed BloxBot Studio report is required.")

    scripts = report.get("scripts")
    if not isinstance(scripts, list):
        raise ValueError("Studio report scripts must be a list.")

    rules = {}
    results = []
    truncated_findings = 0
    for script in scripts:
        if not isinstance(script, dict):
            raise ValueError("Studio report contains an invalid script entry.")
        path = script.get("path")
        if not isinstance(path, str) or not path.strip():
            raise ValueError("Every analysed script must have a non-empty path.")
        findings = script.get("findings", [])
        if not isinstance(findings, list):
            raise ValueError("Script findings must be a list.")
        truncated = script.get("findings_truncated")
        if isinstance(truncated, int) and not isinstance(truncated, bool) and truncated > 0:
            truncated_findings += truncated

        # Studio paths are Explorer paths, not necessarily disk file paths.
        normalized_path = path.replace("\\", "/")
        artifact_uri = quote(normalized_path, safe="/:@-._~")
        class_name = script.get("class_name")
        for finding in findings:
            if not isinstance(finding, dict):
                raise ValueError("Studio report contains an invalid finding.")
            code = finding.get("code")
            if not isinstance(code, str) or not code.strip():
                raise ValueError("Every finding must have a rule code.")
            rule_id = code.strip()
            details = RULE_DETAILS.get(
                rule_id,
                (
                    rule_id.replace("-", " ").replace("_", " ").title(),
                    "BloxBot static review hint.",
                    "Review this finding manually; it is a heuristic, not proof of a defect.",
                ),
            )
            title = finding.get("titulo") if isinstance(finding.get("titulo"), str) else details[0]
            explanation = finding.get("explicacion") if isinstance(finding.get("explicacion"), str) else details[1]
            review = finding.get("que_revisar") if isinstance(finding.get("que_revisar"), str) else details[2]
            risk_level = finding.get("nivel")
            severity = finding.get("severity")
            level = {"alto": "error", "medio": "warning", "bajo": "note"}.get(
                risk_level, {
                    "error": "error", "warning": "warning", "info": "note",
                }.get(severity, "note")
            )
            if rule_id not in rules:
                sarif_level = level
                rules[rule_id] = {
                    "id": rule_id,
                    "name": title,
                    "shortDescription": {"text": explanation},
                    "fullDescription": {"text": review},
                    "defaultConfiguration": {"level": sarif_level},
                    "properties": {
                    "bloxbotHeuristic": True,
                    **({"nivel": risk_level} if isinstance(risk_level, str) else {}),
                    **({"titulo": title} if isinstance(title, str) else {}),
                    **({"explicacion": explanation} if isinstance(explanation, str) else {}),
                    **({"que_revisar": review} if isinstance(review, str) else {}),
                },
                }
            elif _LEVEL_RANK[level] < _LEVEL_RANK[
                rules[rule_id]["defaultConfiguration"]["level"]
            ]:
                # Same code at a higher risk level (e.g. loadstring + HTTP):
                # the rule default must not undersell the worst finding.
                rules[rule_id]["defaultConfiguration"]["level"] = level
                if isinstance(risk_level, str):
                    rules[rule_id]["properties"]["nivel"] = risk_level

            message = finding.get("message")
            if not isinstance(message, str) or not message.strip():
                message = details[2]

            line = _positive_line(finding.get("line"))
            physical_location = {
                "artifactLocation": {"uri": artifact_uri},
                "region": {"startLine": line},
            }
            result = {
                "ruleId": rule_id,
                "level": level,
                "message": {"text": message},
                "locations": [{"physicalLocation": physical_location}],
                "partialFingerprints": {
                    "bloxbot/findingFingerprint": _finding_fingerprint(
                        rule_id, normalized_path, line, message
                    )
                },
                "properties": {
                    "bloxbotHeuristic": True,
                    **({"nivel": risk_level} if isinstance(risk_level, str) else {}),
                    **({"titulo": title} if isinstance(title, str) else {}),
                    **({"explicacion": explanation} if isinstance(explanation, str) else {}),
                    **({"que_revisar": review} if isinstance(review, str) else {}),
                },
            }
            if isinstance(class_name, str) and class_name:
                result["properties"]["scriptClass"] = class_name
            language = script.get("language")
            if isinstance(language, str) and language:
                result["properties"]["language"] = language
            results.append(result)

    results.sort(key=lambda item: (
        {"error": 0, "warning": 1, "note": 2}.get(item.get("level"), 3),
        item["locations"][0]["physicalLocation"]["artifactLocation"]["uri"],
        item["locations"][0]["physicalLocation"]["region"]["startLine"],
    ))

    return {
        "$schema": SARIF_SCHEMA,
        "version": "2.1.0",
        "runs": [{
            "tool": {
                "driver": {
                    "name": "BloxBot",
                    "informationUri": "https://github.com/10743791-ai/bloxbot",
                    "rules": list(rules.values()),
                }
            },
            "results": results,
            "properties": {
                "analysisType": "heuristic-static-review",
                "sourceCodeIncluded": False,
                "locationsUseRobloxExplorerPaths": True,
                "truncatedFindingCount": truncated_findings,
            },
        }],
    }


def prepare_project_sarif_export(project_scan):
    """Export a local read-only project scan, using only relative file metadata."""
    if not isinstance(project_scan, dict) or project_scan.get("read_only") is not True:
        raise ValueError("A completed read-only BloxBot project scan is required.")

    analysis = project_scan.get("analysis")
    if not isinstance(analysis, list):
        raise ValueError("Project scan analysis must be a list.")

    scripts = []
    for item in analysis:
        if not isinstance(item, dict):
            raise ValueError("Project scan contains an invalid script entry.")
        path = item.get("path")
        if not isinstance(path, str) or not path.strip():
            raise ValueError("Every analysed local script must have a relative path.")
        normalized = path.replace("\\", "/")
        parts = normalized.split("/")
        windows_path = PureWindowsPath(normalized)
        if (
            "\x00" in normalized
            or normalized.startswith("/")
            or windows_path.drive
            or windows_path.is_absolute()
            or any(part in {"", ".", ".."} for part in parts)
        ):
            raise ValueError("SARIF export accepts only paths relative to the selected project folder.")
        findings = item.get("findings", [])
        if not isinstance(findings, list):
            raise ValueError("Project script findings must be a list.")
        scripts.append({
            "path": normalized,
            "class_name": item.get("class_name", "Script file"),
            "language": item.get("language"),
            "findings": findings,
            "findings_truncated": item.get("findings_truncated", 0),
        })

    sarif = prepare_sarif_export({"ok": True, "scripts": scripts})
    run_properties = sarif["runs"][0]["properties"]
    run_properties["analysisScope"] = "local-project-folder"
    run_properties["locationsUseRobloxExplorerPaths"] = False
    run_properties["locationsUseLocalProjectPaths"] = True
    return sarif
