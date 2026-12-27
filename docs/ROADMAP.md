# BloxBot roadmap

BloxBot remains a local Windows companion prototype. Completed code is not considered verified on the user's PC until it is exercised in Windows and Roblox Studio.

## Milestone 0 — local connection

- [x] Local companion binds only to 127.0.0.1:8765.
- [x] Health and heartbeat endpoints with strict JSON, content-type, and request-size validation.
- [x] Heartbeat age is measured with a monotonic clock and expires after 25 seconds.
- [x] Studio plugin reports connection transitions and retries with bounded backoff.
- [x] Ignore late heartbeat responses from previous connection attempts and cancel active scans on disconnect.
- [x] Unit tests cover API validation and connection expiry.
- [x] Add bounded analysis caches for low-memory PCs.
- [x] Extract project scan formatting from the Tkinter controller.
- [ ] Continue modular extraction of desktop network/export workers.
- [ ] Verify localhost permission prompts and plugin behavior on the user's Windows PC.

## Milestone 1 — read-only project inspection

- [x] User explicitly chooses a project folder.
- [x] Inventory .lua and .luau files.
- [x] Detect exact duplicate files by SHA-256.
- [x] Prune hidden folders and common dependency folders; skip symbolic links.
- [x] Report oversized and unreadable files.
- [x] Provide a lightweight desktop folder picker and read-only scan results.
- [x] Run offline static review hints on local UTF-8 scripts and show line-numbered findings in the desktop app.
- [x] Export local project findings to SARIF 2.1.0 with relative paths only and no source code or absolute project root.
- [x] Ignore comments and quoted/long-bracket strings when checking code-pattern heuristics; keep TODO/FIXME/HACK detection limited to comments.
- [ ] Add project-specific local memory.

## Milestone 2 — controlled file changes

- [x] Draft changes without writing them.
- [x] Display a unified diff.
- [x] Require the exact reviewed script, original file hash, and proposal hash to remain unchanged before applying.
- [x] Require explicit approval for edits, new script creation, and restores.
- [x] Create new .lua and .luau files without overwriting existing paths.
- [x] Use temporary files and atomic replacement for edits/restores.
- [x] Verify backups and saved content with SHA-256.
- [x] Persist backup SHA-256 manifests and verify them before restoring new-format backups.
- [x] Bound actual disk reads to the 1 MB limit even when a file grows after its initial size check.
- [x] Preserve the current file before restoring an older backup, so restores can also be undone.
- [x] Test stale previews, path traversal, backup integrity, and reversible restores.
- [ ] Verify the complete workflow on the user's Windows PC with a disposable test project.

## Milestone 3 — read-only Studio inspection

- [x] Add a dockable Studio panel.
- [x] Require the user to click **Scan Explorer + scripts** before collecting project data.
- [x] Read Explorer instance names, paths, class names, and script source through ScriptEditorService.
- [x] Upload in bounded, authenticated chunks with strict item/source limits and cancellation.
- [x] Analyse locally without executing Luau; report heuristic hints, hashes, and exact duplicate sources.
- [x] Discard raw script source after analysis and keep only the latest report in memory.
- [x] Display the latest scan in the Windows desktop window.
- [x] Allow an explicit, privacy-sanitized JSON export of the latest Studio report.
- [x] Export static review findings in SARIF 2.1.0 without raw script source or authentication tokens.
- [x] Compare consecutive scans using in-memory script paths and SHA-256 fingerprints only.
- [ ] Verify the complete scan on the user's Windows PC and Roblox Studio.
- [ ] Improve analysis with a real Luau parser before claiming syntax diagnostics.

## Milestone 4 — optional AI and Discord integration

- [ ] Add optional AI planning; the basic app must continue to work without a paid API.
- [ ] Add project memory with user-controlled storage and reset.
- [ ] Keep Discord integration isolated and preserve the old Discord bot's existing commands.
- [ ] Add notifications after the local workflow is stable.

## Automated checks and acceptance

- [x] GitHub Actions workflow compiles Python files and runs unit tests on Python 3.10, 3.11, and 3.12 for pushes to any branch, pull requests targeting main, and manual dispatch.
- [x] Confirm the GitHub Actions run completes successfully for the current code on Python 3.10, 3.11, and 3.12.
- [ ] Verify the full app and plugin together on Windows and Roblox Studio.

The Studio plugin sends heartbeat and basic experience metadata. When the user explicitly starts a scan, it reads Explorer names/paths/classes and script source for local analysis; it does not read player data or modify the place. Remote editing through Studio remains disabled. The old Discord bot repository remains separate and must not be changed as part of BloxBot work.
