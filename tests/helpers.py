import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PLUGIN = ROOT / "plugins" / "todo-flow"
TODO_PY = PLUGIN / "skills" / "todo" / "scripts" / "todo.py"
GUARD_PY = PLUGIN / "hooks" / "guard_base_branch.py"

ENV = dict(
    os.environ,
    GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@example.com",
    GIT_COMMITTER_NAME="t", GIT_COMMITTER_EMAIL="t@example.com",
    GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_SYSTEM=os.devnull,
    PYTHONDONTWRITEBYTECODE="1",
)


def git(cwd, *args):
    r = subprocess.run(["git", *args], cwd=str(cwd), env=ENV, text=True, capture_output=True)
    if r.returncode:
        raise AssertionError(f"git {args}: {r.stderr}")
    return r.stdout.strip()


class ProjectCase(unittest.TestCase):
    """A temporary project with real git repos and bare remotes."""

    repos = ("api",)

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name).resolve()
        self.project = self.tmp / "app"
        self.project.mkdir()
        self.worktrees = self.tmp / "wt"
        for name in self.repos:
            self.make_repo(name)

    def repo(self, name):
        return (self.project / name).resolve()

    def make_repo(self, name):
        path = self.repo(name)
        path.mkdir(exist_ok=True)
        remote = self.tmp / f"remote-{path.name}.git"
        git(self.tmp, "init", "-q", "--bare", "-b", "main", str(remote))
        git(path, "init", "-q", "-b", "main")
        (path / "a.txt").write_text("a\n")
        git(path, "add", ".")
        git(path, "commit", "-qm", "init")
        git(path, "remote", "add", "origin", str(remote))
        git(path, "push", "-q", "-u", "origin", "main")

    def todo(self, *args, ok=True):
        r = subprocess.run([sys.executable, str(TODO_PY), "--root", str(self.project), *args],
                           cwd=str(self.tmp), env=ENV, text=True, capture_output=True)
        if ok:
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        else:
            self.assertNotEqual(r.returncode, 0, r.stdout)
        return r.stdout + r.stderr

    def init(self):
        args = ["init", "--project", "app", "--worktree-root", str(self.worktrees)]
        for name in self.repos:
            args += ["--repo", name]
        return self.todo(*args)

    def config(self):
        return json.loads((self.project / "TODO" / "config.json").read_text())

    def index(self):
        return (self.project / "TODO" / "TODO.md").read_text()

    def item(self, name, where="items"):
        return self.project / "TODO" / where / name

    def wt(self, item, repo="api"):
        return self.worktrees / "app" / item / repo

    def configure(self, repo, **keys):
        """Change keys of one repo in config.json."""
        config = self.config()
        next(r for r in config["repos"] if r["name"] == repo).update(keys)
        (self.project / "TODO" / "config.json").write_text(json.dumps(config, ensure_ascii=False))

    def started(self, slug="first", repo="api", size="보통", screen="없음"):
        self.todo("add", "--title", slug, "--slug", slug, "--repo", repo, "--size", size)
        number = sorted(p.name for p in (self.project / "TODO" / "items").iterdir())[-1][:3]
        self.todo("set", number, "--status", "계획 확인 중", "--screen", screen)
        self.todo("start", number)
        return f"{number}-{slug}"

    def commit_in(self, path, name="b.txt"):
        (path / name).write_text("b\n")
        git(path, "add", ".")
        git(path, "commit", "-qm", name)
