# BloxBot roadmap

## Milestone 0 — local connection scaffold
- [x] Local companion binds only to 127.0.0.1.
- [x] Health endpoint and Studio heartbeat endpoint.
- [x] Studio plugin prototype sends a heartbeat.
- [x] Basic automated HTTP tests.
- [ ] Verify localhost permission prompt and plugin behavior on the user's PC.

## Milestone 1 — read-only project inspection
- [x] User explicitly chooses a project folder through the scanner command.
- [x] Inventory .lua and .luau files.
- [x] Detect exact duplicate files by SHA-256.
- [x] Skip hidden folders, common dependency folders, and symbolic links.
- [x] Add a safe graphical folder picker and read-only scan results.\n- [ ] Add project-specific local memory.

## Milestone 2 — proposal and approval workflow
- [ ] Draft changes without writing them.
- [ ] Display unified diff.
- [ ] Require explicit approval per change.
- [ ] Back up each target before applying.
- [ ] Verify result and support rollback.


- [x] Draft a replacement for an existing Luau file in the desktop UI.
- [x] Preview unified diff before applying.
- [x] Require an explicit confirmation and approval flag for writes/restores.
- [x] Back up the original file and provide backup restore.
- [ ] Verify the complete workflow on the user's Windows PC with a disposable test project.

## Milestone 3 — optional AI and Discord integration
- [ ] Basic local utilities work without a paid API.
- [ ] External AI provider is optional and clearly disclosed.
- [ ] Keep Discord bot integration isolated and preserve its existing commands.

## Acceptance status
The scanner is read-only and has automated tests. The full twelve acceptance tests are not yet complete. Features must be marked implemented only after they pass on a real Windows/Roblox Studio setup.
