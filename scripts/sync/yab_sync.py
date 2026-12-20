#!/usr/bin/env python3
"""Sync helper: take a project's template-owned files from YAB's sync tags with a 3-way merge.

Usage:
    python3 scripts/sync/yab_sync.py tags [--upstream U]            # ordered sync tags and their commits
    python3 scripts/sync/yab_sync.py status                         # one advisory line (always exit 0)
    python3 scripts/sync/yab_sync.py infer-base                     # rank the tags by how well they match this project
    python3 scripts/sync/yab_sync.py merge --base <tag|none> [--target <tag>]
    python3 scripts/sync/yab_sync.py diff --base <tag>              # local changes to template-owned files, rendered
    python3 scripts/sync/yab_sync.py mark <tag>                     # write .yab-synced

Every command except `status` prints JSON. `merge` writes the working tree and never commits; it exits 1 when it
left conflicts. Exit codes: 0 ok, 1 conflicts, 2 no tomllib (Python < 3.11), 3 could not run.
Reading skill_router.toml needs Python 3.11+; the pure functions import and run on 3.9.

Tags are fetched with --no-tags into refs/yab-sync/<tag>, never into refs/tags/. Both sides of a comparison are
rendered with the project's [project] values first (the substitution `onboard.py apply` performs), so a filled-in
placeholder is not a local change.

Glob dialect (never_sync, ai_resolve): paths relative to the repository root with `/` separators. `*` and `?` stay
inside one path segment, `**` crosses segments (`a/**/b` also matches `a/b`), and an entry that names a directory
(or ends in `/`) covers everything below it.
"""

import argparse
import ast
import difflib
import json
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

try:
    from scripts.onboard import onboard
except ImportError:  # run as a script: the repository root is not on sys.path yet
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
    from scripts.onboard import onboard

DEFAULT_UPSTREAM = onboard.YAB_REPO
MARKER = ".yab-synced"
REF_NS = "refs/yab-sync/"
# LICENSE, .mcp.json and .yab-template are listed because `apply` deletes or rewrites them; the docs and skeletons are
# project-owned. A path a later tag adds to its own list is respected in the sync that brings that tag.
DEFAULT_NEVER_SYNC = [
    "skill_router.toml", "README.md", "LICENSE", ".yab-template", ".mcp.json", ".yab-synced",
    "docs/CHANGELOG.md", "docs/BACKLOG.md", "docs/PRODUCT_SPEC.md", "docs/ARCHITECTURE.md", "docs/TECH_STACK.md",
    "docs/CODE_STYLE.md", "docs/CONSTRAINTS.md", "docs/GLOSSARY.md", "docs/ANALYTICS_EVENTS.md",
    "docs/experiments/README.md",
    "docs/knowledge/checkups/LEDGER.md", "docs/knowledge/notes/BOOKMARKS.md", "docs/knowledge/notes/INDEX.md",
]
NETWORK_TIMEOUT = 120
CONFLICT_KINDS = {
    "conflict_modified_deleted": "modified_deleted",
    "conflict_deleted_changed": "deleted_changed",
    "conflict_add_add": "add_add",
}

Blob = Optional[bytes]


class SyncError(Exception):
    pass


# ---------------------------------------------------------------------------
# Pure helpers
# ---------------------------------------------------------------------------

_SYNC_TAG = re.compile(r"^dev-sync-(\d+)$")
_REL_TAG = re.compile(r"^v(\d+)\.(\d+)\.(\d+)$")


def _tag_key(tag: str) -> Optional[Tuple[int, Tuple[int, ...]]]:
    m = _SYNC_TAG.match(tag)
    if m:
        return (0, (int(m.group(1)),))
    m = _REL_TAG.match(tag)
    if m:
        return (1, tuple(int(g) for g in m.groups()))
    return None


def order_tags(tags: List[str]) -> List[str]:
    """Sync tags oldest first: dev-sync-N numerically, then vX.Y.Z by semver; any other tag is dropped."""
    keyed = [(k, t) for t in tags for k in [_tag_key(t)] if k is not None]
    return [t for _, t in sorted(keyed)]


def ahead(marker_tag: str, tags: List[str]) -> Optional[int]:
    """How many sync tags come after the marker's tag, or None when upstream does not have that tag."""
    ordered = order_tags(tags)
    return len(ordered) - ordered.index(marker_tag) - 1 if marker_tag in ordered else None


def _glob_regex(pattern: str) -> "re.Pattern[str]":
    if pattern.endswith("/"):
        pattern += "**"
    out, i = [], 0
    while i < len(pattern):
        if pattern.startswith("**/", i):
            out.append("(?:.*/)?")
            i += 3
        elif pattern.startswith("**", i):
            out.append(".*")
            i += 2
        elif pattern[i] == "*":
            out.append("[^/]*")
            i += 1
        elif pattern[i] == "?":
            out.append("[^/]")
            i += 1
        else:
            out.append(re.escape(pattern[i]))
            i += 1
    return re.compile("".join(out) + "$")


def matches(path: str, patterns: List[str]) -> bool:
    """True when the path, or a directory above it, matches an entry (dialect: module docstring)."""
    parts = path.split("/")
    candidates = ["/".join(parts[:i]) for i in range(1, len(parts) + 1)]
    return any(_glob_regex(p).match(c) for p in patterns for c in candidates)


def decide(base: Blob, ours: Blob, theirs: Blob) -> str:
    """The per-file merge table; each argument is the rendered content, None when absent."""
    if ours == theirs:
        return "unchanged"
    if base is None:
        return "add" if ours is None else "conflict_add_add"
    if ours == base:
        return "delete" if theirs is None else "take_theirs"
    if theirs == base:
        return "stay_deleted" if ours is None else "keep_ours"
    if ours is None:
        return "conflict_deleted_changed"
    if theirs is None:
        return "conflict_modified_deleted"
    return "merge"


def load_sync_config(table: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    table = table or {}
    return {
        "upstream": table.get("upstream") or DEFAULT_UPSTREAM,
        "never_sync": DEFAULT_NEVER_SYNC + list(table.get("never_sync") or []),
        "ai_resolve": list(table.get("ai_resolve") or []),
        "proposal_repo": table.get("proposal_repo") or DEFAULT_UPSTREAM,
        "hints": table.get("hints", True),
    }


def defaults_from_source(source: bytes) -> List[str]:
    """DEFAULT_NEVER_SYNC as a tag's copy of this file declares it; read with ast, never executed."""
    try:
        tree = ast.parse(source.decode("utf-8"))
    except (SyntaxError, ValueError):
        return []
    for node in tree.body:
        if isinstance(node, ast.Assign) and any(isinstance(t, ast.Name) and t.id == "DEFAULT_NEVER_SYNC" for t in node.targets):
            try:
                value = ast.literal_eval(node.value)
            except ValueError:
                return []
            if isinstance(value, list) and all(isinstance(v, str) for v in value):
                return value
    return []


def marker_text(tag: str, commit: str) -> str:
    return "tag=%s\ncommit=%s\n" % (tag, commit)


def parse_marker(text: str) -> Optional[Dict[str, str]]:
    fields = {}
    for line in text.splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            key, value = line.split("=", 1)
            fields[key.strip()] = value.strip()
    return fields if fields.get("tag") else None


def upstream_url(value: str, root: str) -> str:
    """A GitHub owner/repo slug becomes its https URL, a git URL stays, a local path resolves against the root."""
    if value.startswith("-"):
        raise SyncError("upstream %r looks like a git option" % value)
    if "://" in value or re.match(r"^[\w.-]+@[\w.-]+:", value):
        return value
    if re.match(r"^[\w][\w.-]*/[\w.-]+$", value) and not os.path.exists(os.path.join(root, value)):
        return "https://github.com/%s.git" % value
    return os.path.normpath(os.path.join(root, value))


def _flatten(table: Dict[str, Any], prefix: str = "") -> List[str]:
    keys = []
    for key, value in table.items():
        name = prefix + key
        if isinstance(value, dict):
            keys.extend(_flatten(value, name + "."))
        else:
            keys.append(name)
    return keys


def render_blob(rel: str, data: Blob, values: Dict[str, str]) -> Blob:
    """What `apply` would leave in this file: rendered when apply scans it and it is UTF-8 text, else as is."""
    if data is None or not onboard._scanned(rel) or len(data) > onboard.MAX_SCAN_BYTES:
        return data
    try:
        return onboard.render(data.decode("utf-8"), values).encode("utf-8")
    except UnicodeDecodeError:
        return data


def _is_text(data: bytes) -> bool:
    try:
        data.decode("utf-8")
    except UnicodeDecodeError:
        return False
    return b"\0" not in data


# ---------------------------------------------------------------------------
# git
# ---------------------------------------------------------------------------

def _run(root: Path, *args: str, timeout: float = 30, ok: Tuple[int, ...] = (0,), data: bytes = b"") -> bytes:
    env = dict(os.environ, LC_ALL="C", GIT_TERMINAL_PROMPT="0")
    try:
        res = subprocess.run(["git", "-C", str(root), *args], input=data, capture_output=True, timeout=timeout, env=env)
    except subprocess.TimeoutExpired:
        raise SyncError("git %s timed out" % " ".join(args[:2]))
    if res.returncode not in ok:
        raise SyncError("git %s failed: %s" % (" ".join(args[:2]), res.stderr.decode("utf-8", "replace").strip()))
    return res.stdout


def remote_tags(root: Path, url: str) -> List[Dict[str, str]]:
    """Sync tags at the upstream, oldest first, each with the commit it points at (peeled when annotated)."""
    out = _run(root, "ls-remote", "--tags", url, timeout=NETWORK_TIMEOUT).decode("utf-8", "replace")
    commits: Dict[str, str] = {}
    for line in out.splitlines():
        sha, _, ref = line.partition("\t")
        if not ref.startswith("refs/tags/"):
            continue
        name = ref[len("refs/tags/"):]
        if name.endswith("^{}"):
            commits[name[:-3]] = sha
        else:
            commits.setdefault(name, sha)
    return [{"tag": t, "commit": commits[t]} for t in order_tags(list(commits))]


def fetch_tags(root: Path, url: str, tags: List[str]) -> Dict[str, str]:
    """Fetch the tags into refs/yab-sync/ (no-tags: never refs/tags/); returns tag -> commit."""
    if tags:
        specs = ["+refs/tags/%s:%s%s" % (t, REF_NS, t) for t in tags]
        _run(root, "fetch", "--quiet", "--no-tags", url, *specs, timeout=NETWORK_TIMEOUT)
    return {t: _run(root, "rev-parse", "%s%s^{commit}" % (REF_NS, t)).decode().strip() for t in tags}


def read_tree(root: Path, tag: str) -> Dict[str, Tuple[str, str]]:
    """path -> (mode, blob sha) of a fetched tag; symlinks and submodules are left out."""
    out = _run(root, "-c", "core.quotePath=false", "ls-tree", "-r", "-z", "--full-tree", REF_NS + tag)
    tree = {}
    for entry in out.decode("utf-8", "surrogateescape").split("\0"):
        if not entry:
            continue
        meta, _, path = entry.partition("\t")
        mode, kind, sha = meta.split()
        if kind == "blob" and mode in ("100644", "100755"):
            tree[path] = (mode, sha)
    return tree


def read_blobs(root: Path, shas: List[str]) -> Dict[str, bytes]:
    """Blob contents by sha, in one git process."""
    unique = sorted(set(shas))
    if not unique:
        return {}
    out = _run(root, "cat-file", "--batch", data=("\n".join(unique) + "\n").encode(), timeout=60)
    blobs, pos = {}, 0
    for sha in unique:
        end = out.index(b"\n", pos)
        header = out[pos:end].split()
        if len(header) != 3 or header[1] != b"blob":
            raise SyncError("cannot read blob %s" % sha)
        size = int(header[2])
        blobs[sha] = out[end + 1:end + 1 + size]
        pos = end + 1 + size + 1
    return blobs


def merge_file(ours: bytes, base: bytes, theirs: bytes) -> Tuple[bytes, int]:
    """git merge-file --diff3: (merged text, number of conflicts)."""
    with tempfile.TemporaryDirectory() as tmp:
        paths = []
        for name, data in (("ours", ours), ("base", base), ("theirs", theirs)):
            p = os.path.join(tmp, name)
            with open(p, "wb") as f:
                f.write(data)
            paths.append(p)
        res = subprocess.run(["git", "merge-file", "-p", "--diff3", "-L", "ours", "-L", "base", "-L", "theirs", *paths],
                             capture_output=True)
    if res.returncode < 0 or res.returncode > 127:
        raise SyncError("git merge-file failed: %s" % res.stderr.decode("utf-8", "replace").strip())
    return res.stdout, res.returncode


def write_file(path: Path, data: bytes, executable: bool) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=str(path.parent), prefix=".sync-")
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(data)
        os.chmod(tmp, 0o755 if executable else 0o644)
        os.replace(tmp, path)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


# ---------------------------------------------------------------------------
# Project state
# ---------------------------------------------------------------------------

def load_config(root: Path) -> Dict[str, Any]:
    path = root / "skill_router.toml"
    table = onboard.load_toml(path).get("sync") if path.is_file() else None
    if table is not None and not isinstance(table, dict):
        raise SyncError("skill_router.toml: [sync] must be a table")
    return load_sync_config(table)


def read_marker(root: Path) -> Optional[Dict[str, str]]:
    path = root / MARKER
    return parse_marker(path.read_text(encoding="utf-8", errors="replace")) if path.is_file() else None


def project_values(root: Path) -> Dict[str, str]:
    try:
        return onboard.values_for(root)
    except onboard.OnboardError as e:
        raise SyncError(str(e))


def read_ours(root: Path, rel: str) -> Blob:
    path = root / rel
    if path.is_symlink() or not path.is_file():
        return None
    return path.read_bytes()


def _upstream(root: Path, override: Optional[str]) -> str:
    return upstream_url(override or load_config(root)["upstream"], str(root))


class Tag:
    """A fetched tag, rendered with the project's values."""

    def __init__(self, root: Path, name: str, values: Dict[str, str]):
        self.name = name
        self.tree = read_tree(root, name)
        self._blobs = read_blobs(root, [sha for _, sha in self.tree.values()])
        self._values = values

    def raw(self, rel: str) -> Blob:
        entry = self.tree.get(rel)
        return self._blobs[entry[1]] if entry else None

    def rendered(self, rel: str) -> Blob:
        return render_blob(rel, self.raw(rel), self._values)

    def executable(self, rel: str) -> bool:
        return rel in self.tree and self.tree[rel][0] == "100755"


# ---------------------------------------------------------------------------
# Commands
# ---------------------------------------------------------------------------

def cmd_tags(root: Path, upstream: Optional[str]) -> Dict[str, Any]:
    return {"upstream": upstream or load_config(root)["upstream"], "tags": remote_tags(root, _upstream(root, upstream))}


def cmd_status(root: Path) -> str:
    if onboard._template_mode(root, []):
        return ""
    marker = read_marker(root)
    if marker is None:
        return "no .yab-synced: run /sync-yab to record which YAB tag this project is on"
    try:
        tags = [t["tag"] for t in remote_tags(root, _upstream(root, None))]
    except (SyncError, subprocess.SubprocessError, OSError):
        return "YAB unreachable"
    count = ahead(marker["tag"], tags)
    if count is None:
        return "YAB has no tag %s (the one in .yab-synced)" % marker["tag"]
    if count == 0:
        return "YAB is up to date (%s)" % marker["tag"]
    return "YAB is %d tag%s ahead (%s -> %s)" % (count, "" if count == 1 else "s", marker["tag"], order_tags(tags)[-1])


def _owned_paths(never: List[str], *trees: Dict[str, Any]) -> List[str]:
    return sorted(p for p in set().union(*trees) if not matches(p, never))


def cmd_infer_base(root: Path) -> Dict[str, Any]:
    cfg = load_config(root)
    tags = remote_tags(root, _upstream(root, None))
    fetch_tags(root, _upstream(root, None), [t["tag"] for t in tags])
    values = project_values(root)
    ranking = []
    for entry in tags:
        tag = Tag(root, entry["tag"], values)
        paths = _owned_paths(cfg["never_sync"], tag.tree)
        identical = sum(1 for p in paths if tag.rendered(p) == read_ours(root, p))
        ranking.append({"tag": entry["tag"], "identical": identical, "compared": len(paths),
                        "score": round(identical / len(paths), 4) if paths else 0.0})
    order = {t["tag"]: i for i, t in enumerate(tags)}
    ranking.sort(key=lambda r: (r["score"], order[r["tag"]]), reverse=True)
    return {"ranking": ranking, "no_match": not any(r["identical"] for r in ranking)}


def _config_drift(base: Optional[Tag], target: Tag, ours: Blob) -> List[str]:
    def keys(data: Blob) -> List[str]:
        if data is None:
            return []
        import tomllib  # only reachable after load_config succeeded, which needs 3.11+
        try:
            return _flatten(tomllib.loads(data.decode("utf-8")))
        except (UnicodeDecodeError, ValueError):
            return []
    new = set(keys(target.raw("skill_router.toml"))) - set(keys(base.raw("skill_router.toml") if base else None))
    return sorted(new - set(keys(ours)))


def cmd_merge(root: Path, base_name: str, target_name: Optional[str]) -> Tuple[Dict[str, Any], int]:
    cfg = load_config(root)
    url = _upstream(root, None)
    available = remote_tags(root, url)
    names = [t["tag"] for t in available]
    target_name = target_name or (names[-1] if names else None)
    if target_name not in names:
        raise SyncError("upstream has no sync tag %s" % target_name)
    if base_name != "none" and base_name not in names:
        raise SyncError("upstream has no sync tag %s" % base_name)
    wanted = [target_name] + ([] if base_name == "none" else [base_name])
    commits = fetch_tags(root, url, wanted)
    warnings = []
    marker = read_marker(root)
    if marker and marker["tag"] == base_name and marker.get("commit") and marker["commit"] != commits[base_name]:
        warnings.append("tag %s moved upstream since it was recorded in %s" % (base_name, MARKER))
    values = project_values(root)
    target = Tag(root, target_name, values)
    base = None if base_name == "none" else Tag(root, base_name, values)
    never = cfg["never_sync"] + defaults_from_source(target.raw("scripts/sync/yab_sync.py") or b"")
    paths = _owned_paths(never, target.tree, base.tree if base else {})
    result: Dict[str, Any] = {"base": base_name, "target": target_name, "updated": [], "added": [], "deleted": [],
                              "conflicts": [], "warnings": warnings}
    for rel in paths:
        theirs, b, ours = target.rendered(rel), (base.rendered(rel) if base else None), read_ours(root, rel)
        action = decide(b, ours, theirs)
        executable = target.executable(rel)
        if action in ("take_theirs", "add"):
            write_file(root / rel, theirs, executable)
            result["added" if action == "add" else "updated"].append(rel)
        elif action == "delete":
            os.unlink(root / rel)
            result["deleted"].append(rel)
        elif action in CONFLICT_KINDS:
            kind = CONFLICT_KINDS[action]
            if action == "conflict_add_add":
                kind = _merge_into(root, rel, ours, b or b"", theirs, executable, kind)
            result["conflicts"].append(_conflict(rel, kind, cfg))
        elif action == "merge":
            kind = _merge_into(root, rel, ours, b, theirs, executable, "overlap")
            if kind:
                result["conflicts"].append(_conflict(rel, kind, cfg))
            else:
                result["updated"].append(rel)
    result["config_drift"] = _config_drift(base, target, read_ours(root, "skill_router.toml"))
    return result, (1 if result["conflicts"] else 0)


def _conflict(rel: str, kind: str, cfg: Dict[str, Any]) -> Dict[str, Any]:
    return {"path": rel, "kind": kind, "ai_resolve": matches(rel, cfg["ai_resolve"])}


def _merge_into(root: Path, rel: str, ours: bytes, base: bytes, theirs: bytes, executable: bool, kind: str) -> Optional[str]:
    """Write the merged file; None when it merged cleanly, else the conflict kind. Non-text content is never merged."""
    if not (_is_text(ours) and _is_text(base) and _is_text(theirs)):
        return "binary"
    merged, conflicts = merge_file(ours, base, theirs)
    write_file(root / rel, merged, executable)
    return kind if conflicts else None


def cmd_diff(root: Path, base_name: str) -> Dict[str, Any]:
    cfg = load_config(root)
    url = _upstream(root, None)
    if base_name not in [t["tag"] for t in remote_tags(root, url)]:
        raise SyncError("upstream has no sync tag %s" % base_name)
    fetch_tags(root, url, [base_name])
    values = project_values(root)
    base = Tag(root, base_name, values)
    flagged = sorted({v for v in values.values() if len(v) >= 2}, key=len, reverse=True)
    files = []
    for rel in _owned_paths(cfg["never_sync"], base.tree):
        b, ours = base.rendered(rel), read_ours(root, rel)
        if b == ours:
            continue
        entry: Dict[str, Any] = {"path": rel, "status": "deleted" if ours is None else "modified"}
        if ours is not None and _is_text(ours) and b is not None and _is_text(b):
            old, new = b.decode("utf-8").splitlines(True), ours.decode("utf-8").splitlines(True)
            entry["diff"] = "".join(difflib.unified_diff(old, new, "a/" + rel, "b/" + rel))
            added = [ln[1:].rstrip("\n") for ln in entry["diff"].splitlines(True) if ln.startswith("+") and not ln.startswith("+++")]
            entry["project_values"] = [ln for ln in added if any(v in ln for v in flagged)]
        else:
            entry["diff"], entry["project_values"] = "", []
        files.append(entry)
    return {"base": base_name, "files": files}


def cmd_mark(root: Path, tag: str) -> Dict[str, Any]:
    url = _upstream(root, None)
    if tag not in [t["tag"] for t in remote_tags(root, url)]:
        raise SyncError("upstream has no sync tag %s" % tag)
    commit = fetch_tags(root, url, [tag])[tag]
    write_file(root / MARKER, marker_text(tag, commit).encode("utf-8"), False)
    return {"tag": tag, "commit": commit}


class _Parser(argparse.ArgumentParser):
    def error(self, message: str) -> None:
        self.print_usage(sys.stderr)
        sys.stderr.write("yab_sync: %s\n" % message)
        raise SystemExit(3)


def main(argv: Optional[List[str]] = None) -> int:
    ap = _Parser(prog="yab_sync")
    ap.add_argument("--root", help="repo root (default: git toplevel of the current directory)")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("tags").add_argument("--upstream")
    sub.add_parser("status")
    sub.add_parser("infer-base")
    mp = sub.add_parser("merge")
    mp.add_argument("--base", required=True)
    mp.add_argument("--target")
    sub.add_parser("diff").add_argument("--base", required=True)
    sub.add_parser("mark").add_argument("tag")
    try:
        args = ap.parse_args(argv)
    except SystemExit as e:
        return e.code if isinstance(e.code, int) else 3
    try:
        root = onboard._resolve_root(args.root)
        if args.cmd == "status":
            try:
                line = cmd_status(root)
            except (SyncError, onboard.OnboardError, OSError, subprocess.SubprocessError) as e:
                line = "YAB status unavailable: %s" % e
            if line:
                print(line)
            return 0
        code = 0
        if args.cmd == "tags":
            result = cmd_tags(root, args.upstream)
        elif args.cmd == "infer-base":
            result = cmd_infer_base(root)
        elif args.cmd == "merge":
            result, code = cmd_merge(root, args.base, args.target)
        elif args.cmd == "diff":
            result = cmd_diff(root, args.base)
        else:
            result = cmd_mark(root, args.tag)
        print(json.dumps(result, indent=2))
        return code
    except (SyncError, onboard.OnboardError, OSError, subprocess.SubprocessError) as e:
        sys.stderr.write("yab_sync: %s\n" % e)
        return 3


if __name__ == "__main__":
    sys.exit(main())
