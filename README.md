# BloxBot

BloxBot is planned as a Windows desktop assistant for Roblox Studio, while preserving the existing Discord-bot functionality as a separate integration.

## Project goals

- Run independently on Windows without Roblox Studio.
- Connect to Roblox Studio through an explicit local bridge/plugin.
- Identify the active Roblox project and keep project memory isolated.
- Scan Luau scripts and detect likely duplicates.
- Draft and repair Luau scripts.
- Show a diff before any project modification.
- Require user approval before writing changes.
- Back up files and support rollback.
- Pause Studio-dependent work when Studio disconnects or closes.
- Keep a basic mode that does not require a paid AI API.
- Protect credentials and local permissions.
- Preserve Discord integration as a separate component.

## Planned architecture

- `apps/desktop/` — Windows desktop application.
- `apps/studio-plugin/` — Roblox Studio plugin and local bridge client.
- `services/local-core/` — project scanner, planner, task runner, approvals, backups, and project memory.
- `integrations/discord/` — Discord bot integration, kept separate from Studio features.
- `tests/acceptance/` — acceptance tests for the requirements below.

The implementation technology and exact interfaces will be selected before adding executable modules. No paid service or API key is required for the basic local workflow.

## Required acceptance tests

1. Opens without Roblox Studio.
2. Connects to Roblox Studio.
3. Recognizes the correct project.
4. Remembers each project's context separately.
5. Detects duplicate scripts.
6. Creates and repairs Luau scripts.
7. Shows proposed differences before applying them.
8. Requests authorization before modifications.
9. Restores previous changes.
10. Pauses Studio-dependent work when Studio closes.
11. Provides a basic mode without a paid API.
12. Protects keys and permissions.

## Safety rules

- Never overwrite project files without explicit approval.
- Create a backup before applying an approved change.
- Keep project data isolated by project identifier and path.
- Do not store API keys in source control.
- Report whether a feature is implemented, tested, or still planned.

## Status

This repository is the clean starting point. This README documents the intended scope; it does not claim that the application or its acceptance tests have already been implemented.
