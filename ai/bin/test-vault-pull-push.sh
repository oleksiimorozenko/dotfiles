#!/bin/bash
# Tests for vault-pull-push.sh in throwaway repos under $TMPDIR. A = the shared checkout, B = another pusher.
# Run after any edit to it: every check must pass. SCRIPT=<other> runs the same checks on a variant.
set -u
SCRIPT=${SCRIPT:-"$(cd "$(dirname "$0")" && pwd)/vault-pull-push.sh"}
S="${TMPDIR:-/tmp}/pull-push-test"
export GIT_AUTHOR_NAME=t GIT_AUTHOR_EMAIL=t@t GIT_COMMITTER_NAME=t GIT_COMMITTER_EMAIL=t@t
export GIT_CONFIG_COUNT=2 GIT_CONFIG_KEY_0=commit.gpgsign GIT_CONFIG_VALUE_0=false GIT_CONFIG_KEY_1=init.defaultBranch GIT_CONFIG_VALUE_1=main
rm -rf "$S"; mkdir -p "$S"
pass=0; fail=0
check() { if eval "$2"; then pass=$((pass+1)); echo "  ok   $1"; else fail=$((fail+1)); echo "  FAIL $1"; fi; }

setup() {  # $1 dir; $2 remote-ahead (yes/no); $3 local-commit (yes/no)
  rm -rf "$1"; mkdir -p "$1"; cd "$1" || exit 1
  git init -q --bare R.git; git clone -q R.git A 2>/dev/null; cd A
  printf 'one\n' > f1; printf 'two\n' > f2; printf 'three\n' > f3
  git add -A; git commit -qm base; git push -q -u origin main 2>/dev/null; cd ..
  git clone -q R.git B 2>/dev/null
  if [ "$2" = yes ]; then (cd B && printf 'three, remote\n' > f3 && git commit -qam remote && git push -q origin main 2>/dev/null); fi
  cd A
  if [ "$3" = yes ]; then printf 'four\n' > f4; git add f4; git commit -qm own -- f4; fi
}
others() { printf 'one, other\n' > f1; git add f1; printf 'two, other\n' > f2; printf 'five\n' > f5; }
run() { "$SCRIPT" "$PWD" > ../out 2> ../err; echo $? > ../rc; }
rc() { cat ../rc; }
staged() { git diff --cached --name-only | tr '\n' ' '; }
unstaged() { git diff --name-only | tr '\n' ' '; }
untracked() { git ls-files --others --exclude-standard | tr '\n' ' '; }
clean_aux() { [ "$(git worktree list | wc -l | tr -d ' ')" = 1 ] && [ -z "$(git stash list)" ] && [ ! -e .git/sync-vault.lock ]; }

echo "1. already up to date"
setup "$S/t1" no no; run
check "exit 0" '[ "$(rc)" = 0 ]'; check "says up to date" 'grep -q "up to date" ../out'; check "no leftovers" clean_aux

echo "2. only local commits"
setup "$S/t2" no yes; others; run
check "exit 0" '[ "$(rc)" = 0 ]'; check "remote has own" '[ "$(git -C ../R.git log -1 --format=%s main)" = own ]'
check "other session's work kept" '[ "$(staged)" = "f1 " ] && [ "$(unstaged)" = "f2 " ] && [ "$(untracked)" = "f5 " ]'; check "no leftovers" clean_aux

echo "3. only remote commits, other writers' work in flight"
setup "$S/t3" yes no; others; run
check "exit 0" '[ "$(rc)" = 0 ]'; check "incoming applied" '[ "$(cat f3)" = "three, remote" ]'
check "HEAD equals remote" '[ "$(git rev-parse HEAD)" = "$(git -C ../R.git rev-parse main)" ]'
check "other session's work kept" '[ "$(staged)" = "f1 " ] && [ "$(unstaged)" = "f2 " ] && [ "$(untracked)" = "f5 " ]'; check "no leftovers" clean_aux

echo "4. both sides moved, other writers' work in flight"
setup "$S/t4" yes yes; others; run
check "exit 0" '[ "$(rc)" = 0 ]'; check "linear history own, remote, base" '[ "$(git log --format=%s | tr "\n" " ")" = "own remote base " ]'
check "remote equals local" '[ "$(git rev-parse HEAD)" = "$(git -C ../R.git rev-parse main)" ]'
check "other session's work kept" '[ "$(staged)" = "f1 " ] && [ "$(unstaged)" = "f2 " ] && [ "$(untracked)" = "f5 " ] && [ "$(cat f1)" = "one, other" ]'; check "no leftovers" clean_aux

echo "5. incoming touches a file another writer has uncommitted"
setup "$S/t5" yes yes; others; (cd ../B && printf 'two, remote\n' > f2 && git commit -qam remote2 && git push -q origin main 2>/dev/null)
before=$(git rev-parse HEAD); run
check "exit 1" '[ "$(rc)" = 1 ]'; check "names f2" 'grep -q "^f2$" ../err'
check "HEAD unchanged" '[ "$(git rev-parse HEAD)" = "$before" ]'; check "f2 still theirs" '[ "$(cat f2)" = "two, other" ]'
check "other session's work kept" '[ "$(staged)" = "f1 " ]'; check "remote unchanged" '[ "$(git -C ../R.git log -1 --format=%s main)" = remote2 ]'; check "no leftovers" clean_aux

echo "6. this sync's commit conflicts with the remote's"
setup "$S/t6" yes no; printf 'three, mine\n' > f3; git commit -qam mine; before=$(git rev-parse HEAD); run
check "exit 1" '[ "$(rc)" = 1 ]'; check "says conflict" 'grep -q conflict ../err'
check "HEAD unchanged" '[ "$(git rev-parse HEAD)" = "$before" ]'; check "f3 still mine" '[ "$(cat f3)" = "three, mine" ]'; check "no leftovers" clean_aux

echo "7. push rejected once, then accepted"
setup "$S/t7" yes yes
printf '#!/bin/sh\n[ -e "%s/once" ] && exit 0\ntouch "%s/once"; echo "rejected for the test" >&2; exit 1\n' "$S/t7" "$S/t7" > ../R.git/hooks/pre-receive; chmod +x ../R.git/hooks/pre-receive
run
check "exit 0" '[ "$(rc)" = 0 ]'; check "retried" 'grep -q "fetching again" ../err'; check "remote equals local" '[ "$(git rev-parse HEAD)" = "$(git -C ../R.git rev-parse main)" ]'; check "no leftovers" clean_aux

echo "8. another sync holds the lock"
setup "$S/t8" yes yes; mkdir .git/sync-vault.lock; before=$(git rev-parse HEAD); run
check "exit 1" '[ "$(rc)" = 1 ]'; check "HEAD unchanged" '[ "$(git rev-parse HEAD)" = "$before" ]'; check "lock left for its owner" '[ -d .git/sync-vault.lock ]'

echo "9. a merge is in progress"
setup "$S/t9" yes yes; touch .git/MERGE_HEAD; before=$(git rev-parse HEAD); run
check "exit 1" '[ "$(rc)" = 1 ]'; check "HEAD unchanged" '[ "$(git rev-parse HEAD)" = "$before" ]'

echo "10. own commit already upstream (dropped as empty)"
setup "$S/t10" no no; (cd ../B && git pull -q 2>/dev/null; printf 'four\n' > f4 && git add f4 && git commit -qm "own, from B" && git push -q origin main 2>/dev/null)
printf 'four\n' > f4; git add f4; git commit -qm own -- f4; run
check "exit 0" '[ "$(rc)" = 0 ]'; check "HEAD equals remote" '[ "$(git rev-parse HEAD)" = "$(git -C ../R.git rev-parse main)" ]'; check "no leftovers" clean_aux

reject_always() { printf '#!/bin/sh\necho "rejected for the test" >&2; exit 1\n' > ../R.git/hooks/pre-receive; chmod +x ../R.git/hooks/pre-receive; }

echo "11. push keeps failing after the pull landed"
setup "$S/t11" yes yes; others; reject_always; run
check "exit 3" '[ "$(rc)" = 3 ]'; check "shows git's error" 'grep -q "rejected for the test" ../err'
check "says nothing was pushed" 'grep -q "nothing was pushed" ../err'; check "gives the push command" 'grep -q "^Push with: git -C .* push origin main$" ../err'
check "incoming applied, own on top" '[ "$(git log --format=%s | tr "\n" " ")" = "own remote base " ]'; check "remote unchanged" '[ "$(git -C ../R.git log -1 --format=%s main)" = remote ]'
check "other session's work kept" '[ "$(staged)" = "f1 " ] && [ "$(unstaged)" = "f2 " ] && [ "$(untracked)" = "f5 " ]'; check "no leftovers" clean_aux

echo "12. push keeps failing, nothing incoming"
setup "$S/t12" no yes; reject_always; before=$(git rev-parse HEAD); run
check "exit 1" '[ "$(rc)" = 1 ]'; check "shows git's error" 'grep -q "rejected for the test" ../err'
check "HEAD unchanged" '[ "$(git rev-parse HEAD)" = "$before" ]'; check "no leftovers" clean_aux

echo "passed $pass, failed $fail (bash $BASH_VERSION)"
