"""Real temp git repos: an upstream with sync tags and an onboarded adopter, driven through the CLI."""

import io
import json
import os
import subprocess
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

from scripts.sync import yab_sync


def git(root, *args):
    return subprocess.run(["git", "-C", str(root), *args], check=True, capture_output=True, text=True).stdout


def write(root, rel, content):
    """content: str, bytes, or (str-or-bytes, True) for an executable file."""
    executable = isinstance(content, tuple)
    data = content[0] if executable else content
    path = Path(root) / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data if isinstance(data, bytes) else data.encode("utf-8"))
    os.chmod(path, 0o755 if executable else 0o644)


def init_repo(path):
    Path(path).mkdir(parents=True, exist_ok=True)
    git(path, "init", "-q")
    git(path, "config", "user.email", "t@t")
    git(path, "config", "user.name", "t")
    return Path(path)


class Upstream:
    """A YAB stand-in: each release() is a commit carrying a lightweight tag."""

    def __init__(self, tmp):
        self.root = init_repo(Path(tmp) / "upstream")

    def release(self, tag, files=None, remove=()):
        for rel, content in (files or {}).items():
            write(self.root, rel, content)
        for rel in remove:
            (self.root / rel).unlink()
        git(self.root, "add", "-A")
        git(self.root, "commit", "-q", "--allow-empty", "-m", tag)
        git(self.root, "tag", tag)
        return git(self.root, "rev-parse", "HEAD").strip()


# A placeholder `apply` would render. Split so the literal never sits in this tree: a synced copy is rendered too.
PH = "{{ISSUE_" + "PREFIX}}"
ADOPTER_TOML = '[providers]\npm = "github"\n\n[project]\nname = "Demo"\nissue_prefix = "ZZ"\n'


def make_adopter(tmp, upstream, files=None, sync=""):
    """An onboarded adopter whose [sync].upstream is the local upstream repo."""
    root = init_repo(Path(tmp) / "adopter")
    toml = ADOPTER_TOML + '\n[sync]\nupstream = "%s"\n%s' % (upstream.root, sync)
    write(root, "skill_router.toml", toml)
    for rel, content in (files or {}).items():
        write(root, rel, content)
    git(root, "add", "-A")
    git(root, "commit", "-q", "-m", "init")
    return root


def run_cli(root, *args):
    """(exit code, parsed JSON or raw stdout, stderr)."""
    out, err = io.StringIO(), io.StringIO()
    with redirect_stdout(out), redirect_stderr(err):
        code = yab_sync.main(["--root", str(root), *args])
    text = out.getvalue()
    try:
        return code, json.loads(text), err.getvalue()
    except ValueError:
        return code, text, err.getvalue()
