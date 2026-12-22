---
name: promote
description: Generalize a skill/command/pattern from the current context into the public dotfiles tier
argument-hint: "<what to promote, e.g. 'the runbook format' or _claude/skills/foo>"
---

Take something that proved useful in the current context and land its generic core in the public dotfiles repo, so other contexts can pick it up. Sideways sharing between contexts happens **only** through this flow.

1. Locate the source artifact(s): a command/skill in this vault's `_claude/`, a convention in a vault note, or a pattern the user describes from the current session.
2. Split generic core from context specifics. The public repo's rule (see `ai/README.md`) is absolute: no org or client names, people, emails, account/tenant ids, hostnames, ticket keys, real machine paths, or secrets.
3. Desensitize: replace specifics with `<ctx>`-style placeholders. If a real value isn't yet captured in this vault's `_claude/` section files, move it there now, because the generic artifact must be able to find it at `~/.claude/<section>.md` on any machine.
4. Land the generic artifact in `~/git/oleksiimorozenko/dotfiles/ai/` (assumes the dotfiles clone lives at `~/git/<user>/dotfiles`):
   - reusable everywhere as-is → `skills/<name>/SKILL.md` (the folder name is the slash command)
   - per-context starting point that needs `<ctx>` substitution → `templates/` (add the "copy to `<vault>/_claude/...`, replace `<ctx>`, delete this comment" header)
   - behavioral/style rule → merge into `AGENTS.md` (any tool), the Claude Code section of `CLAUDE.md` (Claude-only), or `delegation.md` (subagents)
5. Run the publish guard before showing anything: `.githooks/publish-scan.py tree` in the dotfiles repo checks secrets (gitleaks) and the context's private marker list (`git config publish.markers`, wired by `bootstrap.sh`). Fix every hit. Test fixtures and examples are publishing too: use neutral placeholders (`PROJ-1`, `example.com`, `<ctx>`), never the context's ticket prefix, hostnames or people. The same scan runs as the repo's pre-commit and pre-push hooks, so a skipped scan only moves the failure to the commit.
6. Show the full diff. The dotfiles repo has **no auto-commit carve-out**: propose a conventional commit message and wait for explicit confirmation before committing; never push without being asked.
