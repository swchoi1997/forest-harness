#!/usr/bin/env python3
"""PreToolUse hook: stop commits on, and pushes to, a base branch listed in TODO/config.json.

Prevents accidents; it is not a security boundary. Anything it cannot understand is allowed.
"""
import json
import re
import shlex
import subprocess
import sys
from pathlib import Path

GIT_VALUE_OPTIONS = {"-C", "-c", "--git-dir", "--work-tree", "--namespace", "--exec-path", "--config-env"}
PUSH_VALUE_OPTIONS = {"-o", "--push-option", "--receive-pack", "--exec", "--repo"}
CREATE_OPTIONS = {"-b", "-B", "-c", "-C", "--create", "--orphan"}
SHELL_PREFIXES = {"command", "env", "time", "if", "elif", "while", "until", "then", "do", "else", "{", "!"}
REDIRECT = re.compile(r"(&?>[>&|]?|<[<&>]?<?)$")
HEREDOC = re.compile(r"(?m)(?<!<)<<(-)?[ \t]*\\?(['\"]?)([\w.-]+)(?![\w.-])\2((?:\\\n|.)*)(?<!\\)\n(?:.*\n)*?(?(1)\t*)\3$")


def git(cwd, *args):
    r = subprocess.run(["git", *args], cwd=str(cwd), text=True, capture_output=True)
    return r.stdout.strip() if r.returncode == 0 else None


def drop_heredocs(command):
    """Remove heredoc bodies; the rest of the opening line stays. Unterminated ones are left alone."""
    while True:
        shorter = HEREDOC.sub(r"\4", command, count=1)
        if shorter == command:
            return command
        command = shorter


def segments(command):
    """Split a shell command into simple commands (word lists, without redirects).

    Also yields "(" and ")" where a subshell starts and ends.
    Keeps what was read before a syntax error.
    """
    command = drop_heredocs(re.sub(r"(?m)^\s*#.*$", "", command)).replace("\\\n", " ")
    command = re.sub(r"(?<!\S)\d+(?=[<>])", "", command)  # the 2 of 2>&1
    lexer = shlex.shlex(command, posix=True, punctuation_chars="();<>|&\n")
    lexer.whitespace, lexer.whitespace_split, lexer.commenters = " \t\r", True, ""
    current, skip = [], False
    try:
        for token in lexer:
            if not token or set(token) - set("();<>|&\n"):
                if not skip:
                    current.append(token)
                skip = False
                continue
            separator = REDIRECT.sub("", token)
            skip = separator != token  # the next word is the redirect target
            if separator:
                yield current
                current = []
                yield from re.findall(r"[()]", separator)
    except ValueError:  # unbalanced quote
        pass
    yield current


def base_branch(cwd):
    """Base branch of the repo at cwd, or None when the repo is not managed by a TODO project."""
    common = git(cwd, "rev-parse", "--path-format=absolute", "--git-common-dir")
    if not common:
        return None
    main_checkout = Path(common).resolve().parent
    for folder in [main_checkout, *main_checkout.parents]:
        config = folder / "TODO" / "config.json"
        if config.exists():
            for repo in json.loads(config.read_text(encoding="utf-8"))["repos"]:
                if (folder / repo["path"]).resolve() == main_checkout:
                    return repo["baseBranch"]
            return None
    return None


def push_targets(args, current):
    """Branch names a push would update; '*' means all of them."""
    positional, delete, skip = [], False, False
    for arg in args:
        if skip:
            skip = False
        elif arg in PUSH_VALUE_OPTIONS:
            skip = True
        elif arg in ("--all", "--mirror", "--branches"):
            return ["*"]
        elif arg in ("--delete", "-d"):
            delete = True
        elif not arg.startswith("-"):
            positional.append(arg)
    refs = positional[1:]
    if not refs:
        return [] if "--tags" in args or delete else [current]
    out = []
    for ref in refs:
        target = ref.lstrip("+").split(":")[-1]
        target = current if target in ("HEAD", "@") else target
        out.append(re.sub(r"^refs/heads/", "", target or ""))
    return out


def violation(command, cwd):
    switched = {}  # repo toplevel -> branch checked out earlier in the same command line
    outer = []  # folders to return to when a subshell ends
    for words in segments(command):
        if words == "(":
            outer.append(cwd)
            continue
        if words == ")":
            cwd = outer.pop() if outer else cwd
            continue
        while words and (re.match(r"^\w+=", words[0]) or words[0] in SHELL_PREFIXES):
            words = words[1:]
        if not words:
            continue
        if words[0] == "cd" and len(words) > 1:
            cwd = (cwd / Path(words[1]).expanduser()).resolve()
            continue
        if words[0].rsplit("/", 1)[-1] != "git":
            continue
        where, i = cwd, 1
        while i < len(words) and words[i].startswith("-"):
            if words[i] == "-C" and i + 1 < len(words):
                where = (where / Path(words[i + 1]).expanduser()).resolve()
            i += 2 if words[i] in GIT_VALUE_OPTIONS else 1
        if i >= len(words) or not where.is_dir():
            continue
        action, args = words[i], words[i + 1:]
        top = git(where, "rev-parse", "--show-toplevel")
        if action in ("checkout", "switch") and "--" not in args:
            created = [name for option, name in zip(args, args[1:]) if option in CREATE_OPTIONS]
            names = [x for x in args if not x.startswith("-")]
            if created:
                switched[top] = created[0]
            # with more arguments it restores files and stays on the branch
            elif len(names) == 1 and git(where, "rev-parse", "--verify", "--quiet", "refs/heads/" + names[0]):
                switched[top] = names[0]
            continue
        if action not in ("commit", "push"):
            continue
        base = base_branch(where)
        if base is None:
            continue
        current = switched.get(top) or git(where, "symbolic-ref", "--short", "HEAD")
        if action == "commit":
            unborn = git(where, "rev-parse", "--verify", "--quiet", "HEAD") is None
            if current == base and not unborn:
                return f"'{base}' 브랜치에 직접 커밋할 수 없습니다. TODO 브랜치의 작업 폴더에서 커밋하세요."
        elif {base, "*"} & set(push_targets(args, current)):
            return f"'{base}' 브랜치로 직접 푸시할 수 없습니다. TODO 브랜치를 푸시하고 PR을 만드세요."
    return None


def main():
    try:
        data = json.load(sys.stdin)
        reason = violation(data["tool_input"]["command"], Path(data["cwd"]).resolve())
    except Exception:  # a broken guard must not stop all work
        return
    if reason:
        print(json.dumps({"hookSpecificOutput": {
            "hookEventName": "PreToolUse",
            "permissionDecision": "deny",
            "permissionDecisionReason": "[todo-flow] " + reason,
        }}, ensure_ascii=False))


if __name__ == "__main__":
    main()
