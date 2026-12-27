"""Compare consecutive read-only Studio scans using hashes only."""

def build_script_index(scripts, skipped_scripts):
    """Create a compact path -> fingerprint map without retaining source text."""
    index = {}
    for script in scripts:
        path = script.get("path")
        if not isinstance(path, str) or not path:
            continue
        index[path] = {
            "status": "analysed",
            "sha256": script.get("sha256"),
            "class_name": script.get("class_name", "LuaSourceContainer"),
            "reason": None,
        }
    for script in skipped_scripts:
        path = script.get("path")
        if not isinstance(path, str) or not path:
            continue
        index[path] = {
            "status": "skipped",
            "sha256": None,
            "class_name": script.get("class_name", "LuaSourceContainer"),
            "reason": script.get("reason", "source_unavailable"),
        }
    return index


def compare_script_indexes(previous, current):
    """Return a delta between two compact script indexes."""
    if previous is None:
        return {
            "available": False,
            "baseline_scripts": len(current),
            "counts": {
                "added": 0, "removed": 0, "modified": 0,
                "unchanged": 0, "unavailable": 0, "recovered": 0,
            },
            "items": [],
        }

    counts = {
        "added": 0, "removed": 0, "modified": 0,
        "unchanged": 0, "unavailable": 0, "recovered": 0,
    }
    items = []
    for path in sorted(set(previous) | set(current)):
        before = previous.get(path)
        after = current.get(path)
        if before is None:
            status = "added"
            reason = after.get("reason")
            class_name = after.get("class_name")
        elif after is None:
            status = "removed"
            reason = None
            class_name = before.get("class_name")
        elif after.get("status") == "skipped":
            status = "unavailable"
            reason = after.get("reason")
            class_name = after.get("class_name")
        elif before.get("status") == "skipped":
            status = "recovered"
            reason = None
            class_name = after.get("class_name")
        elif (
            before.get("sha256") != after.get("sha256")
            or before.get("class_name") != after.get("class_name")
        ):
            status = "modified"
            reason = None
            class_name = after.get("class_name")
        else:
            status = "unchanged"
            reason = None
            class_name = after.get("class_name")

        counts[status] += 1
        if status != "unchanged":
            item = {"path": path, "status": status, "class_name": class_name}
            if reason:
                item["reason"] = reason
            items.append(item)

    return {"available": True, "baseline_scripts": None, "counts": counts, "items": items}
