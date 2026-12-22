#!/usr/bin/env bash
# Tests for hooks/docstyle-lint.sh in both payload shapes it is wired into
# (Claude Code Write/Edit, Hermes write_file/patch/skill_manage) and in manual mode.
#   usage: bin/test-docstyle-lint.sh [path/to/docstyle-lint.sh]
set -uo pipefail
HOOK="${1:-$(cd "$(dirname "$0")/../hooks" && pwd)/docstyle-lint.sh}"
EM=$'\xe2\x80\x94'   # an em-dash, spelled as bytes so this file stays lint-clean
BAD="This line has a dash $EM right here."
OK="This line is fine."
pass=0; fail=0

# check <name> <expected exit> <payload json>
check() {
  local got
  printf '%s' "$3" | "$HOOK" >/dev/null 2>&1; got=$?
  if [ "$got" = "$2" ]; then pass=$((pass + 1)); else fail=$((fail + 1)); echo "FAIL: $1 (exit $got, want $2)"; fi
}
claude() { jq -nc --arg tool "$1" --arg f "$2" --arg k "$3" --arg t "$4" '{tool_name: $tool, tool_input: {file_path: $f, ($k): $t}}'; }
hermes() { jq -nc --arg tool "$1" --arg f "$2" --arg k "$3" --arg t "$4" '{hook_event_name: "pre_tool_call", tool_name: $tool, tool_input: {path: $f, ($k): $t}}'; }
skill() { jq -nc --argjson ops "$1" '{hook_event_name: "pre_tool_call", tool_name: "skill_manage", tool_input: {operations: $ops}}'; }
op() { jq -nc --arg n "$1" --arg a "$2" --arg f "$3" --arg k "$4" --arg t "$5" '{name: $n, action: $a, ($k): $t} + (if $f == "" then {} else {file_path: $f} end)'; }

# Claude Code
check "claude Write md, em-dash"         2 "$(claude Write /tmp/n.md content "$BAD")"
check "claude Write md, clean"           0 "$(claude Write /tmp/n.md content "$OK")"
check "claude Edit md, em-dash"          2 "$(claude Edit /tmp/n.md new_string "$BAD")"
check "claude Write txt, em-dash"        0 "$(claude Write /tmp/n.txt content "$BAD")"
check "claude docstyle skill exempt"     0 "$(claude Write /x/docstyle/SKILL.md content "$BAD")"
check "claude em-dash in backticks"      0 "$(claude Write /tmp/n.md content "Use \`a $EM b\` here.")"
check "claude advisory only"             0 "$(claude Write /tmp/n.md content "A **word** in bold.")"
# Hermes file tools
check "hermes write_file md, em-dash"    2 "$(hermes write_file /tmp/n.md content "$BAD")"
check "hermes write_file md, clean"      0 "$(hermes write_file /tmp/n.md content "$OK")"
check "hermes patch md, em-dash"         2 "$(hermes patch /tmp/n.md new_string "$BAD")"
check "hermes patch py, em-dash"         0 "$(hermes patch /tmp/n.py new_string "$BAD")"
check "hermes read_file"                 0 '{"tool_name": "read_file", "tool_input": {"path": "/tmp/n.md"}}'
# Hermes skill_manage
check "skill create, em-dash"            2 "$(skill "[$(op s1 create '' content "$BAD")]")"
check "skill create, clean"              0 "$(skill "[$(op s1 create '' content "$OK")]")"
check "skill reference md, em-dash"      2 "$(skill "[$(op s1 write_file references/r.md file_content "$BAD")]")"
check "skill script py, em-dash"         0 "$(skill "[$(op s1 write_file scripts/r.py file_content "$BAD")]")"
check "skill patch, em-dash"             2 "$(skill "[$(op s1 patch '' new_string "$BAD")]")"
check "docstyle skill exempt"            0 "$(skill "[$(op docstyle patch '' new_string "$BAD")]")"
check "skill two ops, one bad"           2 "$(skill "[$(op s1 create '' content "$OK"), $(op s2 patch '' new_string "$BAD")]")"
check "skill remove_file"                0 "$(skill "[$(jq -nc '{name: "s1", action: "remove_file", file_path: "references/r.md"}')]")"
# Fail open on input it can't read
check "not json"                         0 "garbage"
check "empty stdin"                      0 ""

# Manual mode: whole files
tmp=$(mktemp -d "${TMPDIR:-/tmp}/docstyle-test.XXXXXX")
printf '%s\n' "$BAD" > "$tmp/bad.md"; printf '%s\n' "$OK" > "$tmp/ok.md"
"$HOOK" "$tmp/bad.md" >/dev/null 2>&1; [ $? = 2 ] && pass=$((pass + 1)) || { fail=$((fail + 1)); echo "FAIL: manual bad file"; }
"$HOOK" "$tmp/ok.md" >/dev/null 2>&1;  [ $? = 0 ] && pass=$((pass + 1)) || { fail=$((fail + 1)); echo "FAIL: manual clean file"; }
rm -rf "$tmp"

# Hermes keeps only the first 400 characters of stderr as the block reason
msg=$(hermes write_file "$HOME/obsidian/sa/hermes/a-long-note-name-for-testing.md" content "$BAD $(printf 'Here%ss why.' "'")" | "$HOOK" 2>&1 >/dev/null)
echo "block reason for a two-finding vault note: ${#msg} chars (Hermes keeps 400)"

echo "$pass passed, $fail failed"
[ "$fail" = 0 ]
