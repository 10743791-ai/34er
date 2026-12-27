"""Pure formatting helpers for the BloxBot Tkinter interface."""


def format_project_scan(result):
    """Build a readable, non-mutating text report for a local project scan."""
    finding_counts = result.get("finding_counts", {})
    lines = [
        "PROJECT SCAN",
        "=" * 50,
        f"Folder: {result['root']}",
        f"Luau scripts found: {result['script_count']}",
        f"Review warnings: {finding_counts.get('warning', 0)}",
        f"Informational hints: {finding_counts.get('info', 0)}",
        "",
        "SCRIPTS",
        "-" * 50,
    ]
    lines.extend(
        f"  • {name}" for name in result["scripts"] or ["No .lua or .luau files found."]
    )

    review_items = [
        (report["path"], finding)
        for report in result.get("analysis", [])
        for finding in report.get("findings", [])
    ]
    lines.extend(["", "STATIC REVIEW HINTS", "-" * 50])
    if not review_items:
        lines.append("No automated review hints found.")
    for path, finding in review_items[:100]:
        lines.append(
            f"  [{finding.get('severity', 'info').upper()}] "
            f"{path}:{finding.get('line', '?')} — "
            f"{finding.get('message', 'Review this script.')}"
        )
    omitted = max(0, len(review_items) - 100) + result.get(
        "truncated_finding_count", 0
    )
    if omitted:
        lines.append(f"  {omitted} additional hint(s) not displayed.")

    lines.extend(["", "EXACT DUPLICATES", "-" * 50])
    for group in result["duplicate_groups"] or [["None found."]]:
        lines.append("  • " + "  =  ".join(group))
    if result["skipped_large_files"]:
        lines.extend(["", "SKIPPED LARGE FILES", "-" * 50])
        lines.extend(f"  • {name}" for name in result["skipped_large_files"])
    if result["unreadable_files"]:
        lines.extend(["", "UNREADABLE FILES", "-" * 50])
        lines.extend(f"  • {name}" for name in result["unreadable_files"])
    lines.extend([
        "",
        "Heuristic findings are review hints, not proof of defects or syntax errors.",
        "Scanning is read-only; BloxBot did not execute or change project files.",
    ])
    return "\n".join(lines)
