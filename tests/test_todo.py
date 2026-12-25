import json
import os
import re
import unittest

from helpers import ProjectCase, git


class InitTest(ProjectCase):
    def test_creates_files_and_detects_base(self):
        self.init()
        repo = self.config()["repos"][0]
        self.assertEqual((repo["name"], repo["path"], repo["baseBranch"]), ("api", "api", "main"))
        self.assertTrue((self.project / "TODO" / "HISTORY.md").exists())

    def test_refuses_to_overwrite(self):
        self.init()
        self.todo("init", "--repo", "api", ok=False)

    def base(self, *args):
        """Run init on api and return the recorded base branch, which must also be printed."""
        out = self.todo("init", "--repo", "api", *args)
        base = self.config()["repos"][0]["baseBranch"]
        self.assertIn(f"api: 기준 브랜치 {base}\n", out)
        return base

    def without_origin(self, *branches):
        """Leave api with only these local branches, the last one checked out."""
        repo = self.repo("api")
        git(repo, "remote", "remove", "origin")
        git(repo, "branch", "-m", "main", branches[0])
        for name in branches[1:]:
            git(repo, "checkout", "-q", "-b", name)

    def test_base_prefers_origin_head(self):
        repo = self.repo("api")
        git(repo, "push", "-q", "origin", "main:develop")
        git(repo, "remote", "set-head", "origin", "develop")
        self.assertEqual(self.base(), "develop")

    def test_base_main_that_exists_only_on_origin(self):
        git(self.repo("api"), "branch", "-m", "main", "feature")
        self.assertEqual(self.base(), "main")

    def test_base_master_wins_over_checked_out_branch(self):
        self.without_origin("master", "feature")
        self.assertEqual(self.base(), "master")

    def test_base_only_local_branch(self):
        self.without_origin("trunk")
        self.assertEqual(self.base(), "trunk")

    def test_base_of_a_repo_without_commits(self):
        (self.project / "new").mkdir()
        git(self.project / "new", "init", "-q", "-b", "trunk")
        self.todo("init", "--repo", "new")
        self.assertEqual(self.config()["repos"][0]["baseBranch"], "trunk")

    def test_unclear_base_stops_until_given(self):
        self.without_origin("develop", "feature")
        self.assertIn("--base api=", self.todo("init", "--repo", "api", ok=False))
        self.assertFalse((self.project / "TODO").exists())
        self.assertEqual(self.base("--base", "api=develop"), "develop")

    def test_rejects_bad_base(self):
        git(self.repo("api"), "remote", "set-head", "origin", "main")
        for value in ("api", "api=", "nope=main", "api=nope", "api=main~0", "api=HEAD"):
            self.assertIn("중단:", self.todo("init", "--repo", "api", "--base", value, ok=False))
        self.assertFalse((self.project / "TODO").exists())


class RootInsideGitTest(ProjectCase):
    """The project root is in a work tree of its own, but only subfolder repos are registered."""

    def check(self, top, pattern):
        git(top, "init", "-q", "-b", "main")
        self.init()
        self.assertNotIn("TODO", git(top, "status", "--porcelain", "--untracked-files=all"))
        self.assertIn(pattern, (top / ".git" / "info" / "exclude").read_text(encoding="utf-8").splitlines())

    def test_root_is_the_top_folder(self):
        self.check(self.project, "/TODO/")

    def test_root_is_a_subfolder(self):
        self.check(self.tmp, "/app/TODO/")

    def test_root_name_with_pattern_characters(self):
        self.project = self.project.rename(self.tmp / "앱 [1]")
        self.check(self.tmp, "/앱 \\[1]/TODO/")


class SingleRepoInitTest(ProjectCase):
    repos = (".",)

    def test_todo_folder_is_ignored_locally(self):
        self.init()
        self.assertEqual(git(self.project, "status", "--porcelain"), "")
        self.assertEqual(self.config()["repos"][0]["name"], "app")


class AddSetTest(ProjectCase):
    def setUp(self):
        super().setUp()
        self.init()

    def test_add_creates_both_plans_and_row(self):
        self.todo("add", "--title", "로그인 화면", "--slug", "login", "--size", "작음", "--repo", "api")
        for f in ("plan.en.md", "plan.ko.md"):
            self.assertIn("001: 로그인 화면", (self.item("001-login") / f).read_text())
        self.assertRegex(self.index(), r"\| 001 \| 로그인 화면 \| 작음 \| 대기 \| api \|")

    def test_numbers_are_never_reused(self):
        self.item("007-old", "done").mkdir(parents=True)
        history = self.project / "TODO" / "HISTORY.md"
        history.write_text(history.read_text() + "| 012 | 취소한 것 | 취소 | 2026-01-01 | |\n")
        self.todo("add", "--title", "x", "--slug", "x")
        self.assertTrue(self.item("013-x").exists())

    def test_rejects_bad_input(self):
        self.todo("add", "--title", "x", "--slug", "Bad Slug", ok=False)
        self.todo("add", "--title", "a|b", "--slug", "ab", ok=False)
        self.todo("add", "--title", "x", "--slug", "x", "--repo", "nope", ok=False)
        self.assertEqual(list((self.project / "TODO" / "items").iterdir()), [])

    def test_set_updates_index_and_both_plans(self):
        self.todo("add", "--title", "x", "--slug", "x")
        self.todo("set", "1", "--status", "보류", "--next", "답변 기다림")
        self.assertRegex(self.index(), r"\| 001 \| x \| 보통 \| 보류 \|.*\| 답변 기다림 \|")
        self.assertIn("Status: 보류", (self.item("001-x") / "plan.en.md").read_text())
        self.assertIn("상태: 보류", (self.item("001-x") / "plan.ko.md").read_text())

    def header(self, item, key):
        lines = [x for f in ("plan.en.md", "plan.ko.md") for x in (self.item(item) / f).read_text().splitlines()]
        return [x.split(": ", 1)[1] for x in lines if x.startswith(key + ": ")]

    def test_repeated_repo_is_listed_once(self):
        self.todo("add", "--title", "x", "--slug", "x", "--repo", "api", "--repo", "api")
        self.assertRegex(self.index(), r"\| 대기 \| api \| - \|")
        self.todo("set", "1", "--status", "계획 확인 중", "--screen", "없음")
        self.todo("start", "1")

    def test_set_rejects_unknown_status_and_done(self):
        self.todo("add", "--title", "x", "--slug", "x")
        self.todo("set", "1", "--status", "아무거나", ok=False)
        self.todo("set", "1", "--status", "완료", ok=False)


class SetRepoTest(ProjectCase):
    repos = ("api", "web")
    header = AddSetTest.header

    def setUp(self):
        super().setUp()
        self.init()

    def test_replaces_the_list_everywhere(self):
        self.todo("add", "--title", "x", "--slug", "x")
        self.todo("set", "1", "--repo", "web", "--repo", "api", "--repo", "web")
        self.assertRegex(self.index(), r"\| 대기 \| web, api \| - \| 계획 세우기 \|")
        self.todo("add", "--title", "y", "--slug", "y", "--repo", "web", "--repo", "api")
        for key, value in (("Repos", "web, api"), ("저장소", "web, api"),
                           ("Branch", "todo/001-x"), ("브랜치", "todo/001-x")):
            self.assertEqual(self.header("001-x", key), [value])
            self.assertEqual(self.header("002-y", key), [value.replace("001-x", "002-y")])
        self.todo("set", "1", "--status", "계획 확인 중", "--screen", "없음")
        self.todo("set", "1", "--repo", "api")
        self.assertEqual(self.header("001-x", "Repos"), ["api"])
        self.todo("start", "1")
        self.assertFalse(self.wt("001-x", "web").exists())

    def test_rejects_unknown_or_empty_name(self):
        self.todo("add", "--title", "x", "--slug", "x", "--repo", "api")
        before = self.index()
        for name in ("nope", ""):
            self.todo("set", "1", "--repo", name, "--status", "보류", ok=False)
        self.assertEqual(self.index(), before)
        self.assertEqual(self.header("001-x", "Repos"), ["api"])

    def test_only_before_work_starts(self):
        self.started()
        for status in ("진행 중", "계획 확인 중", "보류"):  # a branch exists in all of them
            self.todo("set", "1", "--status", status)
            self.todo("set", "1", "--repo", "web", ok=False)
        self.todo("add", "--title", "x", "--slug", "x")
        self.todo("set", "2", "--status", "보류")
        self.assertIn("보류", self.todo("set", "2", "--repo", "web", ok=False))


class WorktreeRootTest(ProjectCase):
    def test_relative_path_is_based_on_the_project(self):
        self.todo("init", "--project", "app", "--worktree-root", "../trees", "--repo", "api")
        self.started()
        target = self.tmp / "trees" / "app" / "001-first" / "api"
        self.assertTrue((target / "a.txt").exists())
        self.todo("cancel", "1")
        self.assertFalse(target.exists())


class StartTest(ProjectCase):
    repos = ("api", "web")

    def setUp(self):
        super().setUp()
        self.init()

    def test_needs_a_plan_first(self):
        self.todo("add", "--title", "x", "--slug", "x", "--repo", "api")
        self.todo("start", "1", ok=False)
        self.assertFalse(self.wt("001-x").exists())

    def test_same_branch_in_every_repo_from_latest_remote(self):
        other = self.tmp / "other"
        git(self.tmp, "clone", "-q", str(self.tmp / "remote-api.git"), str(other))
        self.commit_in(other)
        git(other, "push", "-q", "origin", "main")
        self.todo("add", "--title", "x", "--slug", "x", "--repo", "api", "--repo", "web")
        self.todo("set", "1", "--status", "계획 확인 중", "--screen", "없음")
        self.todo("start", "1")
        for repo in self.repos:
            self.assertEqual(git(self.wt("001-x", repo), "branch", "--show-current"), "todo/001-x")
        self.assertTrue((self.wt("001-x") / "b.txt").exists())
        self.assertEqual(git(self.repo("api"), "branch", "--show-current"), "main")
        self.assertRegex(self.index(), r"\| 진행 중 \| api, web \| todo/001-x \|")

    def test_conflict_in_one_repo_creates_nothing(self):
        git(self.repo("web"), "branch", "todo/001-x")
        self.todo("add", "--title", "x", "--slug", "x", "--repo", "api", "--repo", "web")
        self.todo("set", "1", "--status", "계획 확인 중", "--screen", "없음")
        self.todo("start", "1", ok=False)
        self.assertEqual(git(self.repo("api"), "branch", "--list", "todo/*"), "")
        self.assertIn("계획 확인 중", self.index())

    def test_item_without_repos_does_not_start(self):
        self.todo("add", "--title", "x", "--slug", "x")
        self.todo("set", "1", "--status", "계획 확인 중", "--screen", "없음")
        self.assertIn("--repo", self.todo("start", "1", ok=False))
        self.assertIn("계획 확인 중", self.index())

    def planned(self):
        self.todo("add", "--title", "x", "--slug", "x", "--repo", "api", "--repo", "web")
        self.todo("set", "1", "--status", "계획 확인 중", "--screen", "없음")

    def hook(self, repo, script):
        path = self.repo(repo) / ".git" / "hooks" / "post-checkout"
        path.parent.mkdir(exist_ok=True)
        path.write_text("#!/bin/sh\n" + script + "\n")
        path.chmod(0o755)
        return path

    def assertNothingLeft(self):
        for repo in self.repos:
            self.assertEqual(git(self.repo(repo), "branch", "--list", "todo/*"), "")
            self.assertEqual(len(git(self.repo(repo), "worktree", "list").splitlines()), 1)
        self.assertIn("계획 확인 중", self.index())

    def test_failed_checkout_leaves_nothing(self):
        self.planned()
        hook = self.hook("api", "echo x > made-by-hook; exit 1")
        self.todo("start", "1", ok=False)
        self.assertNothingLeft()
        self.assertFalse(self.worktrees.exists())
        hook.unlink()
        self.todo("start", "1")

    def test_failure_in_a_later_repo_undoes_earlier_ones(self):
        other = self.tmp / "other"
        git(self.tmp, "clone", "-q", str(self.tmp / "remote-api.git"), str(other))
        self.commit_in(other)
        git(other, "push", "-q", "origin", "main")  # local main of api is now behind origin
        self.planned()
        self.hook("web", "exit 1")
        (self.worktrees / "app").mkdir(parents=True)
        self.todo("start", "1", ok=False)
        self.assertNothingLeft()
        self.assertEqual(list(self.worktrees.iterdir()), [self.worktrees / "app"])
        self.assertEqual(list((self.worktrees / "app").iterdir()), [])

    def test_undo_keeps_and_reports_a_branch_that_moved(self):
        self.planned()
        self.hook("web", "git commit -q --allow-empty -m hook; exit 1")
        out = self.todo("start", "1", ok=False)
        self.assertIn(f"{self.repo('web')}: todo/001-x", out)
        self.assertNotIn(f"{self.repo('api')}: todo/001-x", out)
        self.assertEqual(git(self.repo("web"), "log", "-1", "--format=%s", "todo/001-x"), "hook")
        self.assertFalse(self.wt("001-x", "web").exists())

    def test_undo_reports_a_folder_it_cannot_remove(self):
        self.planned()
        parent = self.wt("001-x").parent
        self.hook("api", "chmod 500 ..; exit 1")
        self.addCleanup(lambda: parent.exists() and parent.chmod(0o700))
        out = self.todo("start", "1", ok=False)
        self.assertIn(f"  {self.wt('001-x')}\n", out)
        self.assertIn(f"{self.repo('api')}: todo/001-x", out)

    def test_worktree_registered_before_start_is_kept(self):
        self.planned()
        target = self.wt("001-x")
        git(self.repo("api"), "worktree", "add", "-q", "--detach", str(target))
        git(self.repo("api"), "worktree", "lock", str(target))
        target.rename(self.tmp / "moved")
        self.todo("start", "1", ok=False)
        self.assertIn(str(target), git(self.repo("api"), "worktree", "list"))
        self.assertEqual(git(self.repo("api"), "branch", "--list", "todo/*"), "")

    def test_unusable_worktree_root_is_reported(self):
        self.planned()
        self.worktrees.write_text("a file")
        self.assertIn("중단:", self.todo("start", "1", ok=False))
        self.assertNothingLeft()
        self.assertEqual(self.worktrees.read_text(), "a file")

    def test_failed_setup_is_reported(self):
        path = self.project / "TODO" / "config.json"
        cfg = json.loads(path.read_text())
        cfg["repos"][0]["setup"] = ["exit 3"]
        path.write_text(json.dumps(cfg))
        self.todo("add", "--title", "x", "--slug", "x", "--repo", "api")
        self.todo("set", "1", "--status", "계획 확인 중", "--screen", "없음")
        self.assertIn("exit 3", self.todo("start", "1", ok=False))
        self.assertTrue(self.wt("001-x").exists())

    def test_two_items_are_isolated(self):
        a, b = self.started("a"), self.started("b")
        self.commit_in(self.wt(a), "only-a.txt")
        self.assertFalse((self.wt(b) / "only-a.txt").exists())


class FinishTest(ProjectCase):
    def setUp(self):
        super().setUp()
        self.init()
        self.name = self.started()
        self.todo("set", "1", "--status", "배포 대기")

    def merge(self, squash=False):
        repo = self.repo("api")
        if squash:
            git(repo, "merge", "-q", "--squash", "todo/" + self.name)
            git(repo, "commit", "-qm", "squash")
        else:
            git(repo, "merge", "-q", "--no-ff", "-m", "m", "todo/" + self.name)
        git(repo, "push", "-q", "origin", "main")

    def assertKept(self):
        self.assertTrue(self.wt(self.name).exists())
        self.assertTrue(self.item(self.name).exists())
        self.assertIn("todo/" + self.name, git(self.repo("api"), "branch", "--list", "todo/*"))

    def test_merged_item_is_archived_and_cleaned(self):
        self.commit_in(self.wt(self.name))
        self.merge()
        self.todo("finish", "1")
        self.assertFalse(self.wt(self.name).exists())
        self.assertIn("todo/" + self.name, git(self.repo("api"), "branch", "--list", "todo/*"))
        self.assertIn("Status: 완료", (self.item(self.name, "done") / "plan.en.md").read_text())
        self.assertNotIn("| 001 |", self.index())
        history = (self.project / "TODO" / "HISTORY.md").read_text()
        self.assertIn("| 001 | first | 완료 |", history)
        self.assertIn("todo/" + self.name, history)

    def test_only_from_waiting_for_release(self):
        for status in ("대기", "보류", "진행 중"):
            self.todo("set", "1", "--status", status)
            self.assertIn(f"지금: {status}", self.todo("finish", "1", "--merged-confirmed", ok=False))
            self.assertKept()

    def test_missing_branch_needs_confirmation(self):
        git(self.repo("api"), "worktree", "remove", str(self.wt(self.name)))
        git(self.repo("api"), "branch", "-D", "todo/" + self.name)
        self.assertIn("api", self.todo("finish", "1", ok=False))
        self.assertTrue(self.item(self.name).exists())
        self.assertNotIn("남겨 두었습니다", self.todo("finish", "1", "--merged-confirmed"))
        self.assertTrue(self.item(self.name, "done").exists())

    def test_untracked_files_stop_even_when_git_hides_them(self):
        git(self.repo("api"), "config", "status.showUntrackedFiles", "no")
        (self.wt(self.name) / "wip.txt").write_text("x")
        for command in ("finish", "cancel"):
            self.assertIn("커밋하지 않은 변경", self.todo(command, "1", ok=False))
            self.assertKept()
            self.assertTrue((self.wt(self.name) / "wip.txt").exists())

    def test_unmerged_branch_stops(self):
        self.commit_in(self.wt(self.name))
        self.todo("finish", "1", ok=False)
        self.assertKept()

    def test_uncommitted_changes_stop_even_when_confirmed(self):
        (self.wt(self.name) / "wip.txt").write_text("x")
        self.todo("finish", "1", "--merged-confirmed", ok=False)
        self.assertKept()

    def test_squash_merge_needs_confirmation(self):
        self.commit_in(self.wt(self.name))
        self.merge(squash=True)
        self.todo("finish", "1", ok=False)
        self.assertKept()
        tip = git(self.repo("api"), "rev-parse", "todo/" + self.name)
        self.todo("finish", "1", "--merged-confirmed")
        self.assertFalse(self.wt(self.name).exists())
        self.assertEqual(git(self.repo("api"), "rev-parse", "todo/" + self.name), tip)

    def ignored_files(self):
        wt = self.wt(self.name)
        (wt / ".gitignore").write_text(".env\n*.db\nnode_modules/\nlogs/\n")
        git(wt, "add", ".")
        git(wt, "commit", "-qm", "ignore")
        (wt / ".env").write_text("SECRET=1")
        (wt / "로컬 데이터.db").write_text("x")
        for name in ("node_modules", "logs"):
            (wt / name).mkdir()
            (wt / name / "f").write_text("x")
        self.merge()

    def test_ignored_files_stop_finish_and_cancel(self):
        self.ignored_files()
        for args in (["finish", "1"], ["finish", "1", "--merged-confirmed"], ["cancel", "1"]):
            out = self.todo(*args, ok=False)
            for name in (".env", "로컬 데이터.db", "logs/"):
                self.assertIn(name, out)
            self.assertNotIn("node_modules", out)
            self.assertNotIn("SECRET", out)
            self.assertKept()
            self.assertTrue((self.wt(self.name) / ".env").exists())

    def test_ignored_files_are_listed_the_same_for_any_git_config(self):
        self.ignored_files()
        for value in ("no", "all"):
            git(self.repo("api"), "config", "status.showUntrackedFiles", value)
            out = self.todo("cancel", "1", ok=False)
            for name in ("api:.env ", "api:로컬 데이터.db ", "api:logs/ "):
                self.assertIn(name, out)
            self.assertNotIn("node_modules", out)
            self.assertKept()

    def test_only_the_named_ignored_files_are_approved(self):
        self.ignored_files()
        out = self.todo("finish", "1", "--delete-ignored", "api:.env", ok=False)
        self.assertIn("로컬 데이터.db", out)
        self.assertKept()
        self.todo("finish", "1", "--delete-ignored", "api:.env",
                  "--delete-ignored", "api:로컬 데이터.db", "--delete-ignored", "api:logs/")
        self.assertFalse(self.wt(self.name).exists())

    def test_regenerable_folders_do_not_stop(self):
        self.ignored_files()
        wt = self.wt(self.name)
        (wt / ".env").unlink()
        (wt / "로컬 데이터.db").unlink()
        (wt / "logs" / "f").unlink()
        self.todo("finish", "1")
        self.assertFalse(wt.exists())

    def test_cancel_keeps_a_branch_with_commits(self):
        self.commit_in(self.wt(self.name))
        out = self.todo("cancel", "1")
        self.assertIn("todo/" + self.name, out)
        self.assertIn("todo/" + self.name, git(self.repo("api"), "branch", "--list", "todo/*"))
        self.assertFalse(self.wt(self.name).exists())
        self.assertIn("| 001 | first | 취소 |", (self.project / "TODO" / "HISTORY.md").read_text())


class FinishTwoReposTest(ProjectCase):
    repos = ("api", "web")

    def test_nothing_is_removed_until_every_repo_is_merged(self):
        self.init()
        self.todo("add", "--title", "x", "--slug", "x", "--repo", "api", "--repo", "web")
        self.todo("set", "1", "--status", "계획 확인 중", "--screen", "없음")
        self.todo("start", "1")
        self.todo("set", "1", "--status", "배포 대기")
        for repo in self.repos:
            self.commit_in(self.wt("001-x", repo))
        for i, repo in enumerate(self.repos):
            git(self.repo(repo), "merge", "-q", "--no-ff", "-m", "m", "todo/001-x")
            git(self.repo(repo), "push", "-q", "origin", "main")
            self.todo("finish", "1", ok=i == 1)
            for r in self.repos:
                self.assertEqual(self.wt("001-x", r).exists(), i == 0)


class CopyTest(ProjectCase):
    """Git-ignored files that config.json lists under copy."""

    repos = ("api", "web")
    SECRET = "s3cr3t-marker"

    def setUp(self):
        super().setUp()
        self.init()
        for name in self.repos:
            repo = self.repo(name)
            (repo / ".gitignore").write_text(".env\nsecrets/\nnode_modules/\n")
            git(repo, "add", ".")
            git(repo, "commit", "-qm", "ignore")
            git(repo, "push", "-q", "origin", "main")
            (repo / ".env").write_text(f"KEY={self.SECRET}-{name}\n")
            (repo / ".env").chmod(0o600)
            (repo / "secrets").mkdir()
            (repo / "secrets" / "key.txt").write_text(self.SECRET)

    def todo(self, *args, ok=True):
        out = super().todo(*args, ok=ok)
        self.assertNotIn(self.SECRET, out)
        return out

    def planned(self, *repos):
        args = [x for r in repos for x in ("--repo", r)]
        self.todo("add", "--title", "x", "--slug", "x", *args)
        self.todo("set", "1", "--status", "계획 확인 중", "--screen", "없음")

    def assertNotStarted(self):
        for name in self.repos:
            self.assertEqual(git(self.repo(name), "branch", "--list", "todo/*"), "")
        self.assertFalse(self.worktrees.exists())
        self.assertIn("계획 확인 중", self.index())

    def test_new_config_has_the_optional_keys(self):
        for repo in self.config()["repos"]:
            self.assertEqual((repo["copy"], repo["screen"]), ([], None))

    def test_only_listed_files_are_copied_before_setup(self):
        self.configure("api", copy=[".env", "secrets/key.txt"], setup=["test -f .env"])
        self.planned("api", "web")
        out = self.todo("start", "1")
        self.assertIn("secrets/key.txt", out)
        wt = self.wt("001-x")
        self.assertEqual((wt / ".env").read_bytes(), (self.repo("api") / ".env").read_bytes())
        self.assertEqual((wt / ".env").stat().st_mode & 0o777, 0o600)
        self.assertTrue((wt / "secrets" / "key.txt").exists())
        self.assertFalse((self.wt("001-x", "web") / ".env").exists())
        self.assertEqual(git(wt, "status", "--porcelain"), "")

    def test_old_config_without_the_keys_works(self):
        config = self.config()
        for repo in config["repos"]:
            del repo["copy"], repo["screen"]
        (self.project / "TODO" / "config.json").write_text(json.dumps(config))
        self.planned("api")
        self.todo("start", "1")
        self.todo("cancel", "1")

    def test_missing_original_creates_nothing(self):
        self.configure("web", copy=[".env.local"])
        self.planned("api", "web")
        self.assertIn(".env.local", self.todo("start", "1", ok=False))
        self.assertNotStarted()

    def test_bad_paths_create_nothing(self):
        self.planned("api")
        outside = self.project / "outside.txt"
        outside.write_text("x")
        for value in (["../outside.txt"], [str(outside)], ["secrets"], [""], [".git/config"], [1], ".env"):
            with self.subTest(value):
                self.configure("api", copy=value)
                self.assertIn("중단:", self.todo("start", "1", ok=False))
                self.assertNotStarted()

    def test_file_that_git_would_see_is_refused_and_undone(self):
        (self.repo("web") / "visible.txt").write_text("x")
        self.configure("api", copy=[".env"])
        self.planned("api", "web")
        for name in ("visible.txt", "a.txt"):  # untracked, tracked
            self.configure("web", copy=[name])
            self.assertIn(name, self.todo("start", "1", ok=False))
            self.assertNotStarted()

    def test_folder_link_out_of_the_worktree_is_refused(self):
        other = self.tmp / "elsewhere"
        other.mkdir()
        repo = self.repo("api")
        (repo / "link").symlink_to(other)
        (repo / ".gitignore").write_text("*.key\n")
        git(repo, "add", "link", ".gitignore")
        git(repo, "commit", "-qm", "link")
        git(repo, "push", "-q", "origin", "main")
        (other / "a.key").write_text("original")
        self.configure("api", copy=["link/a.key"])
        self.planned("api")
        self.todo("start", "1", ok=False)
        self.assertEqual((other / "a.key").read_text(), "original")
        self.assertNotStarted()

    def test_unchanged_copy_is_removed_without_asking(self):
        for i, command in enumerate(("cancel", "finish"), 1):
            self.configure("api", copy=[".env", "secrets/key.txt"])
            item = self.started(command)
            self.todo("set", str(i), "--status", "배포 대기")
            self.todo(command, str(i))
            self.assertFalse(self.wt(item).exists())
            self.assertTrue((self.repo("api") / ".env").exists())

    def test_changed_copy_stops(self):
        self.configure("api", copy=[".env"])
        copy = self.wt(self.started()) / ".env"
        original = self.repo("api") / ".env"
        text = original.read_text()
        copy.write_text(text.replace("KEY", "YEK"))  # same size
        stat = original.stat()
        os.utime(copy, ns=(stat.st_atime_ns, stat.st_mtime_ns))
        self.todo("set", "1", "--status", "배포 대기")
        for command in ("finish", "cancel"):
            out = self.todo(command, "1", ok=False)
            self.assertIn("api:.env ", out)
            self.assertIn("원본과 다름", out)
            self.assertTrue(copy.exists())
        self.todo("cancel", "1", "--delete-ignored", "api:.env")
        self.assertFalse(copy.exists())
        self.assertEqual(original.read_text(), text)

    def test_copy_without_an_original_stops(self):
        self.configure("api", copy=[".env"])
        copy = self.wt(self.started()) / ".env"
        original = self.repo("api") / ".env"
        original.unlink()
        self.assertIn("원본 없음", self.todo("cancel", "1", ok=False))
        original.symlink_to(copy)  # looks the same, but would be lost with the worktree
        self.assertIn("원본 없음", self.todo("cancel", "1", ok=False))
        self.assertTrue(copy.exists())

    def test_other_files_next_to_a_copy_still_stop(self):
        self.configure("api", copy=["secrets/key.txt"])
        wt = self.wt(self.started())
        (wt / "secrets" / "deep").mkdir()
        (wt / "secrets" / "deep" / "new.txt").write_text(self.SECRET)
        out = self.todo("cancel", "1", ok=False)
        self.assertIn("api:secrets/deep/new.txt ", out)
        self.assertNotIn("key.txt", out)
        self.todo("cancel", "1", "--delete-ignored", "api:secrets/deep/new.txt")
        self.assertFalse(wt.exists())

    def test_changed_copy_inside_a_regenerable_folder_stops(self):
        (self.repo("api") / "node_modules").mkdir()
        (self.repo("api") / "node_modules" / "local.cfg").write_text("a")
        self.configure("api", copy=["node_modules/local.cfg"])
        wt = self.wt(self.started())
        (wt / "node_modules" / "local.cfg").write_text("b")
        self.assertIn("node_modules/local.cfg", self.todo("cancel", "1", ok=False))

    def test_no_repo_is_cleaned_when_one_has_a_changed_copy(self):
        for name in self.repos:
            self.configure(name, copy=[".env"])
        self.planned("api", "web")
        self.todo("start", "1")
        (self.wt("001-x", "web") / ".env").write_text("changed")
        out = self.todo("cancel", "1", ok=False)
        self.assertIn("web:.env ", out)
        self.assertNotIn("api:.env ", out)
        self.assertTrue(self.wt("001-x").exists())

    def test_file_no_longer_listed_is_asked_about(self):
        self.configure("api", copy=[".env"])
        self.started()
        self.configure("api", copy=[])
        self.assertIn("api:.env ", self.todo("cancel", "1", ok=False))


class ReadyTest(ProjectCase):
    """The review input, the screen decision and the gate for 확인 대기."""

    def setUp(self):
        super().setUp()
        self.init()

    def plan(self, item, name="plan.en.md"):
        return self.item(item) / name

    def fill(self, item, key, value):
        path = self.plan(item)
        text, n = re.subn(rf"(?m)^- {key}:.*$", lambda _: f"- {key}: {value}", path.read_text(encoding="utf-8"))
        self.assertEqual(n, 1)
        path.write_text(text, encoding="utf-8")

    def worked(self, **kwargs):
        item = self.started(**kwargs)
        self.commit_in(self.wt(item))
        return item

    def ready(self, *extra, ok=True):
        out = self.todo("set", "1", "--status", "확인 대기", *extra, ok=ok)
        self.assertIn("| 확인 대기 |" if ok else "| 진행 중 |", self.index())
        return out

    # --- screen decision
    def test_start_needs_a_screen_decision(self):
        self.todo("add", "--title", "x", "--slug", "x", "--repo", "api")
        self.todo("set", "1", "--status", "계획 확인 중")
        self.assertIn("--screen", self.todo("start", "1", ok=False))
        self.assertFalse(self.worktrees.exists())
        self.todo("set", "1", "--screen", "있음")
        self.assertIn("\nScreen: yes\n", self.plan("001-x").read_text())
        self.assertIn("\n화면 변경: 있음\n", self.plan("001-x", "plan.ko.md").read_text())
        self.todo("set", "1", "--screen", "없음")
        self.assertIn("\nScreen: no\n", self.plan("001-x").read_text())
        self.todo("start", "1")

    def test_screen_line_is_added_to_an_older_plan(self):
        self.todo("add", "--title", "x", "--slug", "x", "--repo", "api")
        for name, key in (("plan.en.md", "Screen"), ("plan.ko.md", "화면 변경")):
            path = self.plan("001-x", name)
            path.write_text(re.sub(rf"(?m)^{key}:.*\n", "", path.read_text()) + f"\n{key}: in the body\n")
        self.todo("set", "1", "--status", "계획 확인 중")
        self.todo("start", "1", ok=False)
        self.todo("set", "1", "--screen", "없음")
        self.assertRegex(self.plan("001-x").read_text(), r"\nBranch: .*\nScreen: no\n")
        self.assertRegex(self.plan("001-x", "plan.ko.md").read_text(), r"\n브랜치: .*\n화면 변경: 없음\n")
        self.assertIn("Screen: in the body", self.plan("001-x").read_text())
        self.todo("start", "1")

    # --- review input
    def test_review_input(self):
        self.configure("api", verify=["echo out-line; echo err-line >&2"])
        item = self.worked()
        path = self.plan(item)
        text = path.read_text().replace("## Progress log", "```\n## Not a heading\n```\n\n## Progress log\n- STORY-1")
        path.write_text(text + "\nSTORY-2\n")
        out = self.todo("review", "1")
        review = self.item(item) / "review"
        plan = (review / "plan.md").read_text()
        for kept in ("# 001: first", "## Done when", "## Verification", "## Not a heading"):
            self.assertIn(kept, plan)
        for cut in ("STORY", "Progress log", "## Result"):
            self.assertNotIn(cut, plan)
        self.assertIn("+b", (review / "api.diff").read_text())
        checks = (review / "checks.md").read_text()
        for part in ("echo out-line", "exit code 0", "    out-line", "    err-line"):
            self.assertIn(part, checks)
        self.assertEqual(json.loads((review / "commits.json").read_text()),
                         {"api": git(self.wt(item), "rev-parse", "HEAD")})
        self.assertIn(str(review), out)
        self.assertIn(str(self.wt(item)), out)

    def test_review_covers_only_the_work_of_the_item(self):
        item = self.worked()
        self.commit_in(self.repo("api"), "on-main.txt")
        git(self.repo("api"), "push", "-q", "origin", "main")
        self.todo("review", "1")
        self.assertNotIn("on-main.txt", (self.item(item) / "review" / "api.diff").read_text())

    def test_review_handles_text_that_is_not_utf8(self):
        self.configure("api", verify=["printf '\\377\\n'"])
        item = self.started()
        (self.wt(item) / "latin.txt").write_bytes(b"caf\xe9\n")
        git(self.wt(item), "add", ".")
        git(self.wt(item), "commit", "-qm", "latin")
        self.todo("review", "1")
        self.assertIn(b"caf\xe9", (self.item(item) / "review" / "api.diff").read_bytes())

    def test_review_keeps_only_the_end_of_long_output(self):
        self.configure("api", verify=["seq 1 500"])
        item = self.worked()
        self.todo("review", "1")
        checks = (self.item(item) / "review" / "checks.md").read_text()
        self.assertIn("    500\n", checks)
        self.assertNotIn("    300\n", checks)

    def test_failed_check_is_reported_and_recorded(self):
        self.configure("api", verify=["exit 7", "echo second"])
        item = self.worked()
        self.assertIn("exit 7", self.todo("review", "1", ok=False))
        checks = (self.item(item) / "review" / "checks.md").read_text()
        self.assertIn("exit code 7", checks)
        self.assertIn("second", checks)

    def test_review_stops_without_reviewable_work(self):
        item = self.started()
        self.todo("review", "1", ok=False)  # no commits
        self.commit_in(self.wt(item))
        (self.wt(item) / "wip.txt").write_text("x")
        self.assertIn("커밋하지 않은 변경", self.todo("review", "1", ok=False))
        (self.wt(item) / "wip.txt").unlink()
        self.plan(item).write_text(self.plan(item).read_text().replace("## Scope", "```\n## Scope"))
        self.assertIn("코드 블록", self.todo("review", "1", ok=False))
        self.assertFalse((self.item(item) / "review").exists())
        self.todo("set", "1", "--status", "보류")
        self.assertIn("보류", self.todo("review", "1", ok=False))

    def test_review_input_is_not_archived(self):
        item = self.worked()
        self.todo("review", "1")
        self.todo("cancel", "1")
        self.assertTrue((self.item(item, "done") / "plan.en.md").exists())
        self.assertFalse((self.item(item, "done") / "review").exists())

    # --- gate
    def test_normal_item_needs_a_review_of_its_current_commits(self):
        item = self.worked()
        out = self.ready(ok=False)
        self.assertIn("review 001", out)
        self.assertIn("Review:", out)
        self.todo("review", "1")
        self.ready(ok=False)
        self.fill(item, "Review", "1 round, no findings")
        self.commit_in(self.wt(item), "later.txt")
        self.assertIn("review 001", self.ready(ok=False))
        self.todo("review", "1")
        self.ready()

    def test_review_line_may_continue_below(self):
        item = self.worked()
        self.todo("review", "1")
        self.fill(item, "Review", "\n  - round 1: fixed x")
        self.ready()

    def test_small_item_needs_no_independent_review(self):
        self.worked(size="작음")
        self.ready()

    def test_only_from_work_in_progress(self):
        self.todo("add", "--title", "x", "--slug", "x", "--size", "작음", "--repo", "api")
        self.todo("set", "1", "--screen", "없음")
        self.assertIn("대기", self.todo("set", "1", "--status", "확인 대기", ok=False))

    def test_changed_screen_needs_a_check(self):
        item = self.worked(size="작음", screen="있음")
        self.assertIn("Screen check:", self.ready(ok=False))
        self.ready("--screen-unchecked", ok=False)  # still needs a written reason
        self.fill(item, "Screen check", "Not checked - no browser")
        self.assertIn("--screen-unchecked", self.ready(ok=False))
        self.ready("--screen-unchecked")

    def test_checked_screen_is_ready(self):
        item = self.worked(size="작음", screen="있음")
        self.fill(item, "Screen check", "abc1234, opened the page, the button works")
        self.ready()


if __name__ == "__main__":
    unittest.main()
