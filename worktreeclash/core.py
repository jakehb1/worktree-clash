"""Core logic: find what each branch/worktree changed since the base, and where they collide.

Stdlib only. Shells out to `git` (needs git >= 2.38 for `git merge-tree --write-tree`).
"""
import os
import re
import subprocess
from itertools import combinations

HUNK_RE = re.compile(r"^@@ -(\d+)(?:,(\d+))? \+\d+(?:,\d+)? @@")


class GitError(RuntimeError):
    pass


def git(repo, *args, ok=(0,), env=None):
    p = subprocess.run(["git", "-C", repo] + list(args), capture_output=True, text=True, env=env)
    if p.returncode not in ok:
        raise GitError("git %s failed (%d): %s" % (" ".join(args), p.returncode, p.stderr.strip()))
    return p


def git_out(repo, *args):
    return git(repo, *args).stdout.strip()


# ---------------------------------------------------------------- targets

def list_worktrees(repo):
    """Return [{'path','branch','head'}] from `git worktree list --porcelain`."""
    out = git_out(repo, "worktree", "list", "--porcelain")
    wts, cur = [], {}
    for line in out.splitlines() + [""]:
        if not line.strip():
            if cur:
                wts.append(cur)
            cur = {}
            continue
        key, _, val = line.partition(" ")
        if key == "worktree":
            cur["path"] = val
        elif key == "HEAD":
            cur["head"] = val
        elif key == "branch":
            cur["branch"] = val[len("refs/heads/"):] if val.startswith("refs/heads/") else val
        elif key == "detached":
            cur["branch"] = None
    return wts


def check_git_version(repo="."):
    out = git_out(repo, "--version")
    m = re.search(r"(\d+)\.(\d+)", out)
    if not m or (int(m.group(1)), int(m.group(2))) < (2, 38):
        raise GitError("need git >= 2.38 for `git merge-tree --write-tree` (found: %s)" % out)


def resolve_targets(repo, base, names=None, dirty=False):
    """Pick what to compare. Explicit names win; else every worktree except the base.

    Returns [{'name','ref','path','dirty'}]. With dirty=True, uncommitted tracked
    changes in a worktree are snapshotted with `git stash create` (no side effects).
    """
    base_sha = git_out(repo, "rev-parse", "--verify", base + "^{commit}")
    targets = []
    if names:
        for n in names:
            git_out(repo, "rev-parse", "--verify", n + "^{commit}")
            targets.append({"name": n, "ref": n, "path": None, "dirty": False})
        return targets
    for wt in list_worktrees(repo):
        name = wt.get("branch") or ("detached@" + wt.get("head", "")[:8])
        if wt.get("branch") == base:
            continue
        ref = wt.get("head")
        if not ref:
            continue
        is_dirty = False
        if dirty and os.path.isdir(wt["path"]):
            # throwaway snapshot commit; identity is set so it works on boxes with no git user
            env = dict(os.environ, GIT_AUTHOR_NAME="worktree-clash", GIT_AUTHOR_EMAIL="wc@localhost",
                       GIT_COMMITTER_NAME="worktree-clash", GIT_COMMITTER_EMAIL="wc@localhost")
            snap = git(wt["path"], "stash", "create", env=env).stdout.strip()
            if snap:
                ref, is_dirty = snap, True
        if not is_dirty and ref == base_sha:
            continue  # nothing to compare yet
        targets.append({"name": name, "ref": ref, "path": wt["path"], "dirty": is_dirty})
    if not targets:  # no worktrees besides base: fall back to local branches
        for b in git_out(repo, "for-each-ref", "--format=%(refname:short)", "refs/heads").splitlines():
            if b and b != base:
                targets.append({"name": b, "ref": b, "path": None, "dirty": False})
    return targets


# ---------------------------------------------------------------- diffs

def parse_diff(text):
    """Parse `git diff -U0` output into {path: [(start, end), ...]} on the base side.

    Pure insertions (old count 0) become a zero-width point (n, n) meaning "after line n".
    New files map to [(0, 0)]; deleted files cover their whole old range.
    """
    files, cur = {}, None
    for line in text.splitlines():
        if line.startswith("diff --git "):
            cur = None
        elif line.startswith("--- "):
            old = line[4:]
            cur_old = None if old == "/dev/null" else old[2:]
        elif line.startswith("+++ "):
            new = line[4:]
            cur = cur_old if cur_old is not None else new[2:]
            files.setdefault(cur, [])
        elif line.startswith("@@") and cur is not None:
            m = HUNK_RE.match(line)
            if not m:
                continue
            start = int(m.group(1))
            count = 1 if m.group(2) is None else int(m.group(2))
            if count == 0:
                files[cur].append((start, start))
            else:
                files[cur].append((start, start + count - 1))
    return files


def changed_ranges(repo, base, ref):
    mb = git_out(repo, "merge-base", base, ref)
    diff = git(repo, "diff", "-U0", "--no-color", "--no-renames", "--no-ext-diff", mb, ref).stdout
    return parse_diff(diff)


def ranges_touch(a, b, near):
    """True if two base-side line ranges overlap or sit within `near` lines of each other."""
    return a[0] - near <= b[1] and b[0] - near <= a[1]


def close_hunks(ra, rb, near):
    hits = []
    for x in ra:
        for y in rb:
            if ranges_touch(x, y, near):
                hits.append((x, y))
    return hits


# ---------------------------------------------------------------- merge check

def merge_conflicts(repo, a, b):
    """Ask git for the real answer: does merging a and b conflict? Returns (bool, [paths])."""
    p = git(repo, "merge-tree", "--write-tree", "--name-only", "--no-messages", a, b, ok=(0, 1))
    if p.returncode == 0:
        return False, []
    lines = [ln for ln in p.stdout.splitlines()[1:] if ln.strip()]
    return True, sorted(set(lines))


# ---------------------------------------------------------------- report

def analyze(repo, base="main", names=None, near=3, dirty=False):
    repo = os.path.abspath(repo)
    check_git_version(repo)
    targets = resolve_targets(repo, base, names, dirty)
    for t in targets:
        t["changes"] = changed_ranges(repo, base, t["ref"])
        t["files"] = sorted(t["changes"])
    pairs = []
    for ta, tb in combinations(targets, 2):
        shared = sorted(set(ta["files"]) & set(tb["files"]))
        conflict, cfiles = merge_conflicts(repo, ta["ref"], tb["ref"])
        detail = []
        for f in shared:
            hits = close_hunks(ta["changes"][f], tb["changes"][f], near)
            detail.append({"file": f, "close_hunks": [[list(x), list(y)] for x, y in hits],
                           "conflict": f in cfiles})
        if conflict:
            verdict = "CONFLICT"
        elif any(d["close_hunks"] for d in detail):
            verdict = "RISK"
        elif shared:
            verdict = "SHARED"
        else:
            verdict = "CLEAN"
        pairs.append({"a": ta["name"], "b": tb["name"], "verdict": verdict,
                      "shared_files": shared, "conflict_files": cfiles, "detail": detail})
    score = {t["name"]: [0, 0, 0] for t in targets}
    for p in pairs:
        idx = {"CONFLICT": 0, "RISK": 1, "SHARED": 2}.get(p["verdict"])
        if idx is not None:
            score[p["a"]][idx] += 1
            score[p["b"]][idx] += 1
    order = sorted(targets, key=lambda t: (score[t["name"]], len(t["files"]), t["name"]))
    counts = {v: sum(1 for p in pairs if p["verdict"] == v) for v in ("CONFLICT", "RISK", "SHARED", "CLEAN")}
    return {
        "repo": repo,
        "base": base,
        "near": near,
        "targets": [{"name": t["name"], "dirty": t["dirty"], "path": t["path"],
                     "files": t["files"]} for t in targets],
        "pairs": pairs,
        "counts": counts,
        "merge_order": [t["name"] for t in order],
    }


def exit_code(report, fail_on="conflict"):
    c = report["counts"]
    if fail_on == "never":
        return 0
    if c["CONFLICT"]:
        return 1
    if fail_on == "risk" and c["RISK"]:
        return 1
    return 0


ICON = {"CONFLICT": "XX", "RISK": "!!", "SHARED": "~~", "CLEAN": "ok"}


def render_text(report):
    out = []
    out.append("worktree-clash: %d branches vs %s" % (len(report["targets"]), report["base"]))
    for t in report["targets"]:
        tag = " (incl. uncommitted)" if t["dirty"] else ""
        out.append("  %-22s %d file(s)%s" % (t["name"], len(t["files"]), tag))
    out.append("")
    for p in report["pairs"]:
        out.append("[%s] %-8s %s <-> %s" % (ICON[p["verdict"]], p["verdict"], p["a"], p["b"]))
        for d in p["detail"]:
            if d["conflict"]:
                note = "conflicts"
            elif d["close_hunks"]:
                note = "edits within %d lines, merges clean" % report["near"]
            else:
                note = "same file, far apart"
            spans = ", ".join("L%d-%d/L%d-%d" % (x[0], x[1], y[0], y[1]) for x, y in d["close_hunks"])
            out.append("       %s: %s%s" % (d["file"], note, ("  " + spans) if spans else ""))
        for f in p["conflict_files"]:
            if f not in p["shared_files"]:
                out.append("       %s: conflicts" % f)
    c = report["counts"]
    out.append("")
    out.append("%d conflict, %d risk, %d shared-file, %d clean pair(s)"
               % (c["CONFLICT"], c["RISK"], c["SHARED"], c["CLEAN"]))
    out.append("suggested merge order: " + " -> ".join(report["merge_order"]))
    return "\n".join(out)
