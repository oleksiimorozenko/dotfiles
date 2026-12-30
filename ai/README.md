# AI assistant config (public)

The shareable part of my AI assistant setup: the tool-neutral `AGENTS.md` plus the Claude Code config around it, symlinked into `~/.claude`.

## Layout

- `CLAUDE.md`: index plus the Claude-only rules; imports `AGENTS.md` and `delegation.md` by absolute path (`@~/.claude/...`). The private section files (context, operations, secrets pointers, ...) live in a per-context vault and load on demand as skills, so a machine without a vault simply has none.
- `AGENTS.md`: the tool-neutral baseline (writing style, working principles). Plain text with no imports, so any tool can read it or have it pasted in.
- `delegation.md`: when and how Claude delegates to subagents.
- `hooks/`: docstyle enforcement. `docstyle-check.sh` is the shared checker; `docstyle-lint.sh` (PreToolUse) gates the text of `.md` writes before it lands and checks whole files when run by hand (`docstyle-lint.sh FILE...`), `docstyle-lint-prose.sh` (PreToolUse) gates prose posts for the MCP tools you list in `docstyle-prose-sources.tsv` (a documented, example-only base) plus a per-context overlay passed as a command arg. `docstyle-lint-cli.py` (PreToolUse on `Bash`) does the same for prose a shell command posts (`twg`, `slackcli`, `gh`, `git commit`), driven by `docstyle-prose-commands.tsv` (example-only base) plus an overlay. `docstyle-lint.sh` and `docstyle-lint-cli.py` also read Hermes Agent's `pre_tool_call` payloads, so one copy serves both tools. The engine and handlers live here; live rows are declared per context.
- `skills/docstyle/`: the docstyle skill (registers, tiered vocabulary, detect/rewrite/edit passes).
- `skills/promote/`, `skills/lint-vault/`: shared skills available in every context; the folder name is the slash command (`/promote` generalizes a vault-local pattern into this repo, desensitized; `/lint-vault` health-checks a context vault).
- `bin/bootstrap.sh`: wires `~/.claude` from this repo plus a context vault (idempotent; unlinks private-layer links left by another vault). `hooks/`, `skills/`, and `commands/` are linked per-entry into real dirs so public, private (vault), and machine-local entries can coexist. It also turns on this repo's publish guard: `core.hooksPath` points at `.githooks/`, whose pre-commit and pre-push hooks run gitleaks and a private marker list (`<vault>/_claude/hooks/publish-markers.local.txt`, regexes for anything that identifies a workplace or a person) before anything reaches this public repo. `.githooks/publish-scan.py tree` and `history` audit the working tree and the published history by hand. Usage: `ai/bin/bootstrap.sh ~/obsidian/<ctx>`.
- `bin/audit.sh`: report-only convergence check for a context; prints what still diverges from the unified layout. Usage: `ai/bin/audit.sh ~/obsidian/<ctx>`.
- `bin/test-docstyle-lint.sh`: tests for `hooks/docstyle-lint.sh` in every payload shape it is wired into, plus manual mode.
- `bin/test-docstyle-lint-cli.py`: tests for `hooks/docstyle-lint-cli.py` (inline text, files, heredocs, pipes, `bash -c`, HTML entities) in the Claude Code and Hermes payload shapes. Pass an overlay table to test its live rows.
- `bin/vault-pull-push.sh`: takes a vault's remote commits and pushes the local ones without touching other sessions' staged, changed or new files; the sync-vault skill runs it. `bin/test-vault-pull-push.sh` tests it in throwaway repos. Usage: `ai/bin/vault-pull-push.sh ~/obsidian/<ctx>`.
- `templates/`: per-context starting points (settings snippets, sync-vault and daily skills, daily note template, memory conventions, ticket-folder structure).
- `context-setup.md`: new-machine setup and the convergence checklist for older contexts.

## Architecture

Three tiers: public config (this repo), private per-context config (a vault's `_claude/`, symlinked into `~/.claude`), and the vault itself (notes plus auto-memory). One context per machine; all machines share this public layer. Details in `context-setup.md`.

## Conventions

- Paths are `~`-relative in configs, commands, and docs; `$HOME` in scripts. Never a literal `/Users/<name>`: file permission rules resolve `~` against the real home, and Bash rules match literal command text, so commands must be written with `~` for the allowlist to hold across machines.
- Nothing context-identifying or secret lands in this repo: no org names, emails, ids, tokens, or real machine paths. All of that lives in the private vaults. Templates use `<ctx>`-style placeholders.
- Always edit the real files (here or in the vault), never the `~/.claude` symlinks.
