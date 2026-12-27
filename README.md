# BloxBot

BloxBot is a lightweight Windows companion for Roblox Studio. This repository is an early prototype, not yet an autonomous AI editor.

## Current features

- Local companion bound only to `127.0.0.1:8765`.
- Health endpoint reports heartbeat age/timeout, connection status, and the open experience Place ID, Game ID, and place version. Heartbeat data is size-limited and validated before shared state changes.
- Studio plugin can connect/disconnect, reports connection state changes, and automatically retries failed localhost requests with backoff (5–30 seconds); normal heartbeats run every 15 seconds.
- Read-only Luau scanner inventories `.lua` and `.luau` files, prunes ignored folders, reports oversized/unreadable files, and detects exact duplicates by SHA-256.
- Desktop connection checks run in a worker thread so slow localhost responses do not freeze the Tkinter window.
- A lightweight desktop window lets you scan projects, edit existing scripts with approval, create new `.lua`/`.luau` scripts after reviewing a diff, and insert starter templates for server, client, and module scripts.
- Automated tests cover API validation/timeout, scanning, guarded edits, atomic writes, backup integrity, reversible restores, and stale-preview protection.
- No paid AI API or third-party Python package is required for these features.

## Requirements

- Windows 10 or 11
- Python 3.10+ (standard library only)

## 1. Start BloxBot

Open PowerShell in the downloaded repository folder and run:

```powershell
py -3 app.py
```

Open [http://127.0.0.1:8765/health](http://127.0.0.1:8765/health). The response should show `"status": "running"`. After connecting Studio, it also reports the open experience identifiers; these are metadata only, not project contents. Keep the PowerShell window open.

## 2. Connect Roblox Studio

1. Import `roblox-plugin/BloxBotBridge.lua` as a local Studio plugin.
2. In Studio, click the BloxBot toolbar button.
3. If Studio asks permission for localhost communication, approve it only if you trust this local project.
4. Open the health URL again. `studio_connected` should become `true` while heartbeats continue.
5. Click the toolbar button again to disconnect.

Roblox documents that Studio plugins can communicate with software on the same computer through `localhost` or `127.0.0.1`, and may request permission for the address. See the [Roblox Creator Hub HTTP documentation](https://create.roblox.com/docs/cloud-services/http-service).

## 3. Use the desktop window

Run:

```powershell
py -3 bloxbot_desktop.py
```

The desktop window checks the local companion every 3 seconds and displays whether Studio is connected, along with the Place ID, Game ID, and place version. Use **Refresh connection** to check immediately. This status is read-only.

Click **Choose folder…**, select your project folder, then click **Scan project**. The window lists Luau files and exact duplicates. It does not modify the project.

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

## Safety and honest status

- The local service is not exposed to the public internet.
- The current Studio plugin sends a heartbeat and basic experience identifiers (Place ID, Game ID, place version); it does not read scripts, object names, player data, or change anything inside Studio.
- The scanner reads files only from the folder explicitly supplied by the user.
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

Safety limits: BloxBot does not execute Luau, rejects paths outside the selected project and symbolic links, requires destination folders to exist for new scripts, never overwrites an existing file during creation, and limits each file to 1 MB. Backups are stored inside the selected project folder. File writes use a temporary file and atomic replacement, and saved results are hash-verified. Restoring a backup first preserves the current version as an undo point. This is a local prototype and has not yet been verified on the user's Windows/Studio setup.

See [the roadmap](docs/ROADMAP.md) for the next milestones.
