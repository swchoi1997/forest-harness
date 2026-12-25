import json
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
        self.todo("set", "1", "--status", "계획 확인 중")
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
        self.todo("set", "1", "--status", "계획 확인 중")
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
        self.todo("set", "1", "--status", "계획 확인 중")
        self.todo("start", "1")
        for repo in self.repos:
            self.assertEqual(git(self.wt("001-x", repo), "branch", "--show-current"), "todo/001-x")
        self.assertTrue((self.wt("001-x") / "b.txt").exists())
        self.assertEqual(git(self.repo("api"), "branch", "--show-current"), "main")
        self.assertRegex(self.index(), r"\| 진행 중 \| api, web \| todo/001-x \|")

    def test_conflict_in_one_repo_creates_nothing(self):
        git(self.repo("web"), "branch", "todo/001-x")
        self.todo("add", "--title", "x", "--slug", "x", "--repo", "api", "--repo", "web")
        self.todo("set", "1", "--status", "계획 확인 중")
        self.todo("start", "1", ok=False)
        self.assertEqual(git(self.repo("api"), "branch", "--list", "todo/*"), "")
        self.assertIn("계획 확인 중", self.index())

    def test_item_without_repos_does_not_start(self):
        self.todo("add", "--title", "x", "--slug", "x")
        self.todo("set", "1", "--status", "계획 확인 중")
        self.assertIn("--repo", self.todo("start", "1", ok=False))
        self.assertIn("계획 확인 중", self.index())

    def planned(self):
        self.todo("add", "--title", "x", "--slug", "x", "--repo", "api", "--repo", "web")
        self.todo("set", "1", "--status", "계획 확인 중")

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
        self.todo("set", "1", "--status", "계획 확인 중")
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
        for status in ("대기", "진행 중", "확인 대기", "보류"):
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
        self.todo("set", "1", "--status", "계획 확인 중")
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


if __name__ == "__main__":
    unittest.main()
