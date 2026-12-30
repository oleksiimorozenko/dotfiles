# Context setup and convergence

How a machine gets wired to this Claude config: the public layer from this repo, the private layer from a per-context vault at `~/obsidian/<ctx>`. Part A stands up a new context; part B converges a context that predates the unified layout. Feed this file to Claude Code and say "set up this context" or "converge this context".

## The architecture (three tiers)

1. Public global config: this repo's `ai/` (`CLAUDE.md` index, `AGENTS.md`, `delegation.md`, `hooks/`, `skills/`). The single files are symlinked into `~/.claude`; `hooks/`, `skills/`, and `commands/` are real dirs there, populated by per-file symlinks so public (this repo), private (a vault's `_claude/`), and machine-local entries can coexist in one dir.
2. Private global config: the vault's `_claude/` (section files, `settings.json`, `skills/`, `commands/`), symlinked into `~/.claude`. `CLAUDE.md` doesn't import the section files. Each one has a small skill in `_claude/skills/` whose body says "read `<vault>/_claude/<file>.md` in full and follow it", so a section costs nothing until a task needs it, and other agents (Hermes reads the same `skills/` folder) get the same copy.
3. The vault itself: notes plus `memory/` (auto-memory travels with the vault via git).

One context is wired per machine; every machine shares the public layer.

## A. New machine or new context

1. Clone this repo and the (private) context vault.
2. Run `ai/bin/bootstrap.sh ~/obsidian/<ctx>`. It derives the repo location from itself, links the public files, links each `hooks/`/`skills/` entry into a real dir, then the vault's `_claude/` files, `skills/` and `commands/`. It never clobbers a real file.
3. If the vault is new, create its `_claude/` from `ai/templates/`:
   - `settings.json`: assemble from the blocks in `templates/settings-snippets.md`, then add personal keys (model, theme, notifications).
   - `context.md` (who I am in this context) and `git.md` (branch and commit conventions, plus the vault sync carve-out). Add `operations.md`, `projects.md`, `tools.md`, `secrets.md` as they become useful.
   - A skill per section file, or per group of files that are used together: `skills/<ctx>-<topic>/SKILL.md` with a `description` that starts with the trigger ("Use before a commit, branch, push, PR or Jira move.") and fits in 57 characters, because Hermes's skill index cuts there. Rules that apply to every task go in `AGENTS.md` instead, if they're safe to publish.
   - `skills/`: copy `templates/sync-vault.md` to `skills/sync-vault/SKILL.md` and `templates/daily.md` to `skills/daily/SKILL.md`, fill the placeholders. Copy `templates/daily-note-template.md` to `<vault>/daily/_template.md`.
   - `memory/MEMORY.md` per `templates/memory-conventions.md`.
   - `jira/` from `templates/jira-vault/` if the context tracks tickets (works tracker-less too).
4. Vault git hygiene: `.gitignore` with `.obsidian/workspace*`, `.DS_Store`, `**/secrets/`, `*.key`, `*.pem`, `*.env`; private remote; `includeIf "gitdir:~/obsidian/"` pointing at the personal git identity.
5. Restart Claude. Verify: `/memory` shows the vault memory dir, `/hooks` shows docstyle wired, `/permissions` shows the rules, and a test `.md` write containing an em-dash gets flagged by the hook.

## B. Converge an existing context

0. Run `ai/bin/audit.sh ~/obsidian/<ctx>` for the mechanical findings list (links, settings gaps, hardcoded paths, memory naming). The steps below cover those findings plus the judgment calls the script can't see.
1. Pull this repo, rerun `ai/bin/bootstrap.sh ~/obsidian/<ctx>`. This adds links older setups miss (`AGENTS.md`, `delegation.md`, `hooks/`, `skills/`) and drops broken ones left by renamed or removed files.
2. `settings.json`, against `templates/settings-snippets.md`:
   - drop allow rules for built-in read-only commands (`ls`, `cat`, `grep`, `find`, `head`, `tail`, `wc`, `stat`, `du`, `sort`, `uniq`, `which`, read-only `git` forms); keep non-builtin tools and the vault `git -C` prefix rules
   - replace every literal `/Users/<name>` with the `~` form (file rules resolve `~`; Bash rules match literal command text, and commands are written with `~`)
   - adopt the secrets deny block
   - wire the docstyle hooks and SessionEnd nudges
   - point `autoMemoryDirectory` at `~/obsidian/<ctx>/memory`
3. Commands: replace `commands/sync-vault.md` with a skill from the template (commits by path, pushes with `bin/vault-pull-push.sh`; note the autocommit carve-out in `_claude/git.md`). Add or refit `daily`. A scheduled job that commits to the vault should skip its run while `.git/sync-vault.lock` exists.
3a. Section files: a setup from before the on-demand layout got them through `@` imports in `CLAUDE.md`, which no longer exist, so give each one its skill as in A.3 and rerun bootstrap. `audit.sh` lists the section files no skill points at.
4. Memory: converge on `templates/memory-conventions.md`. Kebab-case renames via `git mv`, fix wikilinks and MEMORY.md lines, add the index preamble.
5. Scripts under `_claude/bin/`: replace hardcoded home paths with `$HOME`; delete any local bootstrap copy (this repo's is canonical).
6. Ticket folder: adopt the `templates/jira-vault/` structure where it fits; org process stays in that folder's `CLAUDE.md`.
7. Verify as in A.5, then `/sync-vault`.

## Obsidian extras (per machine)

- Claude-side Obsidian skills (teach agents wikilinks/callouts/Bases syntax): `claude plugin marketplace add kepano/obsidian-skills && claude plugin install obsidian@obsidian-skills`.
- Vault community plugins (Homepage, Excalidraw, per the vault's `.obsidian/plugins.txt`): `obsidian/install-plugins.sh ~/obsidian/<ctx>`, then restart Obsidian, disable Restricted mode once, and point Homepage at `HOME`.
