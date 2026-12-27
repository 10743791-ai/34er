"""Pure formatting helpers for the BloxBot Tkinter interface."""


def format_project_scan(result):
    """Build a readable, non-mutating text report for a local project scan."""
    finding_counts = result.get("finding_counts", {})
    lines = [
        "ANÁLISIS DEL PROYECTO",
        "=" * 50,
        f"Carpeta: {result['root']}",
        f"Scripts Luau encontrados: {result['script_count']}",
        f"Bytes de código leídos: {result.get('total_source_bytes', 0):,}",
        f"Advertencias: {finding_counts.get('warning', 0)}",
        f"Avisos informativos: {finding_counts.get('info', 0)}",
        "",
        "SCRIPTS",
        "-" * 50,
    ]
    lines.extend(
        f"  • {name}" for name in result["scripts"] or ["No se encontraron archivos .lua o .luau."]
    )

    review_items = [
        (report["path"], finding)
        for report in result.get("analysis", [])
        for finding in report.get("findings", [])
    ]
    lines.extend(["", "AVISOS DEL ANÁLISIS ESTÁTICO", "-" * 50])
    if not review_items:
        lines.append("No se encontraron avisos automáticos.")
    for path, finding in review_items[:100]:
        lines.append(
            f"  [{finding.get('severity', 'info').upper()}] "
            f"{path}:{finding.get('line', '?')} — "
            f"{finding.get('message', 'Revisa este script.')}"
        )
    omitted = max(0, len(review_items) - 100) + result.get(
        "truncated_finding_count", 0
    )
    if omitted:
        lines.append(f"  Se omitieron {omitted} aviso(s) adicionales.")

    lines.extend(["", "DUPLICADOS EXACTOS", "-" * 50])
    for group in result["duplicate_groups"] or [["No se encontraron duplicados."]]:
        lines.append("  • " + "  =  ".join(group))
    if result["skipped_large_files"]:
        lines.extend(["", "ARCHIVOS GRANDES OMITIDOS", "-" * 50])
        lines.extend(f"  • {name}" for name in result["skipped_large_files"])
    if result["unreadable_files"]:
        lines.extend(["", "ARCHIVOS NO LEGIBLES", "-" * 50])
        lines.extend(f"  • {name}" for name in result["unreadable_files"])
    if result.get("scan_limit_reached"):
        limits = result.get("scan_limits", {})
        lines.extend([
            "",
            "LÍMITE DE SEGURIDAD ALCANZADO",
            f"El análisis se detuvo al llegar a {limits.get('max_scripts', 0):,} scripts "
            f"o {limits.get('max_total_source_bytes', 0):,} bytes de código. "
            "Es posible que queden scripts sin analizar.",
        ])
    lines.extend([
        "",
        "Los resultados heurísticos son avisos para revisar, no pruebas de defectos o errores de sintaxis.",
        "El análisis es de solo lectura; BloxBot no ejecutó ni modificó archivos del proyecto.",
    ])
    return "\n".join(lines)
