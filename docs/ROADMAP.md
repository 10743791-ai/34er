# BloxBot roadmap

## Milestone 0 — local connection scaffold
- [x] Local companion binds only to 127.0.0.1.
- [x] Health endpoint and Studio heartbeat endpoint.
- [x] Studio plugin prototype sends a heartbeat.
- [x] Basic automated HTTP tests.
- [ ] Verify plugin HTTP permission behavior in Roblox Studio on the user's PC.

## Milestone 1 — safe project inspection
- [ ] User chooses a project folder explicitly.
- [ ] Read-only Luau file inventory and duplicate detection.
- [ ] Project-specific local memory stored separately.
- [ ] Never scan unrelated folders.

## Milestone 2 — proposal and approval workflow
- [ ] Draft changes without writing them.
- [ ] Display unified diff.
- [ ] Require explicit approval per change.
- [ ] Back up each target before applying.
- [ ] Verify result and support rollback.

## Milestone 3 — optional AI and Discord integration
- [ ] Basic local utilities work without a paid API.
- [ ] External AI provider is optional and clearly disclosed.
- [ ] Keep Discord bot integration isolated and preserve its existing commands.

## Acceptance tests
The twelve requested acceptance tests are tracked in the root README. Features must be marked implemented only after tests pass on a real Windows/Roblox Studio setup.
