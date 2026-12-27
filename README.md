# BloxBot

BloxBot is a lightweight Windows companion for Roblox Studio. This repository is an early prototype, not yet an autonomous AI editor.

## Descarga rápida para Windows

**[Descargar BloxBot completo (ZIP)](https://github.com/10743791-ai/34er/archive/refs/heads/main.zip)**

1. Descarga el ZIP y en Windows selecciona **Extraer todo**.
2. Comprueba que tienes Python 3.10 o posterior: abre PowerShell y ejecuta `py -3 --version`.
3. Abre la carpeta extraída y haz doble clic en **`INICIAR_BLOXBOT.bat`**.
4. Se abrirá la ventana BloxBot. Cierra esa ventana para terminar el servicio local que inició el lanzador.

No requiere tarjeta, paquetes externos ni una API de pago. Sí requiere Python instalado. Si Python no está instalado, usa [Python para Windows](https://www.python.org/downloads/windows/).

**Archivos principales:** `INICIAR_BLOXBOT.bat` (doble clic), `iniciar_bloxbot.py` (inicia el servicio y la ventana), `app.py` (servicio local), `bloxbot_desktop.py` (interfaz) y `roblox-plugin/BloxBotBridge.lua` (plugin que se importa manualmente en Studio).

Consulta la [guía de descarga y uso](DESCARGA_Y_USO.md) para ver los pasos, qué hace cada archivo y cómo resolver errores habituales.


## Current features

- Local companion bound only to `127.0.0.1:8765`.
- Health endpoint reports heartbeat age/timeout, connection status, and the open experience Place ID, Game ID, and place version. Heartbeat data is size-limited and validated before shared state changes.
- The Studio dock widget can run a user-initiated, read-only Explorer and script scan. The scan covers project services (Workspace, ReplicatedStorage, ServerScriptService, StarterGui and similar), not Studio internals. It sends bounded chunks to the local companion, which analyses scripts without executing or changing them.
- The scan report includes Explorer paths/names/classes, source hashes, duplicate scripts, and heuristic hints for `loadstring`, legacy scheduling calls, TODO markers, and possible non-yielding infinite loops. These are review hints, not a Luau compiler or proof of defects.
- Raw script source is used only in memory for local analysis, then discarded. The latest report (without raw source) is kept in memory until the companion closes or a newer scan replaces it.
- Consecutive Studio scans are compared by script path and SHA-256 only. BloxBot reports added, removed, modified, unchanged, unavailable, and recovered scripts without retaining previous source text; the baseline is memory-only and resets when the companion closes.
- Studio plugin can connect/disconnect, reports connection state changes, and automatically retries failed localhost requests with backoff (5–30 seconds); normal heartbeats run every 15 seconds. Late heartbeat replies from an older connection attempt are ignored, and a user disconnect cancels an active read-only scan between requests/chunks.
- Read-only Luau scanner inventories `.lua` and `.luau` files, prunes ignored folders, reports oversized/unreadable files, detects exact duplicates by SHA-256, and adds offline heuristic review hints for `loadstring`, legacy scheduling calls, TODO markers, empty scripts, and possible busy loops. Its lightweight lexical pass ignores comments and quoted/long-bracket strings for code-pattern checks while retaining TODO markers from comments. Findings are review hints, not compiler errors or proof of defects.
- Desktop connection checks run in a worker thread so slow localhost responses do not freeze the Tkinter window.
- Local folder scans and static review run in a worker thread; the desktop window remains responsive while larger projects are checked. Scanning is bounded to 5,000 scripts and 50 MB of total script text (each file remains limited to 1 MB) to keep memory use predictable on low-RAM PCs; the UI and CLI clearly report when a limit stops the scan.
- The desktop window can load and export the latest Studio scan report as JSON or export Studio findings in SARIF 2.1.0. After a local folder scan, a separate **Export project SARIF** button exports local review findings too. Exports are user-initiated, run off the UI thread, use atomic file replacement, and exclude script source; the local-project SARIF export also excludes the absolute project folder path and rejects absolute or traversal paths. SARIF contains rule IDs, severity levels, messages, relative/Explorer paths, line numbers, and stable BloxBot-specific metadata fingerprints that help compatible tools recognize repeat findings. It also lets you scan local project folders, edit existing scripts with approval, create new `.lua`/`.luau` scripts after reviewing a diff, and insert starter templates.
- Automated tests cover API validation/timeout, scanning, guarded edits, atomic writes, backup integrity, reversible restores, stale-preview protection, and static safety contracts for Studio disconnect/cancellation behavior.
- No paid AI API or third-party Python package is required for these features.

## Requirements

- Windows 10 or 11
- Python 3.10+ (standard library only)

## 1. Start BloxBot manually (advanced)

For everyday use, prefer the one-click **INICIAR_BLOXBOT.bat** launcher described at the top of this README. Use this manual method only when you intentionally want to run the service and desktop window in separate steps.

Open PowerShell in the downloaded repository folder and run:

```powershell
py -3 app.py
```

Open [http://127.0.0.1:8765/health](http://127.0.0.1:8765/health). The response should show `"status": "running"`. After connecting Studio, it also reports the open experience identifiers; these are metadata only, not project contents. Keep the PowerShell window open.

## 2. Connect Roblox Studio

1. Import `roblox-plugin/BloxBotBridge.lua` as a local Studio plugin.
2. In Studio, click the **BloxBot** toolbar button to open its dock widget.
3. In the widget, click **Connect to BloxBot**. If Studio asks permission for localhost communication, approve it only if you trust this local project.
4. Wait until the panel says it is connected. The health URL should show `studio_connected: true`.
5. Read the privacy note in the widget, then click **Scan Explorer + scripts**. Wait for the scan-complete message.
6. In the Windows BloxBot app, click **Load Studio scan** to view the report. Click **Disconnect** in the Studio widget when finished.

Roblox documents that Studio plugins can communicate with software on the same computer through `localhost` or `127.0.0.1`, and may request permission for the address. See the [Roblox Creator Hub HTTP documentation](https://create.roblox.com/docs/cloud-services/http-service).

## 3. Use the desktop window

Run this only after starting `app.py` separately as described in the manual method above. For normal use, start both with **INICIAR_BLOXBOT.bat** instead.

```powershell
py -3 bloxbot_desktop.py
```

The desktop window checks the local companion every 3 seconds and displays whether Studio is connected, along with the Place ID, Game ID, and place version. Use **Refresh connection** to check immediately. Click **Load Studio scan** to display the latest report. The report is read-only.
Click **Export Studio report** to save the latest completed Studio report as JSON, or **Export SARIF** to save the static review findings in SARIF 2.1.0 for tools that accept that format. Both files exclude script source and authentication tokens. SARIF keeps finding IDs, severity, messages, Explorer paths, line numbers, and stable fingerprints for deduplication; Explorer paths are not guaranteed to map to local files. Treat project names and paths as private information.

Click **Choose folder…**, select your project folder, then click **Scan project**. The window lists Luau files, exact duplicates, and static review hints with line numbers. After the scan completes, click **Export project SARIF** to save those local findings in SARIF 2.1.0. That export uses paths relative to the selected folder, not the full Windows folder path. It does not modify or execute the project.

## 4. Scan a Roblox project from PowerShell

Run the scanner with the folder you want to inspect:

```powershell
py -3 bloxbot_scan.py "C:\\Users\\YOUR_USER\\Documents\\MyRobloxProject"
```

Replace the example path with your actual project folder. The scanner:
- Lists `.lua` and `.luau` files while pruning ignored/hidden/dependency directories.
- Finds exact duplicate files.
- Reports oversized and unreadable scripts.
- Does not edit, move, or delete project files.

## 5. Run tests

```powershell
py -m unittest discover -s tests -v
```

## Architecture and resource limits

See [the architecture notes](docs/ARCHITECTURE.md) for process boundaries, memory limits and the Studio read-only contract. The desktop uses worker threads and bounded queues so scans do not block the Tkinter window. Local scans stop after 5,000 candidate scripts or 50 MB of source, with a 1 MB per-file read limit; files that change during a scan are skipped. Analysis caches are limited to 128 unique reports and evict the oldest entries.

## Safety and honest status

- The local service is not exposed to the public internet.
- The Studio plugin sends a heartbeat and basic experience identifiers. When you explicitly click **Scan Explorer + scripts**, it reads Explorer names/paths/classes and script source through `ScriptEditorService:GetEditorSource()` and sends those details only to the local companion at `127.0.0.1`. It does not read player data or modify anything in Studio.
- Scan limits: 1,500 Explorer instances, 500 scripts, 20 KB per script, and 2 MB of script source per scan. Scripts that are too large or unavailable are listed as skipped.
- The companion analyses script text in memory, discards raw source after analysis, and retains only the latest report in memory. Closing `app.py` clears that report.
- Exporting scan results is optional and starts only when you choose a destination. Studio JSON export strips keys named `source`, `script_source`, `raw_source`, and `token`. SARIF is built only from finding metadata, not copied from raw source. Studio SARIF includes Explorer paths; local-project SARIF includes only relative paths and rejects absolute or parent-traversal paths. Finding messages and project-relative names may still reveal private project details, so store exported files privately.
- The scanner reads files only from the folder explicitly supplied by the user.
- Local static review reads UTF-8 `.lua` and `.luau` files up to 1 MB each. It uses a lightweight lexical pass to avoid matching code rules inside comments and string literals, then applies heuristics; it does not compile or execute Luau and does not save source text in its report. Unusual or malformed Luau syntax can still confuse the heuristics, so findings must be checked manually.
- Automatic AI code generation, project memory, optional AI provider, and Discord integration are not yet implemented. Script creation uses code that you enter manually; editing existing scripts has backup and restore support.
- Never commit passwords, API keys, or private credentials.
- The old Discord bot repository is separate and must remain untouched.


## 6. Create a new script

1. In the desktop window, select the project folder.
2. In the **Create a new script** path field, enter a path relative to the project, such as `ServerScriptService/NewScript.server.lua`.
3. The destination folder must already exist. BloxBot will not create folders automatically.
4. Optionally choose **Server Script**, **LocalScript**, or **ModuleScript**, then click **Insert template**. Review and customize the starter code and destination path; the suggested folders must already exist in your selected project.
5. Click **Preview new script** and inspect the diff.
6. Click **Create approved script** and confirm. BloxBot creates the file only if the path is still unused, then verifies its SHA-256 hash.

New-script creation never overwrites an existing file. It does not execute or validate Luau syntax. Templates are starter examples, not a guarantee that your project has the suggested folder structure. If you need to remove a newly created file, do so manually in your project after checking it.

## 7. Review and apply a proposed script change

The desktop app now includes a guarded editing workflow for an **existing** .lua or .luau file:
1. Scan the project and choose a listed script.
2. Load its current text, then edit the proposal in the lower editor.
3. Preview the unified diff. Review the removed (-) and added (+) lines.
4. Only click **Apply approved change** after reviewing the diff and confirming the approval prompt. BloxBot checks that the original file has not changed since the preview; if it has, the operation is rejected and you must preview again.
5. BloxBot saves the original file under `.bloxbot_backups` before replacing it.
6. Use **Restore selected backup** to restore a previous version after confirming. Before restoring, BloxBot also saves the current file as a new backup, so the restore itself can be undone.

Safety limits: BloxBot does not execute Luau, rejects paths outside the selected project and symbolic links, requires destination folders to exist for new scripts, never overwrites an existing file during creation, and limits each file to 1 MB. Backups are stored inside the selected project folder with a SHA-256 manifest that is checked before restoration; older backups created before manifests were introduced remain restorable but cannot be checksum-verified. Actual reads for scanning, editing, and restoring are bounded to 1 MB even if a file grows after its size check. File writes use temporary files and atomic replacement, and saved results are hash-verified. Restoring a backup first preserves the current version as an undo point. This is a local prototype and has not yet been verified on the user's Windows/Studio setup.

See [the roadmap](docs/ROADMAP.md) for the next milestones.
