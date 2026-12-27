# BloxBot

BloxBot is an early Windows companion for Roblox Studio. This repository currently contains a **connection-only prototype**; it is not yet an autonomous AI editor.

## Current prototype

- `app.py`: local HTTP companion bound only to `127.0.0.1:8765`.
- `roblox-plugin/BloxBotBridge.lua`: Studio plugin prototype that sends a heartbeat.
- `tests/test_app.py`: tests for health, heartbeat, and unknown routes.
- `docs/ROADMAP.md`: implementation milestones.

## Requirements

- Windows 10 or 11
- Python 3.10+ (no third-party Python packages required)

## Run on Windows

1. Download or clone this repository.
2. Open PowerShell in the repository folder.
3. Run `py -3 app.py`.
4. Open `http://127.0.0.1:8765/health` in your browser. You should see JSON showing the local companion is running.
5. Import `roblox-plugin/BloxBotBridge.lua` as a local plugin in Roblox Studio. Enable Studio HTTP requests if Studio asks for permission.
6. Click the BloxBot toolbar button to start sending heartbeats. Refresh the health page; `studio_connected` should become true while heartbeats continue.

If the plugin cannot connect, confirm that `app.py` is still running and that Roblox Studio is allowed to make HTTP requests.

## Run tests

In PowerShell:

```powershell
py -m unittest discover -s tests -v
```

## Safety and limitations

- The companion listens only on the local computer, not on the public internet.
- The current plugin only sends a heartbeat. It does not read, create, or edit game scripts.
- No project-folder scanning, AI generation, backup, diff, approval workflow, or rollback is implemented yet.
- Do not add passwords, API keys, or private credentials to this repository.
- Existing Discord-bot features have not been migrated into this new repository; keep the original repository intact.

## Next milestones

See `docs/ROADMAP.md`. The next work is read-only project inspection, then proposed edits with diffs, backups, explicit approval, and rollback before any automatic writing is enabled.
