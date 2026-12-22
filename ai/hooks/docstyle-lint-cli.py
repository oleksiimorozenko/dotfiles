#!/usr/bin/python3
"""docstyle-lint-cli: house-style gate for prose a shell command is about to post.

docstyle-lint-prose.sh covers MCP calls. Posts made with a CLI (twg for Jira and
Confluence, slackcli for Slack) are shell commands, so this hook parses the
command that Claude Code's Bash tool and Hermes's terminal tool both send as
tool_input.command, pulls out the text the post will carry, and runs
docstyle-check.sh on it, hard rules only. Exit 2 blocks the command; the
checker's message goes back to the agent on stderr.

Tables are tab-separated, '#' comments and blank lines ignored:
    <program>  <subcommand regex>  <options>
The program matches on basename, so ~/.local/bin/twg counts. The regex must
match the subcommand words from the first one, whole words only; words that
follow an option (its value, most likely) may come first, so global options
such as "twg -o json" or "git -C repo" don't hide the subcommand. Options are
comma-separated, without the leading dashes:
    body              the option's value is the text
    @body-file        the value names a file; "-" or /dev/stdin means stdin,
                      taken from a heredoc, a here-string, "< file", or
                      printf, echo or cat earlier in the pipe
    json:fields-json  the value is JSON; strings under prose keys (summary,
                      description, title, body, text, ...) are read, ADF too
    @json:edits-file  both
    title/t           a short alias after the slash: -t value, -t=value, -tvalue,
                      or the last letter of a bundle such as -am value
The sibling docstyle-prose-commands.tsv is read first, then any tables passed
as args (a private overlay). First matching row wins.

Text it can't see passes: a variable set outside the command, a missing file,
a command substitution other than cat, a short option with no alias in the
table, a command run inside execute_code. Parse errors pass too: this is a
style lint, not a guard.
Interpreter: /usr/bin/python3, so keep to Python 3.9 syntax.
"""
import html
import json
import os
import re
import shlex
import subprocess
import sys

HERE = os.path.dirname(os.path.realpath(__file__))
CHECK = os.path.join(HERE, "docstyle-check.sh")
BASE_TABLE = os.path.join(HERE, "docstyle-prose-commands.tsv")

PUNCT = set(";&|()<>\n")
ASSIGN = re.compile(r"^([A-Za-z_][A-Za-z0-9_]*)=(.*)$", re.S)
# (?<!<) and (?!<) keep a here-string (<<<) from reading as a heredoc
HEREDOC = re.compile(r"(?<!<)<<(?!<)(-?)[ \t]*(?:'([^'\n]+)'|\"([^\"\n]+)\"|\\?([A-Za-z_][A-Za-z0-9_]*))")
PLACEHOLDER = re.compile(r"@@HEREDOC(\d+)@@")
CAT_HEREDOC = re.compile(r"\$\(\s*cat\s*<<\s*@@HEREDOC(\d+)@@\s*\)")
CAT_FILE = re.compile(r"\$\(\s*(?:cat\s+|<\s*)(?:\"([^\"]+)\"|'([^']+)'|([^\s()'\"]+))\s*\)")
VAR = re.compile(r"\$\{([A-Za-z_][A-Za-z0-9_]*)\}|\$([A-Za-z_][A-Za-z0-9_]*)")
TAG = re.compile(r"</?[A-Za-z][^<>]*>")
PROSE_KEYS = {"summary", "description", "title", "body", "text", "comment", "content",
              "message", "value", "replace", "replacement", "new", "newText", "new_text", "insert"}
WRAPPERS = {"env", "command", "exec", "time", "nohup", "builtin"}
STDIN = {"-", "/dev/stdin"}


def is_op(t):
    return t != "" and all(c in PUNCT for c in t)


def is_sep(t):
    return is_op(t) and (any(c in t for c in ";\n()") or t in ("&&", "||", "|", "&", "|&"))


def is_pipe(t):
    return "|" in t and "||" not in t


def tokenize(s):
    lex = shlex.shlex(s, posix=True, punctuation_chars=";&|()<>\n")
    # newline separates commands, so it is an operator here, not whitespace
    lex.whitespace = " \t\r"
    lex.whitespace_split = True
    return list(lex)


def segments(tokens):
    """Simple commands, each with a flag: does a pipe feed it."""
    segs, cur, piped = [], [], False
    for t in tokens:
        if is_sep(t):
            if cur:
                segs.append((cur, piped))
                cur, piped = [], is_pipe(t)
            else:
                piped = piped or is_pipe(t)
        else:
            cur.append(t)
    if cur:
        segs.append((cur, piped))
    return segs


def option_values(argv, name, short=None):
    flag, vals = "--" + name, []
    sflag = "-" + short if short else None
    for k, t in enumerate(argv):
        if t == flag or (sflag and t == sflag):
            if k + 1 < len(argv):
                vals.append(argv[k + 1])
        elif t.startswith(flag + "="):
            vals.append(t[len(flag) + 1:])
        elif sflag and t.startswith(sflag) and not t.startswith("--") and len(t) > 2:
            # -tvalue and -t=value, as pflag (gh) and getopt accept them
            v = t[2:]
            vals.append(v[1:] if v.startswith("=") else v)
        elif sflag and k + 1 < len(argv) and re.fullmatch(r"-[A-Za-z]+", t) and t.endswith(short):
            # a bundle that ends in the option, as in git commit -am "msg"
            vals.append(argv[k + 1])
    return vals


def plain_args(seg):
    """Arguments without operators and redirect targets."""
    out, skip = [], False
    for t in seg:
        if skip:
            skip = False
        elif is_op(t):
            skip = "<" in t or ">" in t
        else:
            out.append(t)
    return out


def prose_from_json(raw):
    try:
        data = json.loads(raw)
    except ValueError:
        return []
    out = []

    def walk(node, key):
        if isinstance(node, dict):
            for k, v in node.items():
                walk(v, k)
        elif isinstance(node, list):
            for v in node:
                walk(v, key)
        elif isinstance(node, str) and key in PROSE_KEYS:
            out.append(node)

    walk(data, None)
    return out


def normalize(text):
    """HTML bodies (twg's default format) to text the checker reads, code kept as code."""
    if TAG.search(text):
        text = re.sub(r"(?is)<pre\b[^>]*>(.*?)</pre>", lambda m: "\n```\n%s\n```\n" % m.group(1), text)
        text = re.sub(r"(?is)<code\b[^>]*>(.*?)</code>",
                      lambda m: "`%s`" % m.group(1).replace("`", "").replace("\n", " "), text)
        text = re.sub(r"(?i)<br\s*/?>|</(?:p|li|h[1-6]|div|tr)>", "\n", text)
        text = TAG.sub("", text)
    # entities too, or &mdash; would slip past the em-dash rule
    return html.unescape(text)


def load_tables(paths):
    rows = []
    for path in paths:
        try:
            with open(os.path.expanduser(path), encoding="utf-8") as f:
                lines = f.read().splitlines()
        except OSError:
            continue
        for line in lines:
            if not line.strip() or line.lstrip().startswith("#"):
                continue
            cols = [c.strip() for c in line.split("\t") if c.strip()]
            if len(cols) != 3:
                continue
            try:
                rx = re.compile(r"(?:%s)(?=\s|$)" % cols[1])
            except re.error:
                continue
            rows.append((cols[0], rx, [o.strip() for o in cols[2].split(",") if o.strip()]))
    return rows


class Scan:
    def __init__(self, rows, cwd):
        self.rows = rows
        self.progs = {r[0] for r in rows}
        self.cwd = cwd
        self.bodies, self.vars, self.found, self.notes = [], {}, [], []

    def strip_heredocs(self, cmd):
        """Swap heredoc bodies for placeholders: shlex can't read them, and an
        apostrophe in the text would look like an open quote."""
        lines, out, i = cmd.split("\n"), [], 0
        while i < len(lines):
            pending = []

            def repl(m):
                pending.append((m.group(1) == "-", m.group(2) or m.group(3) or m.group(4)))
                return "<< @@HEREDOC%d@@" % (len(self.bodies) + len(pending) - 1)

            out.append(HEREDOC.sub(repl, lines[i]))
            i += 1
            for dash, delim in pending:
                body = []
                while i < len(lines):
                    line = lines[i]
                    i += 1
                    if (line.lstrip("\t") if dash else line) == delim:
                        break
                    body.append(line)
                self.bodies.append("\n".join(body))
        return "\n".join(out)

    def body(self, n):
        n = int(n)
        return self.bodies[n] if n < len(self.bodies) else ""

    def resolve(self, s):
        s = VAR.sub(lambda m: self.vars.get(m.group(1) or m.group(2),
                                            os.environ.get(m.group(1) or m.group(2), m.group(0))), s)
        s = CAT_HEREDOC.sub(lambda m: self.body(m.group(1)), s)
        s = CAT_FILE.sub(lambda m: self.read(m.group(1) or m.group(2) or m.group(3)), s)
        return PLACEHOLDER.sub(lambda m: self.body(m.group(1)), s)

    def read(self, path):
        p = os.path.expanduser(path.strip())
        if not p:
            return ""
        if not os.path.isabs(p):
            p = os.path.join(self.cwd, p)
        try:
            with open(p, encoding="utf-8", errors="replace") as f:
                return f.read(1000000)
        except OSError:
            self.notes.append("can't read %s" % path)
            return ""

    def redirects(self, seg):
        out = []
        for k, t in enumerate(seg[:-1]):
            nxt = seg[k + 1]
            if t in ("<<", "<<<"):
                out.append(self.resolve(nxt))
            elif t == "<":
                out.append(self.read(self.resolve(nxt)))
        return out

    def stdin(self, argv, upstream):
        out = self.redirects(argv)
        if upstream:
            out += self.redirects(upstream)
            args = plain_args(upstream)
            while args and (ASSIGN.match(args[0]) or args[0] in WRAPPERS):
                args.pop(0)
            head, args = (os.path.basename(args[0]), args[1:]) if args else ("", [])
            if head == "printf":
                if len(args) > 1 and "%" in args[0]:
                    out += [self.resolve(a) for a in args[1:]]
                elif args:
                    out.append(self.resolve(args[0]).replace("\\n", "\n"))
            elif head == "echo":
                while args and re.fullmatch(r"-[neE]+", args[0]):
                    args.pop(0)
                out.append(" ".join(self.resolve(a) for a in args))
            elif head == "cat":
                out += [self.read(self.resolve(a)) for a in args if not a.startswith("-")]
        return "\n".join(o for o in out if o)

    def scan(self, cmd, depth=0):
        if depth > 3:
            return
        tokens = tokenize(self.strip_heredocs(cmd).replace("\\\n", " "))
        for t in tokens:
            m = ASSIGN.match(t)
            if m:
                self.vars[m.group(1)] = m.group(2)
        segs = segments(tokens)
        for i, (seg, piped) in enumerate(segs):
            self.segment(seg, segs[i - 1][0] if piped and i > 0 else None, depth)

    def segment(self, seg, upstream, depth):
        k = 0
        while k < len(seg) and (ASSIGN.match(seg[k]) or seg[k] in WRAPPERS):
            k += 1
        if k >= len(seg):
            return
        head, rest = os.path.basename(seg[k]), seg[k + 1:]
        if head == "cd":
            if rest and not is_op(rest[0]):
                self.cwd = os.path.join(self.cwd, os.path.expanduser(rest[0]))
            return
        if head == "read":
            # read -r -d '' VAR <<'EOF' ... keeps the text in VAR for a later printf
            names = [w for w in plain_args(rest) if w and not w.startswith("-")]
            texts = self.redirects(rest)
            if names and texts:
                self.vars[names[-1]] = texts[0]
            return
        if head in ("bash", "sh", "zsh"):
            for j, w in enumerate(rest[:-1]):
                if re.fullmatch(r"-[A-Za-z]*c[A-Za-z]*", w):
                    self.scan(rest[j + 1], depth + 1)
                    return
        if head == "eval":
            self.scan(" ".join(plain_args(rest)), depth + 1)
            return
        # anywhere in the command, so xargs, env options and the like don't hide it
        for j in range(k, len(seg)):
            if not is_op(seg[j]) and os.path.basename(seg[j]) in self.progs:
                self.invocation(seg[j:], upstream)
                return

    def invocation(self, argv, upstream):
        prog = os.path.basename(argv[0])
        # Non-option words, each flagged when it follows an option (probably that
        # option's value). Matching may start after such words only, so
        # "twg -o json jira ..." and "git -C repo commit" match while
        # "git log --grep commit" doesn't.
        words, after_opt, prev_opt = [], [], False
        for w in argv[1:]:
            if is_op(w):
                prev_opt = False
            elif w.startswith("-"):
                prev_opt = "=" not in w
            else:
                words.append(w)
                after_opt.append(prev_opt)
                prev_opt = False
        starts = [0]
        for i, flag in enumerate(after_opt):
            if not flag:
                break
            starts.append(i + 1)
        for rprog, rx, opts in self.rows:
            m = None
            if rprog == prog:
                for i in starts:
                    m = rx.match(" ".join(words[i:]))
                    if m:
                        break
            if not m:
                continue
            texts = []
            for spec in opts:
                is_file = spec.startswith("@")
                spec = spec.lstrip("@")
                is_json = spec.startswith("json:")
                name = spec[5:] if is_json else spec
                name, _, short = name.partition("/")
                for v in option_values(argv, name, short or None):
                    if is_file:
                        raw = self.stdin(argv, upstream) if v in STDIN else self.read(self.resolve(v))
                    else:
                        raw = self.resolve(v)
                    texts += prose_from_json(raw) if is_json else [raw]
            texts = [normalize(t) for t in texts if t and t.strip()]
            if texts:
                self.found.append(("%s %s" % (prog, m.group(0).strip()), texts))
            return


def main():
    try:
        payload = json.loads(sys.stdin.read() or "{}")
    except ValueError:
        return 0
    ti = payload.get("tool_input") if isinstance(payload, dict) else None
    if not isinstance(ti, dict):
        return 0
    cmd = ti.get("command")
    if not isinstance(cmd, str) or not cmd.strip():
        return 0
    rows = load_tables([BASE_TABLE] + sys.argv[1:])
    # cheap exit for the many commands that post nothing
    if not rows or not any(r[0] in cmd for r in rows):
        return 0
    if not os.access(CHECK, os.X_OK):
        sys.stderr.write("docstyle-lint-cli: checker not found at %s; skipping\n" % CHECK)
        return 0
    scan = Scan(rows, ti.get("workdir") or payload.get("cwd") or os.getcwd())
    try:
        scan.scan(cmd)
    except ValueError as e:
        sys.stderr.write("docstyle-lint-cli: can't parse the command (%s); skipping\n" % e)
        return 0
    blocks = []
    for label, texts in scan.found:
        p = subprocess.run([CHECK, label, "hard-only"], input="\n".join(texts),
                           capture_output=True, text=True, timeout=8)
        if p.returncode == 2:
            blocks.append(p.stderr)
    if scan.notes:
        sys.stderr.write("docstyle-lint-cli: %s\n" % "; ".join(scan.notes))
    if blocks:
        sys.stderr.write("".join(blocks))
        return 2
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as e:  # a broken lint must not stop the command
        sys.stderr.write("docstyle-lint-cli: skipped after an error: %r\n" % e)
        sys.exit(0)
