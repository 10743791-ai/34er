"""Privacy-safe export helpers for BloxBot reports."""

SENSITIVE_KEYS = {"source", "script_source", "raw_source", "token"}


def _remove_sensitive_fields(value):
    if isinstance(value, dict):
        return {
            key: _remove_sensitive_fields(item)
            for key, item in value.items()
            if isinstance(key, str) and key.lower() not in SENSITIVE_KEYS
        }
    if isinstance(value, list):
        return [_remove_sensitive_fields(item) for item in value]
    if value is None or isinstance(value, (str, int, float, bool)):
        return value
    raise ValueError("Report contains an unsupported data type.")


def prepare_report_export(report):
    """Validate and sanitize a completed report before a user-requested export."""
    if not isinstance(report, dict) or report.get("ok") is not True:
        raise ValueError("A completed BloxBot report is required.")

    cleaned = _remove_sensitive_fields(report)
    cleaned["export_format"] = "bloxbot-studio-report-v1"
    return cleaned
