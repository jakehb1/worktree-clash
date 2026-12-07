# worktree-clash

Running several coding agents in parallel, each in its own git worktree, is how a lot of people work now (Orca, T3 Code, Claude Code and Codex side by side). The merge at the end is where it hurts: two agents rewrote the same function, or one edited three lines away from another and nobody looked.

`worktree-clash` checks every worktree (or the branches you name) against your base branch and tells you, pair by pair, which ones will collide **before** you merge anything.

- **CONFLICT**: git itself says the pair conflicts (`git merge-tree --write-tree`, no checkout, nothing touched).
- **RISK**: merges clean, but both edited lines within `--near` lines (default 3) of each other. Worth a human look.
- **SHARED**: same file, far apart.
- **CLEAN**: no shared files.

It also suggests a merge order (fewest collisions first) and, with `--dirty`, includes each worktree's **uncommitted** tracked edits, which is where agents usually leave work mid-run. That snapshot uses `git stash create`, which writes nothing to your worktree, index, or stash list.

Python standard library only. Needs git 2.38+. No API keys, no network.

## Quickstart

```bash
git clone https://github.com/jakehb1/worktree-clash && cd worktree-clash && python3 -m worktreeclash --demo
```

`--demo` builds a throwaway repo in `/tmp` with four fake agent worktrees and runs the check on it.

On your own repo:

```bash
pip install git+https://github.com/jakehb1/worktree-clash
cd your-repo
worktree-clash --dirty                 # every worktree vs main, incl. uncommitted edits
worktree-clash -b dev feat/a feat/b    # specific branches vs dev
worktree-clash --json --fail-on risk   # for CI or an orchestrator: exit 1 on risk too
```

Exit codes: `0` no conflicts, `1` conflicts (or risk with `--fail-on risk`), `2` git error.

## Demo output

This is the real output of `python3 -m worktreeclash --demo` (temp path shortened):

```
demo repo: /tmp/worktree-clash-demo-XXXX/app (4 agent worktrees, agent-d has uncommitted edits)

worktree-clash: 4 branches vs main
  agent-a                1 file(s)
  agent-b                1 file(s)
  agent-c                1 file(s)
  agent-d                3 file(s) (incl. uncommitted)

[XX] CONFLICT agent-a <-> agent-b
       app.py: conflicts  L2-3/L2-3
[!!] RISK     agent-a <-> agent-c
       app.py: edits within 3 lines, merges clean  L2-3/L5-5
[~~] SHARED   agent-a <-> agent-d
       app.py: same file, far apart
[!!] RISK     agent-b <-> agent-c
       app.py: edits within 3 lines, merges clean  L2-3/L5-5
[~~] SHARED   agent-b <-> agent-d
       app.py: same file, far apart
[~~] SHARED   agent-c <-> agent-d
       app.py: same file, far apart

1 conflict, 2 risk, 3 shared-file, 0 clean pair(s)
suggested merge order: agent-d -> agent-c -> agent-a -> agent-b
```

In the demo, agent-d's only `app.py` edit is uncommitted. Run without `--dirty` and its pairs come back CLEAN (there's a test for that), which is the point: a branch-only check misses work the agent hasn't committed yet.

![demo](demo.png)

## How it works

1. `git worktree list --porcelain` to find each agent's checkout (falls back to local branches if there are no extra worktrees).
2. `git diff -U0 <merge-base> <tip>` per branch, parsed into changed line ranges on the base side.
3. For each pair: `git merge-tree --write-tree --name-only` for the real conflict answer, plus a line-range proximity check for near misses.

Line numbers in the report (`L2-3/L5-5`) are base-side lines for each branch's hunk.

## Tests

```bash
python3 -m unittest discover -s tests -v
```

## Regenerate the demo image

`demo.png` comes from `scripts/render_demo.py`, which runs the demo and draws its output. It needs Pillow, only for the image; the tool itself has no dependencies.

## License

MIT. Copyright (c) 2026 Jakeh Bradley.

Built by Jakeh Bradley and Applied Logic (https://a-l.studio).
