#!/usr/bin/env bash
# docstyle-lint: house-style gate for .md writes, plus a manual whole-file check.
#   hook (no args): wired as a pre-tool hook on file writes, so violations never
#     reach disk. Checks only the text being written, never the rest of the file:
#     legacy content elsewhere never blocks an unrelated edit. Speaks both payload
#     shapes it is wired into:
#       - Claude Code Write/Edit: tool_input.file_path, content or new_string.
#       - Hermes write_file/patch: tool_input.path, content or new_string.
#       - Hermes skill_manage: tool_input.operations[], each with content,
#         file_content or new_string; the target is file_path, else SKILL.md.
#     Works unchanged as a post-tool hook (same tool_input), it just reports
#     after the write.
#   manual: docstyle-lint.sh FILE...  checks whole files, any extension. Save
#     remote text (Jira, Confluence) as .txt, not .md, or the hook blocks saving
#     the very text you want to audit.
# Pattern checks live in docstyle-check.sh, shared with docstyle-lint-prose.sh.
# Exit 2 on hard findings (blocks the write; both agents read the reason from
# stderr); advisories print on 0.
set -uo pipefail
DIR="$(cd "$(dirname "$(readlink -f "$0")")" && pwd)"

if (($#)); then
  rc=0
  for f in "$@"; do
    if [ ! -f "$f" ]; then
      echo "docstyle-lint: no such file: $f" >&2; ((rc)) || rc=1; continue
    fi
    "$DIR/docstyle-check.sh" "$f" < "$f" || rc=2
  done
  exit "$rc"
fi

input=$(cat)

# exempt the style-guide sources themselves: they quote the banned words as examples
exempt() {
  case "$1" in
    */style.md|*/principles.md|*/docstyle/SKILL.md|*CATEGORIES.md) return 0 ;;
  esac
  return 1
}

if [ "$(printf '%s' "$input" | jq -r '.tool_name // empty' 2>/dev/null)" = "skill_manage" ]; then
  # Markdown the operations add; scripts and templates in other formats pass.
  text=$(printf '%s' "$input" | jq -r '
    .tool_input.operations[]?
    | select(.name != "docstyle")
    | select((.file_path // "SKILL.md") | test("\\.(md|markdown)$"))
    | (.content // .file_content // .new_string // empty)' 2>/dev/null)
  [ -n "$text" ] || exit 0
  names=$(printf '%s' "$input" | jq -r '[.tool_input.operations[]?.name] | unique | join(", ")' 2>/dev/null)
  printf '%s\n' "$text" | "$DIR/docstyle-check.sh" "skill ${names:-?} (new text)"
  exit $?
fi

file=$(printf '%s' "$input" | jq -r '.tool_input.file_path // .tool_input.path // .tool_response.filePath // empty' 2>/dev/null)

# markdown only; everything else passes silently
case "$file" in
  *.md|*.markdown) ;;
  *) exit 0 ;;
esac
exempt "$file" && exit 0

text=$(printf '%s' "$input" | jq -r '.tool_input.content // .tool_input.new_string // empty' 2>/dev/null)
[ -n "$text" ] || exit 0

printf '%s' "$text" | "$DIR/docstyle-check.sh" "$file (new text)"
