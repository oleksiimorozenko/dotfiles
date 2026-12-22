#!/usr/bin/env bash
# Wire ~/.claude from two sources: this dotfiles repo (public) and a context
# vault (private). Idempotent; never clobbers a real file.
#   usage: ai/bin/bootstrap.sh ~/obsidian/<ctx>
set -euo pipefail

VAULT="${1:?usage: bootstrap.sh <vault-path>}"
VAULT="$(cd "$VAULT" && pwd)"
DOTFILES="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
SRC="$DOTFILES/ai"
CLAUDE_DIR="$HOME/.claude"
mkdir -p "$CLAUDE_DIR"
shopt -s nullglob

link() {  # link <target> <linkname>; never clobber a real file
  local target="$1" name="$2"
  if [[ -e "$name" && ! -L "$name" ]]; then
    echo "skip (real file): $name"; return
  fi
  ln -sfn "$target" "$name"
  echo "linked: ${name/#$HOME/\~} -> ${target/#$HOME/\~}"
}

# Drop broken links into this repo or the vault, left behind when a file there
# is renamed, removed or moved. On case-insensitive APFS an old agents.md link
# still resolves to AGENTS.md, so it isn't broken; linking AGENTS.md below
# replaces it.
for l in "$CLAUDE_DIR"/*.md "$CLAUDE_DIR"/{hooks,skills,commands}/*; do
  [[ -L "$l" && ! -e "$l" ]] || continue
  t="$(readlink "$l")"
  if [[ "$t" == "$DOTFILES"/* || "$t" == "$VAULT"/* ]]; then
    rm "$l"; echo "unlinked (gone from source): ${l/#$HOME/\~} -> ${t/#$HOME/\~}"
  fi
done

# Public single files from this repo
for f in CLAUDE.md AGENTS.md delegation.md; do
  [[ -f "$SRC/$f" ]] && link "$SRC/$f" "$CLAUDE_DIR/$f"
done
# Public hooks/skills/commands: link each entry into a real dir, not as a
# whole-dir symlink, so public, private (vault) and machine-local entries
# can coexist here.
for d in hooks skills commands; do
  [[ -d "$SRC/$d" ]] || continue
  [[ -L "$CLAUDE_DIR/$d" ]] && rm "$CLAUDE_DIR/$d"   # replace an old whole-dir symlink
  mkdir -p "$CLAUDE_DIR/$d"
  for e in "$SRC/$d"/*; do
    [[ -e "$e" ]] && link "$e" "$CLAUDE_DIR/$d/$(basename "$e")"
  done
done

# Rewire guard: drop private-layer links that point into a different vault,
# so switching a machine's context can't leave stale section files behind
for l in "$CLAUDE_DIR"/*.md "$CLAUDE_DIR/settings.json" "$CLAUDE_DIR/commands" "$CLAUDE_DIR"/{commands,skills}/*; do
  [[ -L "$l" ]] || continue
  t="$(readlink "$l")"
  if [[ "$t" == "$HOME"/obsidian/* && "$t" != "$VAULT"/* ]]; then
    rm "$l"; echo "unlinked (other vault): ${l/#$HOME/\~} -> ${t/#$HOME/\~}"
  fi
done

# Private: the vault's _claude/ (section files, settings.json, skills, commands)
for f in "$VAULT"/_claude/*.md "$VAULT"/_claude/settings.json; do
  link "$f" "$CLAUDE_DIR/$(basename "$f")"
done
# Vault skills: per-entry links next to the public ones
if [[ -d "$VAULT/_claude/skills" ]]; then
  mkdir -p "$CLAUDE_DIR/skills"
  for e in "$VAULT"/_claude/skills/*; do
    [[ -e "$e" ]] && link "$e" "$CLAUDE_DIR/skills/$(basename "$e")"
  done
fi
# Vault commands: per-entry links (dir may already hold public entries)
if [[ -d "$VAULT/_claude/commands" ]]; then
  [[ -L "$CLAUDE_DIR/commands" ]] && rm "$CLAUDE_DIR/commands"   # old whole-dir symlink
  mkdir -p "$CLAUDE_DIR/commands"
  for e in "$VAULT"/_claude/commands/*; do
    [[ -e "$e" ]] && link "$e" "$CLAUDE_DIR/commands/$(basename "$e")"
  done
fi

# Publish guard for this public repo: its own git hooks, plus the vault's private marker list
# (see .githooks/publish-scan.py). Without a list in this vault the hooks still run gitleaks.
git -C "$DOTFILES" config core.hooksPath .githooks
MARKERS="$VAULT/_claude/hooks/publish-markers.local.txt"
if [[ -f "$MARKERS" ]]; then
  git -C "$DOTFILES" config publish.markers "$MARKERS"
  echo "publish guard: .githooks with ${MARKERS/#$HOME/\~}"
else
  echo "NOTE: no ${MARKERS/#$HOME/\~}; the dotfiles hooks check secrets only"
fi

# Git identity check (non-destructive; warns only)
GITLOCAL="$HOME/.config/git/config.local"
if [[ -f "$GITLOCAL" ]] && ! grep -q 'gitdir:~/obsidian/' "$GITLOCAL"; then
  echo "NOTE: add to $GITLOCAL ->  [includeIf \"gitdir:~/obsidian/\"]  path = ~/.config/git/config.personal"
fi

echo "Done. Restart Claude; verify with /memory, /hooks, /permissions."
