# settings.json snippets

`settings.json` stays per-context (it holds machine and org specifics); these are the shared building blocks to copy in. Spell every path with `~`: file rules resolve it against the real home, and Bash rules match literal command text, which our commands always write with `~`.

## Allow: read-only core

Claude Code runs a built-in set of read-only commands without prompting in any mode (`ls`, `cat`, `grep`, `find`, `head`, `tail`, `wc`, `stat`, `du`, `diff`, `sort`, `uniq`, `which`, `pwd`, `cd`, read-only `git` forms, ...). Don't allowlist those. Add the non-builtin tools you actually use, plus the vault git prefix rules for `/sync-vault`:

```json
"allow": [
  "Bash(rg:*)", "Bash(jq:*)", "Bash(yq:*)", "Bash(fd:*)",
  "Bash(tree:*)", "Bash(eza:*)", "Bash(bat:*)",
  "WebSearch", "WebFetch",
  "Read(//tmp/**)", "Read(//private/tmp/**)",
  "Write(//tmp/**)", "Write(//private/tmp/**)",
  "Bash(git -C ~/obsidian/<ctx> status:*)",
  "Bash(git -C ~/obsidian/<ctx> add:*)",
  "Bash(git -C ~/obsidian/<ctx> commit:*)",
  "Bash(git -C ~/obsidian/<ctx> pull:*)",
  "Bash(git -C ~/obsidian/<ctx> push:*)",
  "Bash(git -C ~/obsidian/<ctx> diff:*)",
  "Bash(git -C ~/obsidian/<ctx> log:*)"
]
```

Context-specific tool families (aws, az, kubectl, terraform, helm, gh) stay in each context's own list. When prompts pile up, run `/fewer-permission-prompts` rather than hand-curating.

## Deny: secrets

Private key material and secret stores. Deliberately narrower than `~/.ssh/**`: public keys, `authorized_keys`, `known_hosts`, and `config` stay readable for debugging. A deny rule can't be overridden interactively, only by editing settings.

```json
"deny": [
  "Read(~/.ssh/id_*)",
  "Read(~/**/*.pem)",
  "Read(~/**/*.key)",
  "Read(~/**/*.env)",
  "Read(~/**/secrets/**)",
  "Read(~/.aws/credentials)"
]
```

## Hooks: docstyle

Both run as PreToolUse, so a violation is blocked before it lands. The `.md` hook goes in every context and checks only the text being written, so older content elsewhere in a file never blocks an edit. The prose hook goes in contexts with a Jira MCP; pick the matcher for the server flavor and verify the tool names with `/mcp` before enabling.

```json
"hooks": {
  "PreToolUse": [
    {
      "matcher": "Write|Edit",
      "hooks": [
        { "type": "command",
          "command": "\"$HOME/.claude/hooks/docstyle-lint.sh\"",
          "statusMessage": "docstyle lint" }
      ]
    },
    {
      "matcher": "mcp__atlassian__(jira_add_comment|jira_create_issue|jira_update_issue)",
      "hooks": [
        { "type": "command",
          "command": "\"$HOME/.claude/hooks/docstyle-lint-prose.sh\"",
          "statusMessage": "docstyle lint (prose)" }
      ]
    },
    {
      "matcher": "Bash",
      "hooks": [
        { "type": "command",
          "command": "\"$HOME/.claude/hooks/docstyle-lint-cli.py\" \"$HOME/obsidian/<ctx>/_claude/hooks/docstyle-prose-commands.local.tsv\"" }
      ]
    }
  ]
}
```

`docstyle-lint-prose.sh` is list-driven: the matcher names the tools to gate, and `hooks/docstyle-prose-sources.tsv` (sibling to the hook) maps each tool-name regex to how its prose is extracted (`jira`, or `flat:field1,field2`). To lint context-specific tools (e.g. Azure DevOps PRs), add them to the matcher, pass a second table path as a command arg (`docstyle-lint-prose.sh "$HOME/obsidian/<ctx>/_claude/hooks/docstyle-prose-sources.local.tsv"`), and add rows to that table (name it `.local.tsv` so it never collides with the public base table). Jira tool names differ by server: sooperset/mcp-atlassian uses `jira_add_comment|jira_create_issue|jira_update_issue`; the official Atlassian server uses `addCommentToJiraIssue|createJiraIssue|editJiraIssue` (update the matcher and the table row together).

`docstyle-lint-cli.py` covers the same posts when they go out through a CLI instead of an MCP tool. It runs on every `Bash` call, parses the command, and reads the options a table names: `hooks/docstyle-prose-commands.tsv` (examples for `twg`, `slackcli`, `gh` and `git commit`, no live rows) and then the context's `docstyle-prose-commands.local.tsv`. It finds the text inline, in files, heredocs, pipes and `$(cat ...)`, costs about 0.1 s on commands that post nothing, and leaves no status message, since it runs on every command. Hermes Agent wires the same script as a `pre_tool_call` hook on `terminal`, with the overlay path as its argument.

## Hooks: SessionEnd nudges

Vault-dirty (all contexts):

```json
{ "type": "command",
  "command": "if [ -n \"$(git -C ~/obsidian/<ctx> status --porcelain 2>/dev/null)\" ]; then echo \"<ctx> vault has uncommitted changes. Run /sync-vault.\"; fi" }
```

Daily-note (work contexts; one `git log` clause per repo that counts as work):

```json
{ "type": "command",
  "command": "D=$(date +%F); if [ ! -f ~/obsidian/<ctx>/daily/$D.md ] && [ -n \"$(git -C ~/git/<org>/<repo> log --all --author=<email> --since=midnight --oneline 2>/dev/null)\" ]; then echo \"You committed today but have no daily note. Run /daily.\"; fi" }
```

## Other shared keys

```json
"autoMemoryDirectory": "~/obsidian/<ctx>/memory"
```

Model, theme, effort level, and notification settings are personal per machine and not standardized.
