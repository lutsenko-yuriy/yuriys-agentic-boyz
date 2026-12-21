"""Guard: YAB's own tests must survive being synced into an onboarded project (YD-51).

Two things only break in an adopter's copy: a literal placeholder that `apply` renders, and a read of the
template's README. Both are checked statically, over every tracked test file.
"""

import ast
import subprocess
import unittest

from scripts.onboard import onboard
from scripts.onboard.tests import ROOT

# Built from pieces, like PH in scripts/sync/tests/fixtures.py: this file must not hold a literal placeholder.
PH = "{{ISSUE_" + "PREFIX}}"
UNKNOWN = "{{NOT_" + "A_PLACEHOLDER}}"
SCANNED = "scripts/sync/tests/test_x.py"


def placeholder_findings(rel, text):
    """Known placeholders `apply` would render in `text`; none for a path `apply` skips."""
    if not onboard._scanned(rel):
        return []
    return onboard.PLACEHOLDER_RE.findall(text)


# The names the test modules bind to the repo root (`Path(__file__).resolve().parents[N]`).
# Deliberately fixed: other spellings (`ROOT.joinpath("README.md")`, `Path(ROOT, "README.md")`, a differently
# named root) are not detected, so this guard is not exhaustive. Add a name here when a test module introduces one.
REPO_ROOT_NAMES = {"ROOT", "REPO", "REPO_ROOT"}


def _is_template_only(node):
    return any(isinstance(d, ast.Name) and d.id == "template_only" for d in node.decorator_list)


def _reads_repo_readme(node):
    return (
        isinstance(node, ast.BinOp)
        and isinstance(node.op, ast.Div)
        and isinstance(node.left, ast.Name)
        and node.left.id in REPO_ROOT_NAMES
        and isinstance(node.right, ast.Constant)
        and node.right.value == "README.md"
    )


def readme_findings(source):
    """Line numbers where the repo-root README is reached outside a `@template_only` function or class."""
    found = []

    def visit(node, guarded):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            guarded = guarded or _is_template_only(node)
        if not guarded and _reads_repo_readme(node):
            found.append(node.lineno)
        for child in ast.iter_child_nodes(node):
            visit(child, guarded)

    visit(ast.parse(source), False)
    return found


def tracked_test_files():
    """Tracked `.py` files under any `tests/` directory, as repo-relative paths (fixtures.py included).

    Tracked only: a new test file is not checked until it is `git add`ed (CI always sees it).
    """
    out = subprocess.run(
        ["git", "-C", str(ROOT), "ls-files", "-z"], check=True, capture_output=True, text=True
    ).stdout
    return sorted(p for p in out.split("\0") if p.endswith(".py") and "/tests/" in "/" + p)


class PlaceholderFindingsTest(unittest.TestCase):
    def test_flags_a_known_placeholder_in_a_scanned_path(self):
        self.assertEqual(placeholder_findings(SCANNED, "x = '%s'" % PH), [PH])

    def test_ignores_an_unknown_placeholder(self):
        self.assertEqual(placeholder_findings(SCANNED, "x = '%s'" % UNKNOWN), [])

    def test_ignores_a_file_apply_skips(self):
        self.assertEqual(placeholder_findings("scripts/onboard/tests/test_apply.py", "x = '%s'" % PH), [])

    def test_ignores_a_placeholder_built_from_split_strings(self):
        self.assertEqual(placeholder_findings(SCANNED, 'PH = "{{ISSUE_" + "PREFIX}}"'), [])


def _undecorated(root_name="ROOT"):
    return 'class T:\n    def test_a(self):\n        (%s / "README.md").read_text()\n' % root_name


class ReadmeFindingsTest(unittest.TestCase):
    def test_flags_a_readme_read_in_an_undecorated_method(self):
        self.assertEqual(readme_findings(_undecorated()), [3])

    def test_passes_when_the_method_is_template_only(self):
        src = 'class T:\n    @template_only\n    def test_a(self):\n        (ROOT / "README.md").read_text()\n'
        self.assertEqual(readme_findings(src), [])

    def test_passes_when_the_class_is_template_only(self):
        src = '@template_only\nclass T:\n    def test_a(self):\n        (ROOT / "README.md").read_text()\n'
        self.assertEqual(readme_findings(src), [])

    def test_flags_a_read_in_a_module_level_helper(self):
        self.assertEqual(readme_findings('def helper():\n    return (ROOT / "README.md").read_text()\n'), [2])

    def test_flags_repo(self):
        self.assertEqual(readme_findings(_undecorated("REPO")), [3])

    def test_flags_repo_root(self):
        self.assertEqual(readme_findings(_undecorated("REPO_ROOT")), [3])

    def test_ignores_readme_used_as_a_dict_key(self):
        self.assertEqual(readme_findings('files = {"README.md": "x"}\n'), [])

    def test_ignores_a_readme_on_a_temporary_root(self):
        self.assertEqual(readme_findings(_undecorated("root")), [])


class RepoGuardsTest(unittest.TestCase):
    def test_the_tracked_test_file_list_is_not_empty(self):
        self.assertTrue(tracked_test_files())

    def test_no_test_file_holds_a_placeholder_apply_would_render(self):
        found = {}
        for rel in tracked_test_files():
            hits = placeholder_findings(rel, (ROOT / rel).read_text(encoding="utf-8"))
            if hits:
                found[rel] = sorted(set(hits))
        self.assertEqual(found, {})

    def test_no_test_file_reads_the_repo_readme_outside_template_only(self):
        found = {}
        for rel in tracked_test_files():
            lines = readme_findings((ROOT / rel).read_text(encoding="utf-8"))
            if lines:
                found[rel] = lines
        self.assertEqual(found, {})


if __name__ == "__main__":
    unittest.main()
