#!/usr/bin/python3
"""Tests for hooks/docstyle-lint-cli.py, in the Claude Code Bash and Hermes terminal payload shapes.
    usage: bin/test-docstyle-lint-cli.py [TABLE]
TABLE defaults to a fixture with the rows the base table lists as examples."""
import json
import os
import subprocess
import sys
import tempfile
import time

HOOK = os.path.join(os.path.dirname(os.path.realpath(__file__)), "..", "hooks", "docstyle-lint-cli.py")
EM = "\u2014"  # an em-dash, escaped so this file stays lint-clean
BAD = "Deploys finished %s all green." % EM
OK = "Deploys finished, all green."
FIXTURE = "\n".join([
    "twg\tjira workitem comment (create|update)\tbody,@body-file",
    "twg\tjira workitem (create|update)\tsummary,description,@description-file,comment,json:fields-json,@json:fields-json-input",
    "twg\tconfluence (content|page) (create|update)\ttitle,body,@body-file,json:edits,@json:edits-file",
    "twg\tconfluence (content|page) (comments|comment) (create|reply|update)\tbody,@body-file",
    "slackcli\tmessages (send|draft|edit|schedule)\tmessage,@message-file",
    "gh\t(pr|issue) (create|edit|comment)\ttitle/t,body/b,@body-file/F",
    "gh\tpr review\tbody/b,@body-file/F",
    "git\tcommit\tmessage/m,@file/F",
]) + "\n"

tmp = tempfile.mkdtemp(prefix="docstyle-cli-test.", dir=os.environ.get("TMPDIR"))
table = sys.argv[1] if len(sys.argv) > 1 else os.path.join(tmp, "table.tsv")
if len(sys.argv) == 1:
    with open(table, "w") as f:
        f.write(FIXTURE)
for name, text in (("bad.txt", BAD), ("ok.txt", OK),
                   ("adf.json", json.dumps({"description": {"type": "doc", "content": [
                       {"type": "paragraph", "content": [{"type": "text", "text": BAD}]}]}}))):
    with open(os.path.join(tmp, name), "w") as f:
        f.write(text)
bad_file, ok_file, adf_file = (os.path.join(tmp, n) for n in ("bad.txt", "ok.txt", "adf.json"))


def hermes(cmd, workdir=None):
    ti = {"command": cmd}
    if workdir:
        ti["workdir"] = workdir
    return {"hook_event_name": "pre_tool_call", "tool_name": "terminal", "tool_input": ti, "cwd": "/"}


def claude(cmd):
    return {"tool_name": "Bash", "tool_input": {"command": cmd, "description": "test"}, "cwd": tmp}


def run(payload):
    data = payload if isinstance(payload, str) else json.dumps(payload)
    p = subprocess.run([HOOK, table], input=data, capture_output=True, text=True, timeout=20)
    return p.returncode, p.stderr


C = "twg jira workitem comment create --id PROJ-1"
S = "slackcli messages draft --recipient-id=@me"
cases = [
    # twg: inline, files, formats
    ("comment --body, em-dash", 2, hermes("%s --body '%s'" % (C, BAD))),
    ("comment --body, clean", 0, hermes("%s --body '%s'" % (C, OK))),
    ("comment --body=, em-dash", 2, hermes("%s --body='%s'" % (C, BAD))),
    ("comment ' -- ' as a dash", 2, hermes("%s --body 'a -- b'" % C)),
    ("comment --body-file, absolute", 2, hermes("%s --body-file %s" % (C, bad_file))),
    ("comment --body-file, clean", 0, hermes("%s --body-file %s" % (C, ok_file))),
    ("comment --body-file, relative to workdir", 2, hermes("%s --body-file bad.txt" % C, workdir=tmp)),
    ("comment --body-file, after cd", 2, hermes("cd %s && %s --body-file bad.txt" % (tmp, C))),
    ("comment --body-file, missing file", 0, hermes("%s --body-file /nonexistent/x.md" % C)),
    ("HTML entity &mdash;", 2, hermes("%s --body '<p>Done &mdash; green</p>'" % C)),
    ("HTML <code> example", 0, hermes("%s --body '<p>Use <code>a %s b</code> here</p>'" % (C, EM))),
    ("markdown backtick example", 0, hermes("%s --body-format markdown --body 'Use `a %s b` here'" % (C, EM))),
    ("soft finding only", 0, hermes("%s --body 'A **word** in bold.'" % C)),
    ("create --summary", 2, hermes("twg jira workitem create --space PROJ --type Task --summary '%s'" % BAD)),
    ("create --description-file", 2, hermes("twg jira workitem create --space PROJ --description-file %s" % bad_file)),
    ("create --fields-json ADF", 2, hermes("twg jira workitem create --space PROJ --fields-json '%s'" % open(adf_file).read())),
    ("create --fields-json-input ADF", 2, hermes("twg jira workitem create --space PROJ --fields-json-input %s" % adf_file)),
    ("update --comment", 2, hermes("twg jira workitem update --id PROJ-1 --comment '%s'" % BAD)),
    ("global options first", 2, hermes("twg -o json --profile default jira workitem comment create --id PROJ-1 --body '%s'" % BAD)),
    ("env assignment prefix", 2, hermes("TWG_AGENT_DEFAULTS=1 %s --body '%s'" % (C, BAD))),
    ("program by path", 2, hermes("~/.local/bin/%s --body '%s'" % (C, BAD))),
    ("read command, search text", 0, hermes("twg jira workitem search '%s'" % BAD)),
    ("read command, get", 0, hermes("twg jira workitem get PROJ-1")),
    ("create-bulk is not create", 0, hermes("twg jira workitem create-bulk --summary '%s'" % BAD)),
    ("confluence create --title", 2, hermes("twg confluence content create --space X --title '%s' --body ok" % BAD)),
    ("confluence page alias update", 2, hermes("twg confluence page update 123 --body-file %s" % bad_file)),
    ("confluence --edits JSON", 2, hermes("twg confluence content update 123 --edits '[{\"replace\": \"%s\"}]'" % BAD)),
    ("confluence comment reply", 2, hermes("twg confluence content comments reply --comment-id 9 --body '%s'" % BAD)),
    # slackcli: inline, stdin in its several forms
    ("slack draft --message", 2, hermes("%s --message '%s'" % (S, BAD))),
    ("slack send --message", 2, hermes("slackcli messages send --recipient-id=@me --message '%s'" % BAD)),
    ("slack edit, clean", 0, hermes("slackcli messages edit --permalink https://x/p1 --message '%s'" % OK)),
    ("slack heredoc", 2, hermes("%s --message-file - <<'MSG'\n%s\nMSG" % (S, BAD))),
    ("slack heredoc, clean with apostrophes", 0, hermes("%s --message-file - <<'MSG'\nThe deploy's done and the team's signed off.\nMSG" % S)),
    ("slack heredoc, --message-file=-", 2, hermes("%s --message-file=- <<EOF\n%s\nEOF" % (S, BAD))),
    ("slack here-string", 2, hermes("%s --message-file - <<< '%s'" % (S, BAD))),
    ("slack < file", 2, hermes("%s --message-file - < %s" % (S, bad_file))),
    ("slack printf pipe", 2, hermes("printf '%%s\\n' '%s' | %s --message-file -" % (BAD, S))),
    ("slack printf of a variable", 2, hermes("TEXT='%s'; printf '%%s' \"$TEXT\" | %s --message-file -" % (BAD, S))),
    ("slack echo pipe", 2, hermes("echo '%s' | %s --message-file -" % (BAD, S))),
    ("slack cat pipe", 2, hermes("cat %s | %s --message-file -" % (bad_file, S))),
    ("slack read -d '' heredoc", 2, hermes("read -r -d '' MSG <<'EOF'\n%s\nEOF\nprintf '%%s' \"$MSG\" | %s --message-file -" % (BAD, S))),
    ("slack $(cat heredoc)", 2, hermes("%s --message \"$(cat <<'EOF'\n%s\nEOF\n)\"" % (S, BAD))),
    ("slack $(cat file)", 2, hermes("%s --message \"$(cat %s)\"" % (S, bad_file))),
    # gh: titles, bodies, comments, reviews, long and short options
    ("gh pr create --title", 2, hermes("gh pr create --title '%s' --body '%s'" % (BAD, OK))),
    ("gh pr create --body", 2, hermes("gh pr create --title '%s' --body '%s'" % (OK, BAD))),
    ("gh pr create, clean", 0, hermes("gh pr create --title '%s' --body '%s'" % (OK, OK))),
    ("gh pr create -t", 2, hermes("gh pr create -t '%s' -b '%s'" % (BAD, OK))),
    ("gh pr create -b", 2, hermes("gh pr create -t '%s' -b '%s'" % (OK, BAD))),
    ("gh short option, attached value", 2, hermes("gh pr create -t'%s'" % BAD)),
    ("gh short option, = value", 2, hermes("gh pr create -t='%s'" % BAD)),
    ("gh pr create --body-file", 2, hermes("gh pr create -t ok --body-file %s" % bad_file)),
    ("gh pr create -F", 2, hermes("gh pr create -t ok -F %s" % bad_file)),
    ("gh pr create -F - heredoc", 2, hermes("gh pr create -t ok -F - <<'EOF'\n%s\nEOF" % BAD)),
    ("gh pr create, other repo", 2, hermes("gh pr create -R org/repo --base main -t '%s'" % BAD)),
    ("gh pr edit --title", 2, hermes("gh pr edit 12 --title '%s'" % BAD)),
    ("gh issue create -t", 2, hermes("gh issue create -t '%s' -b ok" % BAD)),
    ("gh issue edit --body", 2, hermes("gh issue edit 7 --body '%s'" % BAD)),
    ("gh issue comment -b", 2, hermes("gh issue comment 7 -b '%s'" % BAD)),
    ("gh pr comment --body-file", 2, hermes("gh pr comment 12 --body-file %s" % bad_file)),
    ("gh pr review -b", 2, hermes("gh pr review 12 --approve -b '%s'" % BAD)),
    ("gh pr view", 0, hermes("gh pr view 12 --json title,body")),
    ("gh pr list --search", 0, hermes("gh pr list --search '%s'" % BAD)),
    ("gh pr merge --subject (commit message)", 0, hermes("gh pr merge 12 --squash --subject '%s'" % BAD)),
    ("gh issue create, title in a mention", 0, hermes("echo \"gh issue create -t '%s'\"" % BAD)),
    # git commit: one-liners, bundles, files, heredocs, global options
    ("git commit -m", 2, hermes("git commit -m 'fix: handle the cache %s avoid stale reads'" % EM)),
    ("git commit -m, clean", 0, hermes("git commit -m 'fix: handle the cache and avoid stale reads'")),
    ("git commit -am bundle", 2, hermes("git commit -am '%s'" % BAD)),
    ("git commit, second -m", 2, hermes("git commit -m 'fix: cache' -m '%s'" % BAD)),
    ("git commit --message=", 2, hermes("git commit --message='%s'" % BAD)),
    ("git commit -F file", 2, hermes("git commit -F %s" % bad_file)),
    ("git commit -F - heredoc", 2, hermes("git commit -F - <<'EOF'\n%s\nEOF" % BAD)),
    ("git commit -m $(cat heredoc)", 2, hermes("git commit -m \"$(cat <<'EOF'\n%s\nEOF\n)\"" % BAD)),
    ("git -C path commit", 2, hermes("git -C ~/obsidian/sa commit -m '%s'" % BAD)),
    ("git -c key=value commit", 2, hermes("git -c core.editor=true commit -m '%s'" % BAD)),
    ("git commit with pathspec", 0, hermes("git commit -m 'docs: fix typo' -- README.md")),
    ("git commit --amend --no-edit", 0, hermes("git commit --amend --no-edit")),
    ("git log --grep commit", 0, hermes("git log -F --grep commit '%s'" % BAD)),
    ("git tag -m (not a commit)", 0, hermes("git tag -a v1 -m '%s'" % BAD)),
    ("cd into a git path", 0, hermes("cd ~/git/oleksiimorozenko/dotfiles && git status")),
    ("slack global option first", 2, hermes("slackcli --workspace sa messages draft --message '%s'" % BAD)),
    ("search text naming a write subcommand", 0, hermes("twg jira workitem search comment create '%s'" % BAD)),
    # launchers, layout, mentions
    ("bash -c", 2, hermes("bash -c \"%s --body '%s'\"" % (C, BAD))),
    ("second line of the command", 2, hermes("cd /tmp\n%s --body '%s'" % (C, BAD))),
    ("after a comment line", 2, hermes("# post the comment\n%s --body '%s'" % (C, BAD))),
    ("mentioned in echo", 0, hermes("echo \"%s --body '%s'\"" % (C, BAD))),
    ("mentioned in a grep pattern", 0, hermes("grep -rn \"%s --message '%s'\" ." % (S, BAD))),
    ("not in the table", 0, hermes("glab mr create --description '%s'" % BAD)),
    # Claude Code shape and fail-open input
    ("claude Bash, em-dash", 2, claude("%s --body '%s'" % (C, BAD))),
    ("claude Bash, clean", 0, claude("%s --body '%s'" % (C, OK))),
    ("claude Bash, relative file in cwd", 2, claude("%s --body-file bad.txt" % C)),
    ("claude Bash, gh pr create -t", 2, claude("gh pr create -t '%s' -b ok" % BAD)),
    ("no command field", 0, {"tool_name": "read_file", "tool_input": {"path": "/tmp/x.md"}}),
    ("unbalanced quote", 0, hermes("%s --body \"%s" % (C, BAD))),
    ("not json", 0, "garbage"),
    ("empty stdin", 0, ""),
]

passed = failed = 0
for name, want, payload in cases:
    got, err = run(payload)
    if got == want:
        passed += 1
    else:
        failed += 1
        print("FAIL: %s (exit %d, want %d) %s" % (name, got, want, err.strip()[:200]))

got, err = run(hermes("%s --message-file - <<'MSG'\n%s Here%ss why.\nMSG" % (S, BAD, "'")))
print("block reason for a two-finding Slack draft: %d chars (Hermes keeps 400), label ok: %s"
      % (len(err), "slackcli messages draft" in err))
t0 = time.time()
for _ in range(10):
    run(hermes("ls -la ~/obsidian/sa"))
print("plain command, no CLI: %.0f ms per call" % ((time.time() - t0) * 100))
print("%d passed, %d failed" % (passed, failed))
sys.exit(1 if failed else 0)
