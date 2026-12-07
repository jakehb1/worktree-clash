"""Build a throwaway repo with 4 fake agent worktrees and run the check. Offline, no keys."""
import os
import subprocess
import tempfile

APP = """def login(user, password):
    if not user:
        return None
    token = make_token(user)
    return token


def make_token(user):
    return "tok-" + user


def logout(user):
    return True


def health():
    return {"ok": True}
"""

CONFIG = """TIMEOUT = 30
RETRIES = 2
REGION = "us-west"
"""


def _git(cwd, *args):
    subprocess.run(["git", "-C", cwd] + list(args), check=True, capture_output=True, text=True)


def _write(path, text):
    with open(path, "w") as f:
        f.write(text)


def _commit(cwd, msg):
    _git(cwd, "add", "-A")
    _git(cwd, "commit", "-q", "-m", msg)


def build_demo_repo(root=None):
    root = root or tempfile.mkdtemp(prefix="worktree-clash-demo-")
    repo = os.path.join(root, "app")
    os.makedirs(repo)
    _git(repo, "init", "-q", "-b", "main")
    _git(repo, "config", "user.name", "demo")
    _git(repo, "config", "user.email", "demo@example.com")
    _write(os.path.join(repo, "app.py"), APP)
    _write(os.path.join(repo, "config.py"), CONFIG)
    _write(os.path.join(repo, "README.md"), "# demo app\n")
    _commit(repo, "base")

    def worktree(branch):
        path = os.path.join(root, branch)
        _git(repo, "worktree", "add", "-q", "-b", branch, path, "main")
        return path

    # agent-a rewrites the login check
    a = worktree("agent-a")
    _write(os.path.join(a, "app.py"), APP.replace("    if not user:\n        return None",
                                                   "    if not user or not password:\n        raise ValueError('missing creds')"))
    _commit(a, "agent-a: stricter login")

    # agent-b also touches login, same lines -> real conflict
    b = worktree("agent-b")
    _write(os.path.join(b, "app.py"), APP.replace("    if not user:\n        return None",
                                                   "    if user is None:\n        return {'error': 'no user'}"))
    _commit(b, "agent-b: login error payload")

    # agent-c edits the return two lines below agent-a's edit: git merges it clean, but it's close
    c = worktree("agent-c")
    _write(os.path.join(c, "app.py"), APP.replace("    return token\n",
                                                   "    return token or None\n"))
    _commit(c, "agent-c: trim user")

    # agent-d edits config and adds a file, and leaves health() change uncommitted
    d = worktree("agent-d")
    _write(os.path.join(d, "config.py"), CONFIG.replace("RETRIES = 2", "RETRIES = 5"))
    _write(os.path.join(d, "retry.py"), "def backoff(n):\n    return 2 ** n\n")
    _commit(d, "agent-d: retries")
    _write(os.path.join(d, "app.py"), APP.replace('return {"ok": True}', 'return {"ok": True, "v": 2}'))
    return repo
