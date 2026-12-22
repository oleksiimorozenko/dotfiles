#!/usr/bin/env python3
"""Keep secrets and private markers out of this public repo.

Entry point for the pre-commit and pre-push hooks in this folder, plus two audit modes:

  publish-scan.py pre-commit            staged changes
  publish-scan.py pre-push REMOTE URL   commits being pushed (ref lines on stdin), messages included
  publish-scan.py tree                  tracked files as they are on disk, plus untracked ones
  publish-scan.py history               every commit reachable from HEAD

Two checks. gitleaks finds secrets. A private list of regexes finds content that identifies a
workplace or a person (hostnames, ticket keys, account IDs, colleagues). The list lives outside
this repo, since the list itself would publish what it guards: `git config publish.markers <file>`
points at it (bootstrap.sh sets it from the vault). One Python regex per line, `#` comments,
`(?i)` at the start for case-insensitive. Without a list the marker check is skipped with a
warning; without gitleaks the hook blocks, because a public repo has no second chance.

pre-commit catches a problem before it enters history; pre-push is the gate, since it also sees
commits made with --no-verify or on another machine, and their messages. `git push --no-verify`
remains the deliberate override.
"""
import os
import re
import shutil
import subprocess
import sys
import tempfile

MAX_FILE = 2 * 1024 * 1024


def run(args, **kw):
    return subprocess.run(args, capture_output=True, text=True, errors="replace", **kw)


def git(*args):
    r = run(["git", *args])
    if r.returncode != 0:
        raise RuntimeError(f"git {' '.join(args)}: {r.stderr.strip()}")
    return r.stdout


def load_markers():
    path = run(["git", "config", "--get", "publish.markers"]).stdout.strip()
    path = os.path.expanduser(path) if path else ""
    if not path or not os.path.isfile(path):
        why = f"{path} not found" if path else "git config publish.markers is not set"
        print(f"publish-scan: marker check skipped ({why}); gitleaks still runs.", file=sys.stderr)
        return []
    markers = []
    with open(path, encoding="utf-8") as fh:
        for n, line in enumerate(fh, 1):
            line = line.rstrip("\n")
            if not line.strip() or line.lstrip().startswith("#"):
                continue
            try:
                markers.append((n, re.compile(line)))
            except re.error as exc:
                print(f"publish-scan: {path}:{n} is not a valid regex ({exc}); fix the list.", file=sys.stderr)
                sys.exit(1)
    return markers


def scan_text(markers, where, text, findings):
    for n, rx in markers:
        m = rx.search(text)
        if m:
            findings.append(f"{where}: marker list line {n} matched '{m.group(0)}'")


def added_lines(diff_text, findings, markers, label=""):
    """Scan the + lines of a -U0 diff (git diff or git log -p), with file and line numbers."""
    path, line_no, commit = "?", 0, label
    for line in diff_text.splitlines():
        if line.startswith("\x1ecommit "):
            commit = line.split(" ", 1)[1]
        elif line.startswith("+++ "):
            path = line[6:] if line.startswith("+++ b/") else line[4:]
        elif line.startswith("@@"):
            m = re.search(r"\+(\d+)", line)
            line_no = int(m.group(1)) if m else 0
        elif line.startswith("+"):
            prefix = f"{commit} " if commit else ""
            scan_text(markers, f"{prefix}{path}:{line_no}", line[1:], findings)
            line_no += 1


def gitleaks(args, findings):
    exe = shutil.which("gitleaks")
    if not exe:
        findings.append("gitleaks is not installed, so secrets can't be checked; install it "
                        "(brew install gitleaks) or push with --no-verify knowingly")
        return
    r = run([exe, *args, "--no-banner", "--redact", "-v", "--exit-code", "3"])
    if r.returncode == 3:
        out = r.stdout + r.stderr
        keep = [l.strip() for l in out.splitlines() if re.match(r"\s*(RuleID|File|Line|Commit):", l)]
        findings.append("gitleaks found secrets:\n    " + "\n    ".join(keep))
    elif r.returncode != 0:
        findings.append(f"gitleaks failed (exit {r.returncode}): {(r.stderr or r.stdout).strip()[-300:]}")


def push_ranges(remote):
    """(rev-list args, gitleaks --log-opts) for each ref being pushed; deletions skipped."""
    ranges = []
    for line in sys.stdin:
        parts = line.split()
        if len(parts) != 4:
            continue
        _lref, lsha, _rref, rsha = parts
        if set(lsha) == {"0"}:
            continue
        known = set(rsha) != {"0"} and run(["git", "cat-file", "-e", rsha + "^{commit}"]).returncode == 0
        if known:
            ranges.append(([f"{rsha}..{lsha}"], f"{rsha}..{lsha}"))
        else:
            # A new branch, or a remote tip never fetched: everything the remote doesn't have yet.
            ranges.append(([lsha, "--not", f"--remotes={remote}"], f"{lsha} --not --remotes={remote}"))
    return ranges


def scan_commits(rev_args, markers, findings):
    for entry in git("log", "--format=%h%x1f%B%x1e", *rev_args).split("\x1e"):
        if "\x1f" in entry:
            sha, msg = entry.strip("\n").split("\x1f", 1)
            scan_text(markers, f"{sha} commit message", msg, findings)
    added_lines(git("log", "-p", "-U0", "--no-color", "--no-ext-diff", "--format=%x1ecommit %h", *rev_args),
                findings, markers)
    for p in set(git("log", "--name-only", "--diff-filter=ACR", "--format=", *rev_args).split()):
        scan_text(markers, f"path {p}", p, findings)


def main():
    mode = sys.argv[1] if len(sys.argv) > 1 else ""
    root = git("rev-parse", "--show-toplevel").strip()
    os.chdir(root)
    markers = load_markers()
    findings = []
    if mode == "pre-commit":
        added_lines(git("diff", "--cached", "-U0", "--no-color", "--no-ext-diff"), findings, markers)
        for p in git("diff", "--cached", "--name-only", "--diff-filter=ACR").split("\n"):
            if p:
                scan_text(markers, f"path {p}", p, findings)
        gitleaks(["git", "--pre-commit", "--staged", root], findings)
    elif mode == "pre-push":
        remote = sys.argv[2] if len(sys.argv) > 2 else "origin"
        for rev_args, log_opts in push_ranges(remote):
            if git("rev-list", "--max-count=1", *rev_args).strip():
                scan_commits(rev_args, markers, findings)
                gitleaks(["git", f"--log-opts={log_opts}", root], findings)
    elif mode == "tree":
        files = [f for f in (git("ls-files", "-z") + git("ls-files", "-z", "--others", "--exclude-standard")).split("\0")
                 if f and os.path.isfile(f)]
        with tempfile.TemporaryDirectory() as tmp:
            for f in files:
                scan_text(markers, f"path {f}", f, findings)
                if os.path.getsize(f) > MAX_FILE:
                    continue
                with open(f, "rb") as fh:
                    data = fh.read()
                if b"\0" in data:
                    continue
                for i, line in enumerate(data.decode("utf-8", "replace").splitlines(), 1):
                    scan_text(markers, f"{f}:{i}", line, findings)
                dest = os.path.join(tmp, f)
                os.makedirs(os.path.dirname(dest), exist_ok=True)
                shutil.copyfile(f, dest)
            # Only what git would publish: ignored files (local config, caches) stay out of the scan.
            gitleaks(["dir", tmp], findings)
            findings = [x.replace(tmp + "/", "") for x in findings]
    elif mode == "history":
        scan_commits(["HEAD"], markers, findings)
        gitleaks(["git", root], findings)
    else:
        print(__doc__, file=sys.stderr)
        return 2
    if findings:
        what = {"pre-commit": "Commit blocked", "pre-push": "Push blocked"}.get(mode, "Findings")
        print(f"publish-scan: {what}. This repo is public; fix these first:", file=sys.stderr)
        for f in findings:
            print(f"  - {f}", file=sys.stderr)
        if mode in ("pre-commit", "pre-push"):
            print("Override deliberately with --no-verify only if every finding is a false positive.",
                  file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except RuntimeError as exc:
        # A scan that can't run must not wave a publish through.
        print(f"publish-scan: could not scan ({exc}); blocking.", file=sys.stderr)
        sys.exit(1)
