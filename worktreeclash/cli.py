import argparse
import json
import sys

from . import __version__
from .core import GitError, analyze, exit_code, render_text


def main(argv=None):
    ap = argparse.ArgumentParser(
        prog="worktree-clash",
        description="Before you merge parallel agent branches, see which ones collide.")
    ap.add_argument("branches", nargs="*",
                    help="branches/refs to compare (default: every git worktree except the base)")
    ap.add_argument("-C", "--repo", default=".", help="repo path (default: .)")
    ap.add_argument("-b", "--base", default="main", help="base branch (default: main)")
    ap.add_argument("--near", type=int, default=3,
                    help="flag edits within N lines of each other as RISK (default: 3)")
    ap.add_argument("--dirty", action="store_true",
                    help="include uncommitted tracked changes in each worktree (via git stash create; read-only)")
    ap.add_argument("--fail-on", choices=["conflict", "risk", "never"], default="conflict",
                    help="exit 1 on conflicts (default), on risk too, or never")
    ap.add_argument("--json", action="store_true", help="print JSON report")
    ap.add_argument("--demo", action="store_true",
                    help="build a throwaway repo with 4 fake agent worktrees and check it")
    ap.add_argument("--version", action="version", version="worktree-clash " + __version__)
    args = ap.parse_args(argv)

    repo = args.repo
    if args.demo:
        from .demo import build_demo_repo
        repo = build_demo_repo()
        args.base, args.dirty = "main", True
        if not args.json:
            print("demo repo: %s (4 agent worktrees, agent-d has uncommitted edits)\n" % repo)
    try:
        report = analyze(repo, base=args.base, names=args.branches or None,
                         near=args.near, dirty=args.dirty)
    except GitError as e:
        print("error: %s" % e, file=sys.stderr)
        return 2
    print(json.dumps(report, indent=2) if args.json else render_text(report))
    return exit_code(report, args.fail_on)


if __name__ == "__main__":
    sys.exit(main())
