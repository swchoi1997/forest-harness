import json
import subprocess
import sys
import unittest

from helpers import ENV, GUARD_PY, ProjectCase, git


class GuardTest(ProjectCase):
    def setUp(self):
        super().setUp()
        self.init()
        self.item_wt = self.wt(self.started())
        self.api = self.repo("api")

    def blocked(self, command, cwd=None):
        payload = {"tool_name": "Bash", "tool_input": {"command": command}, "cwd": str(cwd or self.api)}
        r = subprocess.run([sys.executable, str(GUARD_PY)], input=json.dumps(payload),
                           env=ENV, text=True, capture_output=True)
        self.assertEqual(r.returncode, 0, r.stderr)
        if not r.stdout.strip():
            return False
        out = json.loads(r.stdout)["hookSpecificOutput"]
        self.assertEqual(out["hookEventName"], "PreToolUse")
        return out["permissionDecision"] == "deny"

    def test_blocks_on_base(self):
        for cmd in (
            "git commit -m x",
            "git add . && git commit -m x",
            "git add .\ngit commit -m x",
            "git -c user.name=x commit -m x",
            "GIT_EDITOR=true git commit",
            "git push",
            "git push origin main",
            "git push -u origin HEAD",
            "git push --force origin +main",
            "git push origin todo/x:main",
            "git push origin :refs/heads/main",
            "git push origin --delete main",
            "git push --all",
            "git commit -m \"$(cat <<'EOF'\nit's \"quoted\nEOF\n)\"",
        ):
            with self.subTest(cmd):
                self.assertTrue(self.blocked(cmd))

    def test_allows_harmless_commands_on_base(self):
        for cmd in (
            "git status", "git pull", "git log --grep commit", "echo git commit",
            "git push origin todo/x", "git push --tags",
            "git checkout -b todo/y && git commit -m x",
            "git switch -c todo/y && git commit -m x",
        ):
            with self.subTest(cmd):
                self.assertFalse(self.blocked(cmd))

    def test_item_worktree(self):
        self.assertFalse(self.blocked("git commit -m x", self.item_wt))
        self.assertFalse(self.blocked("git push -u origin todo/001-first", self.item_wt))
        self.assertTrue(self.blocked("git push origin HEAD:main", self.item_wt))
        self.assertTrue(self.blocked("git checkout main && git commit -m x", self.item_wt))

    def test_follows_directory_changes(self):
        self.assertTrue(self.blocked("cd api && git commit -m x", self.project))
        self.assertTrue(self.blocked(f"git -C {self.api} commit -m x", self.item_wt))
        self.assertFalse(self.blocked(f"cd {self.item_wt} && git commit -m x", self.api))

    def test_redirects_are_not_push_arguments(self):
        for cmd in (
            "git push 2>&1 | tail -5",
            "git push origin 2>&1",
            "git push > /dev/null",
            "git push >/dev/null 2>&1",
            "git push &> out.log",
            "git push origin &>>out.log",
            "git push origin >> out.log 2>> err.log",
            "git push origin < /dev/null",
            "git push 2>&1 origin main",
            "2>/dev/null git push",
            "(git push origin)>out.log",
            "git commit -m x 2>&1 | tail -5",
        ):
            with self.subTest(cmd):
                self.assertTrue(self.blocked(cmd))
        for cmd in (
            "git push origin todo/x 2>&1 | tail -5",
            "git push origin todo/x > main",
            "git push origin 2 > out.log",
            "git push origin 2 2>&1",
            "git checkout -b todo/y 2>&1 && git commit -m x",
        ):
            with self.subTest(cmd):
                self.assertFalse(self.blocked(cmd))

    def test_shell_keywords(self):
        for cmd in (
            "if git commit -m x; then echo; fi",
            "if false; then echo; elif git commit -m x; then echo; fi",
            "while git commit -m x; do echo; done",
            "until git push; do sleep 1; done",
            "time git commit -m x",
            "if ! git push; then echo; fi",
        ):
            with self.subTest(cmd):
                self.assertTrue(self.blocked(cmd))

    def test_cd_in_a_subshell_stays_there(self):
        for cmd in (
            "(cd /tmp && ls); git commit -m x",
            "(cd /tmp && (cd / && ls)) && git commit -m x",
            "x=$(cd /tmp && pwd); git commit -m x",
            "(cd /tmp; ls) 2>&1 | tail -5; git commit -m x",
        ):
            with self.subTest(cmd):
                self.assertTrue(self.blocked(cmd))
        self.assertTrue(self.blocked("(cd api && git commit -m x)", self.project))
        self.assertFalse(self.blocked("(cd /tmp && git commit -m x)"))
        self.assertFalse(self.blocked("cd /tmp && (ls) && git commit -m x"))

    def test_heredoc_body_is_not_a_command(self):
        for cmd in (
            "cat > n.md <<'EOF'\ngit commit -m x\nEOF",
            "cat > n.md <<EOF\ngit commit -m x\nEOF\n",
            'cat <<"EOF" > n.md\nit\'s\ngit push\nEOF\necho done',
            "cat <<-EOF\n\tgit commit -m x\n\tEOF\necho done",
            "cat <<A <<B\ngit push\nA\ngit commit -m x\nB",
            "cat <<EOF\nEOF2\ngit commit -m x\nEOF",
        ):
            with self.subTest(cmd):
                self.assertFalse(self.blocked(cmd))
        for cmd in (
            "cat > n.md <<'EOF'\nit's\nEOF\ngit commit -m x",
            "cat <<-EOF\n\tx\n\tEOF\ngit commit -m x",
            "cat <<EOF && git commit -m x\nbody\nEOF",
            "cat <<EOF \\\n | cat\nbody\nEOF\ngit commit -m x",
            "git commit -F - <<'EOF'\nmessage\nEOF",
            "cat <<<EOF\ngit commit -m x\nEOF",
            "git commit -m 'about <<EOF'\ngit push",
        ):
            with self.subTest(cmd):
                self.assertTrue(self.blocked(cmd))

    def test_branch_switch_in_the_same_command(self):
        (self.api / "sub").mkdir()
        git(self.api, "branch", "feat")
        for cmd in (
            "git checkout feat && cd sub && git commit -m x",
            "cd sub && git checkout feat && cd .. && git commit -m x",
            "git checkout -b new main && git commit -m x",
            "git checkout main -b new && git commit -m x",
            "git switch -c new main && git commit -m x",
        ):
            with self.subTest(cmd):
                self.assertFalse(self.blocked(cmd))
        self.assertTrue(self.blocked("git checkout feat a.txt && git commit -m x"))
        self.assertTrue(self.blocked(f"git checkout feat && cd {self.item_wt} && git push origin HEAD:main"))
        git(self.api, "checkout", "-q", "feat")
        self.assertFalse(self.blocked("git checkout main a.txt && git commit -m x"))
        self.assertTrue(self.blocked("git checkout main && cd sub && git commit -m x"))
        self.assertTrue(self.blocked("git checkout -B main feat && git commit -m x"))

    def test_ignores_projects_without_config(self):
        (self.project / "TODO" / "config.json").unlink()
        self.assertFalse(self.blocked("git commit -m x"))

    def test_first_commit_of_a_new_repo_is_allowed(self):
        cfg = self.config()
        cfg["repos"].append({"name": "new", "path": "new", "baseBranch": "main"})
        (self.project / "TODO" / "config.json").write_text(json.dumps(cfg))
        new = self.project / "new"
        new.mkdir()
        git(new, "init", "-q", "-b", "main")
        self.assertFalse(self.blocked("git commit -m x", new))

    def test_bad_input_never_blocks(self):
        r = subprocess.run([sys.executable, str(GUARD_PY)], input="not json", env=ENV,
                           text=True, capture_output=True)
        self.assertEqual((r.returncode, r.stdout), (0, ""))


if __name__ == "__main__":
    unittest.main()
