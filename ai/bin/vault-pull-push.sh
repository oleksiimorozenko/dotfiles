#!/bin/bash
# Take a vault's new remote commits and push the local ones without touching other writers'
# uncommitted work. The sync-vault skill runs it after committing.
#   usage: ai/bin/vault-pull-push.sh ~/obsidian/<ctx>
#
# Never stashes. An autostash unstages other sessions' staged files and takes their edits off disk
# until it re-applies, and ~/.config/git/config sets rebase.autostash, so even a plain
# `pull --rebase` stashes. Instead, this sync's commits are rebased onto the remote in a temporary
# worktree, and the checkout moves with `git switch -C`. That keeps other writers' staged, unstaged
# and untracked files, and refuses, changing nothing, when an incoming commit touches one of them.
#
# Exit 0: pushed, or already up to date. Exit 1: stopped and nothing changed (reason on stderr).
# Exit 2: a commit landed in the checkout during the switch and is off the branch (recovery on stderr).
# Exit 3: the checkout took the remote's commits but nothing was pushed (git's error and the push
# command on stderr).
set -u
V="${1:?usage: vault-pull-push.sh <vault-path>}"
SCRATCH="${TMPDIR:-/tmp}"
T=""
pulled=""
perr=""
g() { git -C "$V" "$@"; }
# After the switch the checkout has moved, so a later stop must not claim nothing changed.
die() {
  msg="$*"
  if [ -n "$pulled" ]; then
    echo "sync-vault: ${msg#nothing pulled: }" >&2
    echo "sync-vault: the checkout has taken the remote's commits (HEAD $(g rev-parse --short HEAD), this sync's commits on top), but nothing was pushed." >&2
    echo "Push with: git -C $V push $remote $br" >&2
    exit 3
  fi
  echo "sync-vault: $msg" >&2
  exit 1
}

br=$(g symbolic-ref -q --short HEAD) || die "detached HEAD, not syncing"
up=$(g rev-parse -q --abbrev-ref --symbolic-full-name '@{u}') || die "$br has no upstream"
remote=${up%%/*}
gd=$(g rev-parse --absolute-git-dir) || die "$V is not a git repo"
for f in index.lock MERGE_HEAD CHERRY_PICK_HEAD REVERT_HEAD rebase-merge rebase-apply; do
  [ -e "$gd/$f" ] && die "another git operation is running ($f), try again shortly"
done

# A scheduled job that commits to the vault should skip its run while this exists: the cherry-pick
# below runs in another worktree, whose markers that job doesn't see.
LOCK="$gd/sync-vault.lock"
mkdir "$LOCK" 2>/dev/null || die "another sync is running (remove $LOCK if it's stale)"
cleanup() {
  [ -n "$T" ] && git -C "$V" worktree remove --force "$T" 2>/dev/null
  rmdir "$LOCK" 2>/dev/null
}
trap cleanup EXIT

for attempt in 1 2; do
  g fetch -q "$remote" || die "fetch from $remote failed"
  old=$(g rev-parse HEAD)
  tip=$(g rev-parse "$up")
  if g merge-base --is-ancestor "$tip" "$old"; then
    [ "$tip" = "$old" ] && { echo "sync-vault: up to date"; exit 0; }
  else
    [ -z "$(g rev-list --merges "$tip..$old")" ] || die "local merge commits; rebase them by hand"
    incoming=$(g diff --no-renames --name-only "$old...$tip")
    dirty=$( { g diff --name-only; g diff --cached --name-only; g ls-files --others --exclude-standard; } | sort -u)
    overlap=$(comm -12 <(printf '%s\n' "$incoming" | sort -u) <(printf '%s\n' "$dirty") | sed '/^$/d')
    [ -z "$overlap" ] || die "nothing pulled: incoming commits touch files with uncommitted changes, so whoever is editing them commits first:
$overlap"

    T=$(mktemp -d "$SCRATCH/vault-sync.XXXXXX") && rmdir "$T" || die "can't make a temp dir in $SCRATCH"
    g worktree add -q --detach "$T" "$tip" || { T=""; die "worktree add failed"; }
    if [ "$(g rev-list --count "$tip..$old")" -gt 0 ]; then
      if ! git -C "$T" cherry-pick --empty=drop "$tip..$old" >/dev/null 2>&1; then
        git -C "$T" cherry-pick --abort 2>/dev/null
        die "nothing pulled: this sync's commits conflict with the remote's; resolve by hand"
      fi
    fi
    new=$(git -C "$T" rev-parse HEAD)
    git -C "$V" worktree remove --force "$T"; T=""

    if [ "$(g rev-parse HEAD)" != "$old" ]; then
      echo "sync-vault: a commit landed during the sync, starting over" >&2
      continue
    fi
    g switch -q -C "$br" "$new" || die "nothing pulled: the checkout couldn't move (a file changed meanwhile)"
    prev=$(g rev-parse "$br@{1}")
    if [ "$prev" != "$old" ]; then
      echo "sync-vault: commits $old..$prev landed during the switch and are off $br now." >&2
      echo "Recover with: git -C $V cherry-pick $old..$prev" >&2
      exit 2
    fi
    pulled=1
  fi
  if perr=$(g push -q "$remote" "$br" 2>&1); then
    echo "sync-vault: pushed $(g rev-parse --short HEAD)"
    exit 0
  fi
  echo "sync-vault: push rejected, fetching again" >&2
done
if [ -n "$perr" ]; then
  die "push failed, giving up after two tries; git said:
$perr"
fi
die "HEAD kept moving during the sync; try again shortly"
