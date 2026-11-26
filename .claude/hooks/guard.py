#!/usr/bin/env python3
"""Parc Fermé guard: a PreToolUse hook for Claude Code (Bash, Edit, Write, MultiEdit, NotebookEdit).

The repository owner's rules, enforced for every agent and subagent in this repository:

  DENY   git commit, push, tag, merge, rebase, cherry-pick, am, revert, --no-verify, hook config.
         Only the owner commits, and only from their own terminal.
  ASK    any deletion (rm, rmdir, unlink, find -delete, git rm/clean/reset/restore/checkout --,
         branch delete, stash drop, python/node file removal) inside the repository.
  ASK    any write to a Markdown file, PLAN.md, BUILD_PROMPT*.md, CLAUDE.md, docs/**, .claude/**
         or .git/**, by any tool, including shell redirection, sed -i, cp, mv, tee, python.
  DENY   Edit/Write on anything under .git/.
  DENY   rm, write tools (cp, mv, tee, ...), permission changes, sed -i and output redirection
         that target a path outside the repository, except the OS temp directory.
  ASK    other shell commands that name a path outside the repository (except temp).
  ALLOW  everything else inside the repository, and scratch files in the temp directory.

Not covered: key=value or --flag=path arguments (dd of=...), paths written inside interpreter
code (python -c, scripts), and the PowerShell tool. Those can still write outside the repository.

"ask" shows the owner a permission prompt. An agent that is refused or asked must say exactly what
it wants to change and why, then wait. This is a guardrail against mistakes and over-eager agents,
not a defence against deliberate obfuscation; the git hooks and the owner's review are the rest.
The script fails closed: an internal error becomes "ask".
"""

from __future__ import annotations

import json
import os
import re
import shlex
import sys
import tempfile
from pathlib import Path

REPO = Path(os.environ.get("CLAUDE_PROJECT_DIR") or Path(__file__).resolve().parents[2]).resolve()
TEMP_DIRS = [Path(tempfile.gettempdir()).resolve()]

SKIP_PARTS = {".venv", "node_modules", ".pytest_cache", ".ruff_cache", "__pycache__"}
GIT_DENY = {
    "commit", "push", "tag", "merge", "rebase", "cherry-pick", "am", "commit-tree", "revert",
    "filter-branch", "update-ref", "replace", "notes", "bisect",
}
GIT_ASK = {
    "rm", "clean", "reset", "restore", "mv", "apply", "pull", "gc", "prune", "reflog",
    "worktree", "submodule", "remote", "fetch",
}
GIT_READ = {
    "status", "diff", "log", "show", "blame", "ls-files", "ls-tree", "rev-parse", "describe",
    "shortlog", "grep", "cat-file", "add", "config", "branch", "stash", "checkout", "switch",
    "init", "check-ignore", "version", "help", "var", "whatchanged", "rev-list", "name-rev",
}
DELETE_CMDS = {"rm", "rmdir", "unlink", "shred", "srm", "trash", "rip"}
STRICT_READONLY = {
    "cat", "head", "tail", "less", "more", "ls", "grep", "egrep", "fgrep", "rg", "wc", "diff", "cmp",
    "stat", "file", "pwd", "echo", "printf", "true", "false", "test", "[", "which", "date", "tree",
    "du", "df", "sort", "uniq", "cut", "tr", "awk", "basename", "dirname", "realpath", "readlink",
    "jq", "column", "nl", "od", "md5", "shasum", "sha256sum", "cd", "find", "sed", "git", "type",
    "sleep", "wait", "read", "export", "set", "unset", "alias", "ps", "id", "whoami", "uname",
}
NEUTRAL = {"make", "uv", "npm", "npx", "pnpm", "yarn", "pytest", "ruff", "mypy", "tsx", "pip", "cargo", "tsc"}
INTERPRETERS = {"python", "python3", "node", "ruby", "perl", "php", "osascript", "deno", "bun"}
WRITE_TOOLS = {"cp", "mv", "install", "ln", "rsync", "tee", "truncate", "dd", "touch", "patch", "tar", "unzip", "zip"}
PERM_TOOLS = {"chmod", "chown", "chflags", "xattr", "chgrp", "setfile"}
DELETE_API = re.compile(
    r"os\.remove|os\.unlink|os\.rmdir|shutil\.rmtree|rmtree|\.unlink\(|\.rmdir\(|send2trash|"
    r"fs\.rm|fs\.unlink|fs\.rmdir|rimraf|FileUtils\.rm|File\.delete"
)
WRITE_API = re.compile(
    r"open\([^)]*['\"][wax+]|write_text|write_bytes|\.write\(|writeFile|appendFile|"
    r"os\.rename|os\.replace|shutil\.(copy|move)|\.rename\(|\.replace\(|File\.write"
)
PATH_TOKEN = re.compile(r"[\w@%+=:,./~\-*]+")


def emit(decision: str, reason: str) -> None:
    print(json.dumps({"hookSpecificOutput": {
        "hookEventName": "PreToolUse",
        "permissionDecision": decision,
        "permissionDecisionReason": reason,
    }}))
    sys.exit(0)


def resolve(token: str, cwd: str) -> Path | None:
    if not token or token.startswith("-"):
        return None
    t = os.path.expanduser(token.strip("'\""))
    if "$" in t or "`" in t:
        return Path(cwd).resolve()  # unresolvable: treat as the working directory
    if os.name == "nt":  # Git Bash paths on Windows: /c/Users -> C:/Users, /tmp -> the real temp dir
        m = re.match(r"^/([a-zA-Z])(/|$)(.*)", t)
        if m:
            t = f"{m.group(1).upper()}:/{m.group(3)}"
        elif t == "/tmp" or t.startswith("/tmp/"):
            t = tempfile.gettempdir() + t[4:]
    base = Path(t) if os.path.isabs(t) else Path(cwd) / t
    try:
        return Path(os.path.normpath(base))
    except Exception:
        return None


def inside(p: Path) -> bool:
    try:
        p.resolve().relative_to(REPO)
        return True
    except Exception:
        return False


def is_temp(p: Path) -> bool:
    try:
        rp = p.resolve()
        return any(rp == t or t in rp.parents for t in TEMP_DIRS)
    except Exception:
        return False


def protected(p: Path | None) -> bool:
    if p is None or not inside(p):
        return False
    rel = p.resolve().relative_to(REPO)
    parts = rel.parts
    if not parts or any(x in SKIP_PARTS for x in parts):
        return False
    return parts[0] in {".claude", ".git", "docs"} or p.suffix.lower() == ".md"


def mentions_protected(text: str, cwd: str) -> list[str]:
    out = []
    for tok in PATH_TOKEN.findall(text):
        if tok.lower().endswith(".md") or tok.startswith(("docs/", ".claude", ".git/", "./docs", "./.claude")):
            if protected(resolve(tok, cwd)):
                out.append(tok)
    return out


def git_sub(tokens: list[str]) -> tuple[str, list[str]]:
    i = 1
    while i < len(tokens) and tokens[i].startswith("-"):
        i += 2 if tokens[i] in {"-C", "-c", "--git-dir", "--work-tree", "--namespace", "--exec-path"} else 1
    return (tokens[i] if i < len(tokens) else ""), tokens[i + 1:]


def analyze_git(tokens: list[str], cwd: str) -> list[tuple[str, str]]:
    res: list[tuple[str, str]] = []
    sub, rest = git_sub(tokens)
    if "--no-verify" in tokens or "-n" in rest and sub in {"commit", "push"}:
        res.append(("deny", "git --no-verify is not allowed."))
    if sub in GIT_DENY:
        res.append(("deny", f"git {sub}: only the repository owner commits, merges and publishes, from their own terminal. "
                            "Propose the change and a commit message in your reply, then stop."))
    elif sub == "config" and any("hook" in t.lower() for t in rest):
        res.append(("deny", "Changing git hook configuration is not allowed."))
    elif sub in GIT_ASK:
        res.append(("ask", f"git {sub} can discard or rewrite work. Owner permission is required."))
    elif sub == "branch" and any(t in {"-d", "-D", "--delete", "-m", "-M", "--move", "-f"} for t in rest):
        res.append(("ask", "Deleting or renaming a branch needs the owner's permission."))
    elif sub == "stash" and (not rest or rest[0] in {"drop", "clear", "pop", "push", "save", "apply"}):
        res.append(("ask", f"git stash {rest[0] if rest else ''} changes or discards work. Owner permission is required."))
    elif sub in {"checkout", "switch"} and any(t in {"--", ".", "-f", "--force", "-B", "--discard-changes"} for t in rest):
        res.append(("ask", f"git {sub} can overwrite working-tree changes. Owner permission is required."))
    elif sub and sub not in GIT_READ:
        res.append(("ask", f"git {sub} is not on the read-only list. Owner permission is required."))
    return res


def analyze_segment(seg: str, cwd: str, depth: int = 0) -> list[tuple[str, str]]:
    res: list[tuple[str, str]] = []
    seg = seg.strip()
    if not seg or depth > 3:
        return res
    try:
        tokens = shlex.split(seg)
    except ValueError:
        tokens = seg.split()
    while tokens and (re.match(r"^[A-Za-z_][A-Za-z0-9_]*=", tokens[0]) or tokens[0] in {"sudo", "time", "command", "nohup", "exec", "builtin", "env", "nice"}):
        tokens = tokens[1:]
    if not tokens:
        return res
    cmd = os.path.basename(tokens[0])

    if cmd in {"bash", "sh", "zsh", "dash"} and "-c" in tokens:
        i = tokens.index("-c")
        if i + 1 < len(tokens):
            res += analyze(tokens[i + 1], cwd, depth + 1)
        return res
    if cmd == "xargs":
        rest = [t for t in tokens[1:] if not t.startswith("-")]
        if rest:
            return analyze_segment(" ".join(rest), cwd, depth + 1) + (
                [("ask", "xargs with a deleting command needs the owner's permission.")] if os.path.basename(rest[0]) in DELETE_CMDS else [])
        return res

    args = [t for t in tokens[1:] if not t.startswith("-")]
    paths = [resolve(a, cwd) for a in args]

    outside_paths = [(a, p) for a, p in zip(args, paths) if p is not None and not inside(p) and not is_temp(p)]
    if outside_paths:
        names = ", ".join(a for a, _ in outside_paths)
        if cmd in DELETE_CMDS | WRITE_TOOLS | PERM_TOOLS or (cmd == "sed" and any(t.startswith("-i") or t == "--in-place" for t in tokens[1:])):
            res.append(("deny", f"{cmd} modifying paths outside the repository ({names}) is not allowed."))
        elif cmd not in {"git"}:
            res.append(("ask", f"{cmd} accesses path(s) outside the repository ({names}). Owner permission is required."))

    if cmd == "git":
        res += analyze_git(tokens, cwd)
        return res

    if cmd in DELETE_CMDS:
        if any(p is None or inside(p) for p in paths) or not paths:
            res.append(("ask", f"{cmd}: deleting inside this repository needs the owner's permission."))
        return res
    if cmd == "find" and (("-delete" in tokens) or any(t in {"-exec", "-execdir", "-ok"} for t in tokens) and any(os.path.basename(t) in DELETE_CMDS or t in {"mv"} for t in tokens)):
        res.append(("ask", "find -delete / -exec rm needs the owner's permission."))
    if cmd == "rsync" and any(t.startswith("--delete") for t in tokens):
        res.append(("ask", "rsync --delete needs the owner's permission."))
    if cmd in PERM_TOOLS and any(p is None or inside(p) for p in paths):
        res.append(("ask", f"{cmd}: changing permissions or flags inside this repository needs the owner's permission."))
    if cmd == "sed" and any(t == "-i" or t.startswith("-i") or t == "--in-place" for t in tokens[1:]):
        hits = [a for a, p in zip(args, paths) if protected(p)]
        if hits:
            res.append(("ask", f"sed -i on {', '.join(hits)} needs the owner's permission."))
    if cmd == "perl" and any(t.startswith("-i") or "-pi" in t for t in tokens[1:]):
        if mentions_protected(seg, cwd):
            res.append(("ask", "perl -i on a protected file needs the owner's permission."))
    if cmd in WRITE_TOOLS:
        hits = [a for a, p in zip(args, paths) if protected(p)]
        if hits:
            res.append(("ask", f"{cmd} touching {', '.join(hits)} needs the owner's permission."))
    if cmd in INTERPRETERS:
        if DELETE_API.search(seg) and inside(Path(cwd)):
            res.append(("ask", "A script that deletes files needs the owner's permission."))
        if mentions_protected(seg, cwd) and WRITE_API.search(seg):
            res.append(("ask", "A script that writes a protected file needs the owner's permission."))
    elif cmd not in STRICT_READONLY and cmd not in NEUTRAL and cmd not in WRITE_TOOLS | PERM_TOOLS | DELETE_CMDS:
        hits = mentions_protected(seg, cwd)
        if hits:
            res.append(("ask", f"{cmd} with protected path(s) {', '.join(hits)} needs the owner's permission."))
    return res


def analyze(cmd: str, cwd: str, depth: int = 0) -> list[tuple[str, str]]:
    res: list[tuple[str, str]] = []
    text = cmd.replace("\\\n", " ")
    # Redirection targets
    for m in re.finditer(r"(?<![<&0-9>])(?:\d?>>?)\s*([^\s;&|<>()]+)", text):
        target = m.group(1)
        if target in {"/dev/null", "/dev/stderr", "/dev/stdout"} or target.startswith("&"):
            continue
        tp = resolve(target, cwd)
        if protected(tp):
            res.append(("ask", f"Redirecting output into {target} needs the owner's permission."))
        elif tp is not None and not inside(tp) and not is_temp(tp):
            res.append(("deny", f"Redirecting output outside the repository ({target}) is not allowed."))
    for seg in re.split(r"&&|\|\||;|\||\n", text):
        res += analyze_segment(seg, cwd, depth)
    # Interpreter snippets inside heredocs or quotes: check the whole text once
    if re.search(r"\b(python3?|node|ruby|perl|deno|bun)\b", text):
        if DELETE_API.search(text) and inside(Path(cwd)):
            res.append(("ask", "A script that deletes files needs the owner's permission."))
        if mentions_protected(text, cwd) and WRITE_API.search(text):
            res.append(("ask", "A script that writes a protected file needs the owner's permission."))
    return res


def decide(items: list[tuple[str, str]]) -> None:
    if not items:
        sys.exit(0)
    denies = [r for d, r in items if d == "deny"]
    if denies:
        emit("deny", " ".join(dict.fromkeys(denies)) + " Do not retry; tell the owner what you want and why.")
    asks = list(dict.fromkeys(r for d, r in items if d == "ask"))
    emit("ask", " ".join(asks) + " Say exactly what changes and why before asking.")


def main() -> None:
    data = json.load(sys.stdin)
    tool = data.get("tool_name", "")
    ti = data.get("tool_input") or {}
    cwd = data.get("cwd") or os.getcwd()
    if tool == "Bash":
        decide(analyze(ti.get("command", ""), cwd))
    elif tool in {"Edit", "Write", "MultiEdit", "NotebookEdit"}:
        raw = ti.get("file_path") or ti.get("notebook_path") or ""
        p = resolve(raw, cwd)
        if p is not None and inside(p):
            rel = p.resolve().relative_to(REPO)
            if rel.parts and rel.parts[0] == ".git":
                emit("deny", f"Writing inside .git/ ({rel}) is not allowed. The owner manages git.")
            if protected(p):
                emit("ask", f"{rel} is a protected file (Markdown, plan, prompt, docs or .claude). "
                            "Only the owner changes it: state the exact change and why, then wait for permission.")
    sys.exit(0)


if __name__ == "__main__":
    try:
        main()
    except SystemExit:
        raise
    except Exception as exc:  # fail closed
        emit("ask", f"The guard hook hit an internal error ({type(exc).__name__}); owner permission is required.")
