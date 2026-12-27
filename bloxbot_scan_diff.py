"""Compare consecutive read-only Studio scans using hashes only."""

def _add_entry(index, path, entry):
    """Keep every script that shares a path instead of overwriting it."""
    if path in index:
        index[path].setdefault("same_path", []).append(entry)
    else:
        index[path] = entry


def _entries(value):
    if value is None:
        return []
    first = {key: item for key, item in value.items() if key != "same_path"}
    return [first, *value.get("same_path", [])]


def build_script_index(scripts, skipped_scripts):
    """Create a compact path -> fingerprint map without retaining source text."""
    index = {}
    for script in scripts:
        path = script.get("path")
        if not isinstance(path, str) or not path:
            continue
        _add_entry(index, path, {
            "status": "analysed",
            "sha256": script.get("sha256"),
            "class_name": script.get("class_name", "LuaSourceContainer"),
            "reason": None,
        })
    for script in skipped_scripts:
        path = script.get("path")
        if not isinstance(path, str) or not path:
            continue
        _add_entry(index, path, {
            "status": "skipped",
            "sha256": None,
            "class_name": script.get("class_name", "LuaSourceContainer"),
            "reason": script.get("reason", "source_unavailable"),
        })
    return index


def _pair_entries(before, after):
    """Pair identical scripts first, then pair remaining same-path entries by position.

    Roblox allows siblings with the same name, so a path is not unique.
    """
    remaining = list(before)
    pairs, unmatched = [], []
    for entry in after:
        if entry in remaining:
            remaining.remove(entry)
            pairs.append((entry, entry))
        else:
            unmatched.append(entry)
    for entry in unmatched:
        pairs.append((remaining.pop(0) if remaining else None, entry))
    pairs.extend((entry, None) for entry in remaining)
    return pairs


def compare_script_indexes(previous, current):
    """Return a delta between two compact script indexes."""
    if previous is None:
        return {
            "available": False,
            "baseline_scripts": sum(len(_entries(value)) for value in current.values()),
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
    pairs = (
        (path, before, after)
        for path in sorted(set(previous) | set(current))
        for before, after in _pair_entries(
            _entries(previous.get(path)), _entries(current.get(path))
        )
    )
    for path, before, after in pairs:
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
