# Issue tracker: Forgejo (`git.renard.xyz`)

Issues, specs, and pull requests for this repo live on Forgejo (`dranerv/PolyMD` on `git.renard.xyz`). Use the `fj` CLI (`forgejo-cli` v0.7+) for all operations.

## Conventions

- **Verify target repo first**: `fj repo view` (infers repo and host from `git remote -v`).
- **Create an issue**: `fj issue create "<title>" --body-file <path> --no-template` (always pass `--body` or `--body-file` to avoid opening `$EDITOR`).
- **Read an issue**: `fj issue view <number>` and `fj issue view <number> comments`.
- **List issues**: `fj issue search -s open --all` (filter with `-l <labels>`, `-a <assignee>`, `-m <milestone>`).
- **Sub-issues**: Forgejo convention — put `Part of #<parent>` at the top of the child body and `- [ ] #<child>` in the parent task list.
- **Blocking (native Forgejo dependencies)**:
  - Add blocker: `fj issue depend add <child> <blocker1> [blocker2...]`
  - List blockers: `fj issue depend list <child>` (unblocked when all listed blockers are closed)
  - Remove blocker: `fj issue depend remove <child> <blocker>`
- **Comment on an issue**: `fj issue comment <number> --body-file <path>` (or `"<text>"`).
- **Edit body**: `fj issue edit <number> body "<new body>"` (note: `fj` v0.7 has no `--body-file` on `edit body`; in PowerShell use `(Get-Content -Raw <path>)`).
- **Apply / remove labels**: `fj issue edit <number> labels --add "<l1>,<l2>" --rm "<l3>"`.
- **Assign**: `fj issue assign <number> <user>` (for PRs: `fj pr assign -p <number> <user>`).
- **Close**: `fj issue close <number> -w "<closing explanation>"` (always provide `-w`).
- **Draft PRs**: prefix title with `"WIP: "` in `fj pr create`; remove `"WIP: "` via `fj pr edit <id> title "..."` when ready.

Forgejo shares one number space across issues and PRs: resolve an ambiguous `#N` with `fj pr view <N>` and fall back to `fj issue view <N>`.

## Pull requests as a triage surface

**PRs as a request surface: no.** _(Set to `yes` if this repo treats external PRs as feature requests; `/triage` reads this flag.)_

## When a skill says "publish to the issue tracker"

Create a Forgejo issue via `fj issue create`.

## When a skill says "fetch the relevant ticket"

Run `fj issue view <number>` and `fj issue view <number> comments`.

## Wayfinding operations

Used by `/wayfinder`. The **map** is a single issue with **child** issues as tickets.

- **Map**: an issue labelled `wayfinder:map` holding Notes / Decisions-so-far / Fog.
- **Child ticket**: carries `Part of #<map>` at the top of its body, listed as `- [ ] #<child>` in the map body, labelled `wayfinder:<type>` (`research`/`prototype`/`grilling`/`task`).
- **Blocking**: native `fj issue depend add <child> <blocker>`.
- **Claim**: `fj issue assign <n> dranerv`.
- **Resolve**: `fj issue close <n> -w "<answer>"` and update the map's `## Decisions so far`.
