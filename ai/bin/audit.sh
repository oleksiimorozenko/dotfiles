#!/usr/bin/env bash
# Report-only convergence audit: how far this machine + a context vault are
# from the unified layout (context-setup.md, part B). Changes nothing.
# Exits 1 when anything needs attention.
#   usage: ai/bin/audit.sh ~/obsidian/<ctx>
set -uo pipefail

VAULT="${1:?usage: audit.sh <vault-path>}"
VAULT="$(cd "$VAULT" && pwd)"
DOTFILES="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
SRC="$DOTFILES/ai"
C="$HOME/.claude"
N=0
finding() { printf ' - %s\n' "$1"; N=$((N + 1)); }
shopt -s nullglob

# public-layer links
for f in CLAUDE.md AGENTS.md delegation.md; do
  [[ -f "$SRC/$f" && "$(readlink "$C/$f" 2>/dev/null)" != "$SRC/$f" ]] \
    && finding "link missing or wrong: ~/.claude/$f (run bin/bootstrap.sh)"
done
# hooks/skills/commands are real dirs populated per-file (public/private/local
# mix); check each public entry is linked inside, not that the dir is a link.
for d in hooks skills commands; do
  [[ -d "$SRC/$d" ]] || continue
  for e in "$SRC/$d"/*; do
    [[ -e "$e" ]] || continue
    [[ "$(readlink "$C/$d/$(basename "$e")" 2>/dev/null)" != "$e" ]] \
      && finding "link missing or wrong: ~/.claude/$d/$(basename "$e") (run bin/bootstrap.sh)"
  done
done
# broken links into this repo, left behind by a rename or removal here
for l in "$C"/*.md "$C"/{hooks,skills,commands}/*; do
  [[ -L "$l" && ! -e "$l" && "$(readlink "$l")" == "$DOTFILES"/* ]] \
    && finding "broken link into dotfiles: ${l/#$HOME/\~} (run bin/bootstrap.sh)"
done

# private-layer links, plus strays into other vaults
for f in "$VAULT"/_claude/*.md "$VAULT"/_claude/settings.json; do
  b="$(basename "$f")"
  [[ "$(readlink "$C/$b" 2>/dev/null)" != "$f" ]] && finding "link missing or wrong: ~/.claude/$b"
done
if [[ -d "$VAULT/_claude/commands" ]]; then
  [[ -L "$C/commands" ]] \
    && finding "~/.claude/commands is a whole-dir symlink (pre-merge layout; run bin/bootstrap.sh)"
  for e in "$VAULT"/_claude/commands/*; do
    [[ -e "$e" ]] || continue
    [[ "$(readlink "$C/commands/$(basename "$e")" 2>/dev/null)" != "$e" ]] \
      && finding "link missing or wrong: ~/.claude/commands/$(basename "$e")"
  done
fi
if [[ -d "$VAULT/_claude/skills" ]]; then
  for e in "$VAULT"/_claude/skills/*; do
    [[ -e "$e" ]] || continue
    [[ "$(readlink "$C/skills/$(basename "$e")" 2>/dev/null)" != "$e" ]] \
      && finding "link missing or wrong: ~/.claude/skills/$(basename "$e")"
  done
fi
for l in "$C"/*.md "$C"/settings.json "$C"/commands "$C"/{commands,skills}/*; do
  [[ -L "$l" ]] || continue
  t="$(readlink "$l")"
  [[ "$t" == "$HOME"/obsidian/* && "$t" != "$VAULT"/* ]] \
    && finding "stale link into another vault: ${l/#$HOME/\~} -> ${t/#$HOME/\~}"
done

# settings.json content
S="$VAULT/_claude/settings.json"
if [[ -f "$S" ]]; then
  grep -q '/Users/' "$S" && finding "settings.json: literal /Users/ path (use ~; templates/settings-snippets.md)"
  jq -e '[.hooks.PreToolUse[]?.hooks[]?.command] | any(test("docstyle-lint\\.sh"))' "$S" >/dev/null 2>&1 \
    || finding "settings.json: docstyle .md hook not wired under PreToolUse (templates/settings-snippets.md)"
  grep -q '"deny"' "$S" || finding "settings.json: no secrets deny block"
  grep -q 'autoMemoryDirectory' "$S" || finding "settings.json: autoMemoryDirectory not set"
  grep -q 'SessionEnd' "$S" || finding "settings.json: no SessionEnd nudge"
else
  finding "vault has no _claude/settings.json"
fi

# vault content
[[ -e "$VAULT/_claude/bin/bootstrap.sh" ]] \
  && finding "local bootstrap copy in _claude/bin (this repo's bin/bootstrap.sh is canonical)"
while IFS= read -r f; do
  finding "hardcoded /Users/ path in ${f#"$VAULT"/}"
done < <(grep -rl '/Users/' "$VAULT/_claude" 2>/dev/null | grep -v '/settings.json$')
while IFS= read -r f; do
  finding "memory filename encodes type: memory/$(basename "$f") (kebab-case; type lives in frontmatter)"
done < <(find "$VAULT/memory" -maxdepth 1 -name '*_*' 2>/dev/null)
[[ -f "$VAULT/memory/MEMORY.md" ]] && ! grep -qi 'core facts' "$VAULT/memory/MEMORY.md" \
  && finding "memory/MEMORY.md: missing the core-facts preamble (templates/memory-conventions.md)"
SK="$VAULT/_claude/skills"
[[ -f "$SK/sync-vault/SKILL.md" ]] && ! grep -q 'pull-push\.sh' "$SK/sync-vault/SKILL.md" \
  && finding "skills/sync-vault: doesn't push with vault-pull-push.sh (templates/sync-vault.md)"
[[ -f "$SK/daily/SKILL.md" ]] \
  || finding "skills/daily/SKILL.md: missing (templates/daily.md; an old commands/daily.md moves there)"
# CLAUDE.md doesn't import section files, so one no skill points at never loads
for f in "$VAULT"/_claude/*.md; do
  b="$(basename "$f")"
  grep -qsF "_claude/$b" "$SK"/*/SKILL.md \
    || finding "_claude/$b: no skill in _claude/skills points at it, so no session loads it (context-setup.md, B.3a)"
done

if ((N == 0)); then
  echo "OK: context converged."
else
  echo "$N finding(s)."
  exit 1
fi
