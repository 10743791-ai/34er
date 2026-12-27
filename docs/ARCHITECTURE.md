# BloxBot architecture and resource limits

## Process boundaries

BloxBot is a standard-library Python application with three local surfaces:

- `app.py` exposes a read-only HTTP companion on `127.0.0.1:8765`.
- `bloxbot_desktop.py` provides the Tkinter worker-backed interface.
- `BloxBotBridge.lua` reads Studio metadata and sends user-requested scan data to the companion.

The companion and desktop do not execute Luau. The Studio plugin only reads Explorer metadata and script editor source. It has no write API and does not call script mutation services.

## Memory strategy

The app is designed for small Windows PCs, including systems with 4 GB of RAM:

- project files are read individually, with UTF-8 and 1 MB limits;
- project scans stop after 5,000 candidate scripts or 50 MB of source;
- reads are capped at the smaller of the remaining total budget and 1 MB, plus one sentinel byte;
- files that change during a scan are skipped;
- duplicate analysis reports are cached with a 128-entry least-recent eviction limit;
- scan chunks have item, body, script, and source-byte limits;
- the Studio latest report retains findings, hashes, inventory and skipped metadata, not raw source;
- analysis caches hold at most 128 unique reports and use least-recent eviction;
- Tkinter workers communicate through bounded in-process queues;
- export operations use temporary files beside the destination and atomic replacement;
- local and Studio reports contain no source text after analysis.

The cache improves exact duplicate handling without retaining source. Eviction is intentional: a cache miss re-runs the local heuristic instead of growing memory indefinitely.

The non-yielding-loop hint uses a lightweight keyword-block scan to keep each
`while true do` body separate from later code and nested `if`, loop, function,
and `do` blocks. This is still a review heuristic, not a complete Luau parser;
malformed or advanced syntax can require manual interpretation.

## Approval and backup model

Existing-script edits and script restores use:

1. explicit approval;
2. original/proposal hash checks;
3. backup creation;
4. temporary-file writing;
5. atomic replacement;
6. saved-content verification.

Restores preserve the current file as a separate undo backup. New files use exclusive creation and never overwrite an existing path.

## Desktop architecture

Heavy work runs in daemon threads where it would otherwise block Tkinter. Pure text formatting is isolated in `bloxbot_ui_format.py`, while network, file and user-approval operations remain in their existing modules.

## Plugin architecture

The Studio plugin:

- starts only after a user action;
- preflights descendant and script count limits;
- sends bounded JSON chunks;
- pauses every 100 Explorer objects;
- ignores stale heartbeat replies;
- cancels active read-only scans when disconnected;
- cancels the local scan session if a chunk or completion fails.

These checks are static contract and unit-tested. End-to-end Studio behavior still requires manual verification in Roblox Studio on Windows.
