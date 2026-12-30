---
name: sync-vault
description: "Use to sync the vault. Commit finished work and push it."
allowed-tools: Bash(git -C ~/obsidian/<ctx> status:*), Bash(git -C ~/obsidian/<ctx> add:*), Bash(git -C ~/obsidian/<ctx> commit:*), Bash(git -C ~/obsidian/<ctx> diff:*), Bash(git -C ~/obsidian/<ctx> log:*), Bash(git -C ~/obsidian/<ctx> show:*), Bash(git -C ~/obsidian/<ctx> reset -q), Bash(gitleaks git:*), Bash(stat:*), Bash(~/git/<user>/dotfiles/ai/bin/audit.sh:*), Bash(~/git/<user>/dotfiles/ai/bin/vault-pull-push.sh:*)
---

<!-- Template: copy to <vault>/_claude/skills/sync-vault/SKILL.md, replace <ctx>
     and <user>, fill or delete the <job paths> line, delete this comment. Pair
     with the carve-out note in _claude/git.md. -->

If a `$`-placeholder below arrives unfilled, it stands for the text typed after the command name.

Sync `~/obsidian/<ctx>` to its git remote. Git is the source of truth. This vault may be committed and pushed without asking each time (vault-only carve-out, documented in `_claude/git.md`); it does not extend to any other repo.

Use `git -C ~/obsidian/<ctx>` for every step (one command each, no `cd`):

1. Run `~/git/<user>/dotfiles/ai/bin/audit.sh ~/obsidian/<ctx>` and look only at its "link missing or wrong" lines. Claude Code replaces the `~/.claude/settings.json` symlink with a regular file when a setting changes interactively, which forks the live config from the vault. Diff the two, fold what the live file gained into the vault copy and say what you folded in. Ask before restoring the link, since that removes the live file.
2. `git -C ~/obsidian/<ctx> status --short`, plus `diff --stat` when useful. If the tree is clean and `hot.md` needs no refresh, go straight to step 6, which still takes the remote's commits.
3. Refresh `hot.md` (vault root) if this session did meaningful vault-related work: read the current file first and merge, because parallel or restored sessions may have updated it since you last saw it. Never blind-overwrite. Rewrite to ~500 words max across its sections (Current focus / Recent decisions / Open questions / Recently touched notes), dropping entries that are no longer hot. Skip silently for trivial syncs. When the file is already far over the cap, leave the trim for its own task and give the word count in the report.
4. Pick the files. Other sessions and scheduled jobs write here too, so never `add -A` without paths.
   - If `git -C ~/obsidian/<ctx> diff --cached --name-only` shows anything you didn't stage, stop and say so.
   - Take the files this session changed.
   - Take older changes from sessions that have ended, because nobody else will commit them. Group them by topic and name them in the report. `rg -l '<path>' ~/.claude/projects --glob '*.jsonl'` helps to find the owner.
   - Leave out files written in the last few minutes (`stat -f '%Sm' <file>`) and anything a running session is working on. That includes a shared note with that session's lines in it.
   - Leave `<job paths>` to the scheduled job that commits them.
5. Commit one topic at a time:
   - `git -C ~/obsidian/<ctx> add -A -- <paths>`
   - `gitleaks git --pre-commit --staged --no-banner --redact --exit-code 3 ~/obsidian/<ctx>`. On exit 3, unstage at once with `git -C ~/obsidian/<ctx> reset -q`, report the file, rule and line but never the value, and ask what to do with that file. Any other non-zero exit means the scan failed: unstage and stop.
   - `git -C ~/obsidian/<ctx> commit -m "<message>" -- <paths>`: a one-line conventional message inferred from the change (e.g. `docs(incidents): add ...`, `chore(memory): update ...`). If I passed `$ARGUMENTS`, use that as the message. No `Co-Authored-By` trailer.
6. Run `~/git/<user>/dotfiles/ai/bin/vault-pull-push.sh ~/obsidian/<ctx>`. It takes the remote's commits and pushes without stashing, so other writers' uncommitted files stay as they are. Exit 0 is done. On any other exit, report its message with the command it printed and leave the next move to me. Never fall back to `git pull --rebase` or `--autostash`.
7. Report the short SHA and what synced. For every path left out, say who commits it: the scheduled job, or the session that is still working on it.
