#!/usr/bin/env python3
"""Mechanical steps of the todo-flow skill. Python 3.9+, stdlib only."""
import argparse
import datetime
import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

TEMPLATES = Path(__file__).resolve().parent.parent / "templates"
STATUSES = ["대기", "계획 확인 중", "진행 중", "확인 대기", "배포 대기", "보류"]
SIZES = ["작음", "보통", "큼"]
# Ignored folders that a setup command recreates. Any other ignored file needs the user's yes.
REGENERABLE = {"node_modules", ".venv", "__pycache__", ".pytest_cache", ".mypy_cache", ".ruff_cache"}
COLUMNS = ["number", "title", "size", "status", "repos", "branch", "next"]


class Stop(Exception):
    """A condition the user has to resolve."""


def git(cwd, *args, check=True):
    r = subprocess.run(["git", *args], cwd=str(cwd), text=True, capture_output=True)
    if check and r.returncode:
        raise Stop(f"git {' '.join(args)} ({cwd})\n{r.stderr.strip()}")
    return r.stdout.strip() if r.returncode == 0 else None


def clean_cell(text):
    if "|" in text or "\n" in text:
        raise Stop("표를 깨뜨리는 문자(|, 줄바꿈)는 쓸 수 없습니다.")
    return text.strip()


class Project:
    def __init__(self, root):
        self.root = root
        self.todo = root / "TODO"
        path = self.todo / "config.json"
        if not path.exists():
            raise Stop(f"{path} 이 없습니다. 먼저 init 을 실행하세요.")
        self.config = json.loads(path.read_text(encoding="utf-8"))
        self.repos = {r["name"]: r for r in self.config["repos"]}

    @classmethod
    def find(cls, start):
        for folder in [start, *start.parents]:
            if (folder / "TODO" / "config.json").exists():
                return cls(folder)
        raise Stop("TODO/config.json 을 찾지 못했습니다. --root 로 프로젝트 폴더를 지정하세요.")

    # --- index -----------------------------------------------------------
    @property
    def index_path(self):
        return self.todo / "TODO.md"

    def rows(self):
        out = {}
        for line in self.index_path.read_text(encoding="utf-8").splitlines():
            cells = [c.strip() for c in line.strip().strip("|").split("|")]
            if re.fullmatch(r"\d{3,}", cells[0]) and len(cells) == len(COLUMNS):
                out[cells[0]] = dict(zip(COLUMNS, cells))
        return out

    def write_row(self, number, row):
        """Replace the row for number, append it if new, or delete it when row is None."""
        new = None if row is None else "| " + " | ".join(clean_cell(row[c]) for c in COLUMNS) + " |"
        lines, done = [], False
        for line in self.index_path.read_text(encoding="utf-8").rstrip("\n").splitlines():
            if re.match(rf"\|\s*{number}\s*\|", line):
                done = True
                if new:
                    lines.append(new)
            else:
                lines.append(line)
        if new and not done:
            last = max(i for i, line in enumerate(lines) if line.startswith("|"))
            lines.insert(last + 1, new)
        self.index_path.write_text("\n".join(lines) + "\n", encoding="utf-8")

    def next_number(self):
        used = [0]
        for folder in ("items", "done"):
            used += [int(m.group()) for p in (self.todo / folder).iterdir()
                     if (m := re.match(r"\d+", p.name))]
        history = (self.todo / "HISTORY.md").read_text(encoding="utf-8")
        used += [int(n) for n in re.findall(r"^\|\s*(\d+)\s*\|", history, re.M)]
        used += [int(n) for n in self.rows()]
        return f"{max(used) + 1:03d}"

    def item(self, number):
        number = f"{int(number):03d}"
        found = [p for p in (self.todo / "items").iterdir() if p.name.split("-")[0] == number]
        row = self.rows().get(number)
        if len(found) != 1 or row is None:
            raise Stop(f"{number} 항목을 items/ 와 TODO.md 에서 찾지 못했습니다.")
        return number, found[0], row

    def set_header(self, folder, en, ko, value):
        """Replace one header line in both plans."""
        for name, key in (("plan.en.md", en), ("plan.ko.md", ko)):
            path = folder / name
            if path.exists():
                text = path.read_text(encoding="utf-8")
                path.write_text(re.sub(rf"^{key}:.*$", lambda _: f"{key}: {value}", text, count=1, flags=re.M),
                                encoding="utf-8")

    def set_status(self, folder, status):
        self.set_header(folder, "Status", "상태", status)

    # --- git -------------------------------------------------------------
    def item_repos(self, row):
        names = [n.strip() for n in row["repos"].split(",") if n.strip() not in ("", "-")]
        for name in names:
            if name not in self.repos:
                raise Stop(f"config.json 에 없는 저장소입니다: {name}")
        return [self.repos[n] for n in dict.fromkeys(names)]

    def repo_cell(self, names):
        """Validated table cell for repo names given by the user."""
        cell = ", ".join(r["name"] for r in self.item_repos({"repos": ",".join(names)}))
        if names and not cell:
            raise Stop("저장소 이름이 비어 있습니다.")
        return cell or "-"

    def repo_path(self, repo):
        return (self.root / repo["path"]).resolve()

    def worktree(self, folder, repo):
        base = self.root / Path(self.config["worktreeRoot"]).expanduser()
        return base.resolve() / self.config["project"] / folder.name / repo["name"]

    def branch(self, folder):
        return self.config["branchPrefix"] + folder.name

    def base_ref(self, repo):
        """Fetch and return the ref new work starts from."""
        path = self.repo_path(repo)
        if "origin" in (git(path, "remote") or "").split():
            git(path, "fetch", "--quiet", "origin")
            return "origin/" + repo["baseBranch"]
        return repo["baseBranch"]

    def archive(self, number, folder, row, result, note):
        self.set_status(folder, result)
        shutil.move(str(folder), str(self.todo / "done" / folder.name))
        with (self.todo / "HISTORY.md").open("a", encoding="utf-8") as f:
            f.write(f"| {number} | {row['title']} | {result} | {datetime.date.today()} | {note} |\n")
        self.write_row(number, None)


def has_branch(path, branch):
    return git(path, "rev-parse", "--verify", "--quiet", "refs/heads/" + branch, check=False) is not None


def pr_merged(path, branch, tip):
    """True only when GitHub reports a merged PR whose head is exactly our tip."""
    if not shutil.which("gh"):
        return False
    r = subprocess.run(["gh", "pr", "view", branch, "--json", "state,headRefOid"],
                       cwd=str(path), text=True, capture_output=True)
    if r.returncode:
        return False
    info = json.loads(r.stdout)
    return info.get("state") == "MERGED" and info.get("headRefOid") == tip


def detect_base(path, name, chosen):
    """The base branch the user chose, or the one that is clear from the repo."""
    refs = git(path, "for-each-ref", "--format=%(refname)", "refs/heads", "refs/remotes/origin").splitlines()
    local = [r[len("refs/heads/"):] for r in refs if r.startswith("refs/heads/")]
    known = {*local, *(r[len("refs/remotes/origin/"):] for r in refs if r.startswith("refs/remotes/"))} - {"HEAD"}
    current = git(path, "symbolic-ref", "--quiet", "--short", "HEAD", check=False)
    if current and local in ([], [current]):  # the only branch; not born yet in a repo without commits
        known.add(current)
    else:
        current = None
    if chosen:
        if chosen not in known:
            raise Stop(f"{name}: {chosen} 브랜치가 로컬에도 origin 에도 없습니다.")
        return chosen
    head = git(path, "symbolic-ref", "--quiet", "--short", "refs/remotes/origin/HEAD", check=False)
    for branch in (head and head.split("/", 1)[1], "main", "master", current):
        if branch in known:
            return branch
    raise Stop(f"{name}: 기준 브랜치를 알 수 없습니다. 사용자에게 확인하고 --base {name}=<브랜치> 로 지정하세요.")


def cmd_init(root, a):
    todo = root / "TODO"
    if (todo / "config.json").exists():
        raise Stop(f"{todo / 'config.json'} 이 이미 있습니다.")
    project = a.project or root.name
    repos, bases = [], {}
    for value in a.base:
        name, _, branch = value.partition("=")
        if not name or not branch:
            raise Stop(f"--base 는 <저장소>=<브랜치> 로 쓰세요: {value}")
        bases[name] = branch
    for rel in a.repo:
        path = (root / rel).resolve()
        top = git(path, "rev-parse", "--show-toplevel", check=False) if path.is_dir() else None
        if top is None or Path(top).resolve() != path:
            raise Stop(f"git 저장소의 최상위 폴더가 아닙니다: {path}")
        name = project if path == root else path.name
        repos.append({"name": name, "path": rel, "baseBranch": detect_base(path, name, bases.pop(name, None)),
                      "setup": [], "verify": []})
    if len({r["name"] for r in repos}) != len(repos):
        raise Stop("저장소 폴더 이름이 겹칩니다.")
    if bases:
        raise Stop(f"--base 에 적은 이름이 --repo 에 없습니다: {', '.join(bases)}")
    for name in ("items", "done"):
        (todo / name).mkdir(parents=True, exist_ok=True)
    for name in ("TODO.md", "HISTORY.md"):
        if not (todo / name).exists():
            shutil.copyfile(TEMPLATES / name, todo / name)
    config = {"project": project, "worktreeRoot": a.worktree_root, "branchPrefix": "todo/", "repos": repos}
    (todo / "config.json").write_text(json.dumps(config, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    if git(root, "rev-parse", "--show-toplevel", check=False):  # also when the root itself is not in repos
        exclude = Path(git(root, "rev-parse", "--path-format=absolute", "--git-common-dir")) / "info" / "exclude"
        pattern = "/" + re.sub(r"([\\*?\[])", r"\\\1", git(root, "rev-parse", "--show-prefix")) + "TODO/"
        exclude.parent.mkdir(exist_ok=True)
        text = exclude.read_text(encoding="utf-8") if exclude.exists() else ""
        if pattern not in text.splitlines():
            exclude.write_text(text + ("" if not text or text.endswith("\n") else "\n") + pattern + "\n",
                               encoding="utf-8")
    print(f"만들었습니다: {todo}")
    for r in repos:
        print(f"{r['name']}: 기준 브랜치 {r['baseBranch']}")
    print("기준 브랜치가 맞는지 확인하고(baseBranch), config.json 의 setup, verify 명령을 채우세요.")


def cmd_add(p, a):
    if not re.fullmatch(r"[a-z0-9]+(-[a-z0-9]+)*", a.slug):
        raise Stop("slug 는 영어 소문자, 숫자, 하이픈만 쓸 수 있습니다.")
    title = clean_cell(a.title)
    row = {"title": title, "size": a.size, "status": "대기", "repos": p.repo_cell(a.repo),
           "branch": "-", "next": "계획 세우기"}
    number = row["number"] = p.next_number()
    folder = p.todo / "items" / f"{number}-{a.slug}"
    folder.mkdir()
    values = {"number": number, "title": title, "size": a.size, "repos": row["repos"],
              "branch": p.branch(folder) if a.repo else "-", "date": str(datetime.date.today())}
    for name in ("plan.en.md", "plan.ko.md"):
        text = (TEMPLATES / name).read_text(encoding="utf-8")
        text = re.sub(r"\{\{(\w+)\}\}", lambda m: values[m.group(1)], text)
        (folder / name).write_text(text, encoding="utf-8")
    p.write_row(number, row)
    print(folder)


def cmd_set(p, a):
    number, folder, row = p.item(a.number)
    if a.repo:
        if row["status"] not in ("대기", "계획 확인 중") or row["branch"] not in ("", "-"):
            raise Stop(f"저장소는 시작하기 전에만 바꿀 수 있습니다 (지금: {row['status']}, 브랜치: {row['branch']}).")
        row["repos"] = p.repo_cell(a.repo)
    if a.next is not None:
        row["next"] = clean_cell(a.next) or "-"
    if a.status:
        row["status"] = a.status
    p.write_row(number, row)
    if a.status:
        p.set_status(folder, a.status)
    if a.repo:
        p.set_header(folder, "Repos", "저장소", row["repos"])
        p.set_header(folder, "Branch", "브랜치", p.branch(folder))
    print(f"{number}: {row['status']} / {row['repos']} / {row['next']}")


def check_free(repo, path, target, branch):
    if has_branch(path, branch):
        raise Stop(f"{repo['name']}: {branch} 브랜치가 이미 있습니다.")
    if target.exists():
        raise Stop(f"작업 폴더가 이미 있습니다: {target}")
    if f"worktree {target}" in git(path, "worktree", "list", "--porcelain").splitlines():
        raise Stop(f"{repo['name']}: 폴더는 없지만 git에 작업 폴더로 등록되어 있습니다: {target}")


def undo_start(branch, tried):
    """Remove what a failed start created; returns what is left."""
    left = []
    for path, target, tip, folders in reversed(tried):
        git(path, "worktree", "remove", "--force", "--force", str(target), check=False)
        if target.exists():
            left.append(str(target))
        # update-ref deletes the branch only while it still points at the start commit
        if has_branch(path, branch) and (
                target.exists() or git(path, "update-ref", "-d", "refs/heads/" + branch, tip, check=False) is None):
            left.append(f"{path}: {branch}")
        for folder in folders:
            try:
                folder.rmdir()
            except OSError:  # never created, or in use by something else
                pass
    return left


def cmd_start(p, a):
    number, folder, row = p.item(a.number)
    if row["status"] != "계획 확인 중":
        raise Stop(f"상태가 '계획 확인 중'일 때만 시작할 수 있습니다 (지금: {row['status']}).")
    branch, plan, repos = p.branch(folder), [], p.item_repos(row)
    if not repos:
        raise Stop(f"저장소가 정해지지 않은 항목입니다. set {number} --repo <이름> 으로 먼저 정하세요.")
    for repo in repos:
        path, target = p.repo_path(repo), p.worktree(folder, repo)
        base = p.base_ref(repo)
        tip = git(path, "rev-parse", "--verify", "--quiet", base + "^{commit}")
        check_free(repo, path, target, branch)
        plan.append((repo, path, target, base, tip))
    tried = []
    try:
        for repo, path, target, _, tip in plan:
            check_free(repo, path, target, branch)  # again: fetching took a while
            tried.append((path, target, tip, [d for d in target.parents if not d.exists()]))
            target.parent.mkdir(parents=True, exist_ok=True)
            git(path, "worktree", "add", "--quiet", "--no-track", "-b", branch, str(target), tip)
    except (Stop, OSError, KeyboardInterrupt) as e:
        left = undo_start(branch, tried)
        raise Stop(f"{e}\n" + ("되돌리지 못하고 남은 것이 있습니다:\n" + "\n".join("  " + x for x in left) if left
                               else "만들던 브랜치와 작업 폴더는 모두 되돌렸습니다."))
    row.update(status="진행 중", branch=branch, next="구현")
    p.write_row(number, row)
    p.set_status(folder, "진행 중")
    failed = []
    for repo, _, target, base, _ in plan:
        print(f"{repo['name']}: {target} ({branch} <- {base})", flush=True)
        for command in repo.get("setup", []):
            if subprocess.run(command, shell=True, cwd=str(target)).returncode:
                failed.append(f"{repo['name']}: {command}")
                break
    if failed:
        raise Stop("작업 폴더는 만들었지만 준비 명령이 실패했습니다. 작업 폴더에서 직접 해결하세요.\n" + "\n".join(failed))


def ignored_files(target):
    """Git-ignored paths in a worktree that nothing can bring back once it is removed."""
    entries = git(target, "status", "--porcelain", "-z", "--ignored", "--untracked-files=normal").split("\0")
    paths = [e[3:] for e in entries if e.startswith("!! ")]
    return [x for x in paths if x.rstrip("/").rsplit("/", 1)[-1] not in REGENERABLE]


def checkouts(p, folder, row, approved):
    """Existing worktrees/branches of an item; stops before anything that would be lost."""
    branch, out, at_risk = p.branch(folder), [], []
    for repo in p.item_repos(row):
        path, target = p.repo_path(repo), p.worktree(folder, repo)
        if target.exists():
            # explicit, because status.showUntrackedFiles=no hides them here and in `git worktree remove`
            if git(target, "status", "--porcelain", "--untracked-files=normal"):
                raise Stop(f"커밋하지 않은 변경이 있습니다: {target}")
            current = git(target, "branch", "--show-current")
            if current != branch:
                raise Stop(f"{target} 가 {branch} 가 아니라 '{current}' 에 있습니다.")
            at_risk += [(f"{repo['name']}:{x}", target / x) for x in ignored_files(target)]
        if has_branch(path, branch):
            out.append((repo, path, target, git(path, "rev-parse", "refs/heads/" + branch)))
    left = [(name, full) for name, full in at_risk if name not in approved]
    if left:
        raise Stop("git에 없어서 지우면 되돌릴 수 없는 파일이 작업 폴더에 있습니다. 아무것도 지우지 않았습니다.\n"
                   + "\n".join(f"  {name}  ({full})" for name, full in left)
                   + "\n사용자에게 이 목록을 보여주고 지울지, 옮길지 물어보세요. 지우라고 한 것만 "
                   "--delete-ignored '<저장소>:<경로>' 로 하나씩 넘기세요.")
    return branch, out


def is_ancestor(path, tip, base):
    return git(path, "merge-base", "--is-ancestor", tip, base, check=False) is not None


def remove_worktrees(branch, found):
    """Remove only the checkouts. Branches stay as history; returns the note for HISTORY.md."""
    for _, path, target, _ in found:
        if target.exists():
            git(path, "worktree", "remove", str(target))
    return f"{branch} (" + ", ".join(f"{r['name']} {tip[:10]}" for r, _, _, tip in found) + ")" if found else ""


def cmd_finish(p, a):
    number, folder, row = p.item(a.number)
    if row["status"] != "배포 대기":
        raise Stop(f"상태가 '배포 대기'일 때만 마무리할 수 있습니다 (지금: {row['status']}).")
    branch, found = checkouts(p, folder, row, a.delete_ignored)
    kept = [repo["name"] for repo, *_ in found]
    missing = [r["name"] for r in p.item_repos(row) if r["name"] not in kept]
    if missing and not a.merged_confirmed:
        raise Stop(f"{', '.join(missing)}: {branch} 브랜치가 없어서 합쳐졌는지 확인할 수 없습니다. "
                   "합친 뒤 지운 것인지 사용자에게 확인한 뒤 --merged-confirmed 를 쓰세요.")
    for repo, path, _, tip in found:
        if not (is_ancestor(path, tip, p.base_ref(repo)) or a.merged_confirmed or pr_merged(path, branch, tip)):
            raise Stop(f"{repo['name']}: {branch} 가 {repo['baseBranch']} 에 합쳐졌는지 확인하지 못했습니다. "
                       "스쿼시로 합쳤다면 사용자에게 확인한 뒤 --merged-confirmed 를 쓰세요.")
    note = remove_worktrees(branch, found)
    p.archive(number, folder, row, "완료", note)
    print(f"{number}: 완료. done/{folder.name} 으로 옮겼습니다. "
          + (f"브랜치는 남겨 두었습니다: {note}" if note else "남아 있는 브랜치가 없습니다."))


def cmd_cancel(p, a):
    number, folder, row = p.item(a.number)
    branch, found = checkouts(p, folder, row, a.delete_ignored)
    note = remove_worktrees(branch, found)
    p.archive(number, folder, row, "취소", note)
    print(f"{number}: 취소. " + (f"브랜치는 남겨 두었습니다: {note}" if note else "만든 브랜치가 없습니다."))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", help="TODO/ 가 있는 프로젝트 폴더 (기본: 현재 폴더에서 위로 찾음)")
    sub = parser.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("init", help="TODO/ 폴더와 설정 만들기")
    s.add_argument("--project")
    s.add_argument("--worktree-root", default="~/worktrees", help="상대 경로는 프로젝트 폴더 기준 (기본: %(default)s)")
    s.add_argument("--repo", action="append", required=True, help="프로젝트 폴더 기준 경로 (여러 번 가능)")
    s.add_argument("--base", action="append", default=[], metavar="저장소=브랜치",
                   help="기준 브랜치를 직접 지정 (여러 번 가능, 기본: 자동으로 찾음)")
    s = sub.add_parser("add", help="새 항목 등록")
    s.add_argument("--title", required=True)
    s.add_argument("--slug", required=True)
    s.add_argument("--size", choices=SIZES, default="보통")
    s.add_argument("--repo", action="append", default=[])
    s = sub.add_parser("set", help="상태, 다음 할 일, 저장소 바꾸기")
    s.add_argument("number", type=int)
    s.add_argument("--status", choices=STATUSES)
    s.add_argument("--next")
    s.add_argument("--repo", action="append", default=[], help="저장소 목록을 새로 정함, 시작 전에만 (여러 번 가능)")
    s = sub.add_parser("start", help="브랜치와 작업 폴더 만들기")
    s.add_argument("number", type=int)
    s = sub.add_parser("finish", help="합쳐진 항목 정리")
    s.add_argument("number", type=int)
    s.add_argument("--merged-confirmed", action="store_true", help="사용자가 합쳤다고 확인한 경우에만")
    s = sub.add_parser("cancel", help="항목 취소 (브랜치는 남김)")
    s.add_argument("number", type=int)
    for name in ("finish", "cancel"):
        sub.choices[name].add_argument("--delete-ignored", action="append", default=[], metavar="저장소:경로",
                                       help="사용자가 지워도 된다고 한 git 무시 파일 (여러 번 가능)")
    a = parser.parse_args()
    start = Path(a.root).expanduser().resolve() if a.root else Path.cwd().resolve()
    try:
        if a.cmd == "init":
            cmd_init(start, a)
        else:
            project = Project(start) if a.root else Project.find(start)
            globals()["cmd_" + a.cmd](project, a)
    except Stop as e:
        print(f"중단: {e}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
