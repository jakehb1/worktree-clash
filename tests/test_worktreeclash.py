import io
import json
import os
import shutil
import subprocess
import tempfile
import unittest
from contextlib import redirect_stdout

from worktreeclash.core import (analyze, close_hunks, exit_code, list_worktrees, parse_diff,
                                ranges_touch, render_text)
from worktreeclash.cli import main
from worktreeclash.demo import build_demo_repo

DIFF = """diff --git a/app.py b/app.py
index 1..2 100644
--- a/app.py
+++ b/app.py
@@ -2,2 +2,2 @@ def login(user, password):
-    if not user:
-        return None
+    if not user or not password:
+        raise ValueError('x')
@@ -10,0 +11,3 @@ def make_token(user):
+x
+y
+z
@@ -20 +23 @@
-a
+b
diff --git a/new.py b/new.py
new file mode 100644
--- /dev/null
+++ b/new.py
@@ -0,0 +1,2 @@
+a
+b
diff --git a/gone.py b/gone.py
deleted file mode 100644
--- a/gone.py
+++ /dev/null
@@ -1,4 +0,0 @@
-1
-2
-3
-4
"""


class ParseTests(unittest.TestCase):
    def test_parse_ranges(self):
        f = parse_diff(DIFF)
        self.assertEqual(f["app.py"], [(2, 3), (10, 10), (20, 20)])
        self.assertEqual(f["new.py"], [(0, 0)])
        self.assertEqual(f["gone.py"], [(1, 4)])

    def test_ranges_touch(self):
        self.assertTrue(ranges_touch((2, 3), (3, 5), 0))
        self.assertFalse(ranges_touch((2, 3), (5, 5), 0))
        self.assertTrue(ranges_touch((2, 3), (5, 5), 3))
        self.assertFalse(ranges_touch((2, 3), (10, 12), 3))

    def test_close_hunks(self):
        hits = close_hunks([(2, 3), (40, 41)], [(5, 5), (100, 100)], 3)
        self.assertEqual(hits, [((2, 3), (5, 5))])

    def test_empty_diff(self):
        self.assertEqual(parse_diff(""), {})


def _git(cwd, *a):
    subprocess.run(["git", "-C", cwd] + list(a), check=True, capture_output=True, text=True)


class DemoRepoTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.root = tempfile.mkdtemp()
        cls.repo = build_demo_repo(cls.root)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.root, ignore_errors=True)

    def verdicts(self, report):
        return {(p["a"], p["b"]): p["verdict"] for p in report["pairs"]}

    def test_worktrees_listed(self):
        names = [w.get("branch") for w in list_worktrees(self.repo)]
        self.assertEqual(names, ["main", "agent-a", "agent-b", "agent-c", "agent-d"])

    def test_dirty_report(self):
        r = analyze(self.repo, "main", dirty=True)
        v = self.verdicts(r)
        self.assertEqual(v[("agent-a", "agent-b")], "CONFLICT")
        self.assertEqual(v[("agent-a", "agent-c")], "RISK")
        self.assertEqual(v[("agent-b", "agent-c")], "RISK")
        self.assertEqual(v[("agent-a", "agent-d")], "SHARED")
        self.assertEqual(r["counts"], {"CONFLICT": 1, "RISK": 2, "SHARED": 3, "CLEAN": 0})
        d = [t for t in r["targets"] if t["name"] == "agent-d"][0]
        self.assertTrue(d["dirty"])
        self.assertEqual(d["files"], ["app.py", "config.py", "retry.py"])
        self.assertEqual(exit_code(r), 1)

    def test_committed_only_hides_uncommitted(self):
        r = analyze(self.repo, "main", dirty=False)
        v = self.verdicts(r)
        self.assertEqual(v[("agent-a", "agent-d")], "CLEAN")
        self.assertEqual(v[("agent-c", "agent-d")], "CLEAN")

    def test_dirty_is_read_only(self):
        wt = os.path.join(self.root, "agent-d")
        before = subprocess.run(["git", "-C", wt, "status", "--porcelain"],
                                capture_output=True, text=True).stdout
        analyze(self.repo, "main", dirty=True)
        after = subprocess.run(["git", "-C", wt, "status", "--porcelain"],
                               capture_output=True, text=True).stdout
        self.assertEqual(before, after)
        stash = subprocess.run(["git", "-C", self.repo, "stash", "list"],
                               capture_output=True, text=True).stdout
        self.assertEqual(stash, "")

    def test_explicit_branches(self):
        r = analyze(self.repo, "main", names=["agent-a", "agent-c"])
        self.assertEqual(len(r["pairs"]), 1)
        self.assertEqual(r["pairs"][0]["verdict"], "RISK")

    def test_near_zero_downgrades_risk(self):
        r = analyze(self.repo, "main", names=["agent-a", "agent-c"], near=0)
        self.assertEqual(r["pairs"][0]["verdict"], "SHARED")

    def test_fail_on(self):
        r = analyze(self.repo, "main", names=["agent-a", "agent-c"])
        self.assertEqual(exit_code(r, "conflict"), 0)
        self.assertEqual(exit_code(r, "risk"), 1)
        r2 = analyze(self.repo, "main", dirty=True)
        self.assertEqual(exit_code(r2, "never"), 0)

    def test_merge_order_puts_conflicted_last(self):
        r = analyze(self.repo, "main", dirty=True)
        self.assertEqual(r["merge_order"][0], "agent-d")
        self.assertIn(r["merge_order"][-1], ("agent-a", "agent-b"))

    def test_render_text(self):
        txt = render_text(analyze(self.repo, "main", dirty=True))
        self.assertIn("[XX] CONFLICT agent-a <-> agent-b", txt)
        self.assertIn("1 conflict, 2 risk, 3 shared-file, 0 clean pair(s)", txt)

    def test_cli_json(self):
        buf = io.StringIO()
        with redirect_stdout(buf):
            code = main(["-C", self.repo, "--json", "--dirty"])
        self.assertEqual(code, 1)
        self.assertEqual(json.loads(buf.getvalue())["counts"]["CONFLICT"], 1)

    def test_cli_bad_base(self):
        import contextlib
        err = io.StringIO()
        with contextlib.redirect_stderr(err), redirect_stdout(io.StringIO()):
            code = main(["-C", self.repo, "-b", "nope"])
        self.assertEqual(code, 2)
        self.assertIn("error:", err.getvalue())


class BranchFallbackTests(unittest.TestCase):
    def test_plain_branches_no_worktrees(self):
        root = tempfile.mkdtemp()
        try:
            _git(root, "init", "-q", "-b", "main")
            _git(root, "config", "user.name", "t")
            _git(root, "config", "user.email", "t@example.com")
            with open(os.path.join(root, "a.txt"), "w") as f:
                f.write("1\n2\n3\n")
            _git(root, "add", "-A"); _git(root, "commit", "-q", "-m", "base")
            for br, txt in (("x", "1\nX\n3\n"), ("y", "1\nY\n3\n")):
                _git(root, "checkout", "-q", "-b", br, "main")
                with open(os.path.join(root, "a.txt"), "w") as f:
                    f.write(txt)
                _git(root, "commit", "-qam", br)
            _git(root, "checkout", "-q", "main")
            r = analyze(root, "main")
            self.assertEqual([t["name"] for t in r["targets"]], ["x", "y"])
            self.assertEqual(r["pairs"][0]["verdict"], "CONFLICT")
            self.assertEqual(r["pairs"][0]["conflict_files"], ["a.txt"])
        finally:
            shutil.rmtree(root, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()
