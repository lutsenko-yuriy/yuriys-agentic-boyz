import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from scripts.onboard.tests.test_onboard import YAB_ORIGIN, YAB_SENTINEL, needs_toml
from scripts.sync import yab_sync
from scripts.sync.tests.fixtures import Upstream, git, make_adopter, run_cli, write

REPO = Path(__file__).resolve().parents[3]
BODY = "one\ntwo\nthree\nfour\n"


class Case(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = tmp.name
        self.up = Upstream(self.tmp)

    def adopter(self, files=None, sync=""):
        self.root = make_adopter(self.tmp, self.up, files, sync)
        return self.root


@needs_toml
class TagsTests(Case):
    def test_tags_lists_sync_tags_in_order(self):
        for tag in ("dev-sync-2", "dev-sync-10", "nightly", "dev-sync-9"):
            self.up.release(tag, {"f": tag})
        _, out, _ = run_cli(self.adopter(), "tags")
        self.assertEqual([t["tag"] for t in out["tags"]], ["dev-sync-2", "dev-sync-9", "dev-sync-10"])

    def test_tags_carries_the_commit_of_each_tag(self):
        sha = self.up.release("dev-sync-1", {"f": "1"})
        _, out, _ = run_cli(self.adopter(), "tags")
        self.assertEqual(out["tags"][0]["commit"], sha)

    def test_unreachable_upstream_is_an_error(self):
        root = self.adopter()
        _, _, err = run_cli(root, "tags", "--upstream", str(Path(self.tmp) / "missing"))
        self.assertIn("missing", err)


@needs_toml
class InferBaseTests(Case):
    def releases(self):
        self.up.release("dev-sync-1", {"skills/a.md": "a1\n", "skills/b.md": "b1\n", "skills/c.md": "c1\n"})
        self.up.release("dev-sync-2", {"skills/a.md": "a2\n", "skills/b.md": "b2\n"})
        self.up.release("dev-sync-3", {"skills/a.md": "a3\n", "skills/c.md": "c3\n"})

    def test_best_scoring_tag_is_ranked_first(self):
        self.releases()
        root = self.adopter({"skills/a.md": "a2\n", "skills/b.md": "b2\n", "skills/c.md": "c1\n"})
        _, out, _ = run_cli(root, "infer-base")
        self.assertEqual(out["ranking"][0]["tag"], "dev-sync-2")

    def test_score_is_identical_files_over_compared_files(self):
        self.releases()
        root = self.adopter({"skills/a.md": "a2\n", "skills/b.md": "b2\n", "skills/c.md": "c1\n"})
        _, out, _ = run_cli(root, "infer-base")
        top = out["ranking"][0]
        self.assertEqual((top["identical"], top["compared"]), (3, 3))

    def test_tie_goes_to_the_newest_tag(self):
        self.up.release("dev-sync-1", {"skills/a.md": "same\n"})
        self.up.release("dev-sync-2", {"skills/a.md": "same\n"})
        root = self.adopter({"skills/a.md": "same\n"})
        _, out, _ = run_cli(root, "infer-base")
        self.assertEqual(out["ranking"][0]["tag"], "dev-sync-2")

    def test_no_match_when_no_tag_shares_a_file(self):
        self.releases()
        root = self.adopter({"skills/a.md": "unrelated\n"})
        _, out, _ = run_cli(root, "infer-base")
        self.assertTrue(out["no_match"])

    def test_match_is_not_flagged_no_match(self):
        self.releases()
        root = self.adopter({"skills/a.md": "a2\n"})
        _, out, _ = run_cli(root, "infer-base")
        self.assertFalse(out["no_match"])

    def test_never_sync_files_do_not_count_towards_the_score(self):
        self.up.release("dev-sync-1", {"README.md": "r\n", "skills/a.md": "a\n"})
        root = self.adopter({"README.md": "r\n", "skills/a.md": "other\n"})
        _, out, _ = run_cli(root, "infer-base")
        self.assertTrue(out["no_match"])

    def test_placeholders_are_rendered_before_scoring(self):
        self.up.release("dev-sync-1", {"skills/a.md": "{{ISSUE_PREFIX}}\n"})
        root = self.adopter({"skills/a.md": "ZZ\n"})
        _, out, _ = run_cli(root, "infer-base")
        self.assertEqual(out["ranking"][0]["tag"], "dev-sync-1")


@needs_toml
class MarkTests(Case):
    def test_mark_writes_the_tag_and_its_commit(self):
        sha = self.up.release("dev-sync-1", {"f": "1"})
        root = self.adopter()
        run_cli(root, "mark", "dev-sync-1")
        self.assertEqual((root / ".yab-synced").read_text(), "tag=dev-sync-1\ncommit=%s\n" % sha)

    def test_mark_of_an_unknown_tag_is_an_error_and_writes_nothing(self):
        self.up.release("dev-sync-1", {"f": "1"})
        root = self.adopter()
        code, _, _ = run_cli(root, "mark", "dev-sync-5")
        self.assertEqual((code, (root / ".yab-synced").exists()), (3, False))


@needs_toml
class StatusTests(Case):
    def status(self, root):
        return run_cli(root, "status")

    def test_status_reports_how_many_tags_ahead(self):
        for n in (1, 2, 3):
            self.up.release("dev-sync-%d" % n, {"f": str(n)})
        root = self.adopter()
        write(root, ".yab-synced", "tag=dev-sync-1\ncommit=x\n")
        code, out, _ = self.status(root)
        self.assertEqual((code, out.strip()), (0, "YAB is 2 tags ahead (dev-sync-1 -> dev-sync-3)"))

    def test_status_says_one_tag_in_the_singular(self):
        for n in (1, 2):
            self.up.release("dev-sync-%d" % n, {"f": str(n)})
        root = self.adopter()
        write(root, ".yab-synced", "tag=dev-sync-1\ncommit=x\n")
        self.assertIn("1 tag ahead", self.status(root)[1])

    def test_status_up_to_date(self):
        self.up.release("dev-sync-1", {"f": "1"})
        root = self.adopter()
        write(root, ".yab-synced", "tag=dev-sync-1\ncommit=x\n")
        self.assertEqual(self.status(root)[1].strip(), "YAB is up to date (dev-sync-1)")

    def test_status_without_a_marker(self):
        self.up.release("dev-sync-1", {"f": "1"})
        self.assertIn("no .yab-synced", self.status(self.adopter())[1])

    def test_status_with_an_unreachable_upstream_exits_zero(self):
        self.up.release("dev-sync-1", {"f": "1"})
        root = self.adopter()
        write(root, ".yab-synced", "tag=dev-sync-1\ncommit=x\n")
        write(root, "skill_router.toml", '[providers]\npm = "github"\n[sync]\nupstream = "%s"\n' % (Path(self.tmp) / "gone"))
        code, out, _ = self.status(root)
        self.assertEqual((code, out.strip()), (0, "YAB unreachable"))

    def test_status_with_a_marker_tag_upstream_lacks(self):
        self.up.release("dev-sync-1", {"f": "1"})
        root = self.adopter()
        write(root, ".yab-synced", "tag=dev-sync-7\ncommit=x\n")
        self.assertIn("dev-sync-7", self.status(root)[1])

    def test_status_is_silent_in_the_template_itself(self):
        self.up.release("dev-sync-1", {"f": "1"})
        root = self.adopter({".yab-template": YAB_SENTINEL})
        git(root, "remote", "add", "origin", YAB_ORIGIN)
        self.assertEqual(self.status(root)[1], "")


@needs_toml
class DiffTests(Case):
    def test_diff_lists_template_files_changed_locally(self):
        self.up.release("dev-sync-1", {"skills/a.md": BODY, "skills/b.md": "b\n"})
        root = self.adopter({"skills/a.md": BODY.replace("three", "THREE"), "skills/b.md": "b\n"})
        _, out, _ = run_cli(root, "diff", "--base", "dev-sync-1")
        self.assertEqual([f["path"] for f in out["files"]], ["skills/a.md"])

    def test_diff_is_a_unified_diff_from_base_to_ours(self):
        self.up.release("dev-sync-1", {"skills/a.md": BODY})
        root = self.adopter({"skills/a.md": BODY.replace("three", "THREE")})
        _, out, _ = run_cli(root, "diff", "--base", "dev-sync-1")
        self.assertIn("-three\n+THREE\n", out["files"][0]["diff"])

    def test_diff_compares_against_the_rendered_base(self):
        self.up.release("dev-sync-1", {"skills/a.md": "{{ISSUE_PREFIX}}\n"})
        root = self.adopter({"skills/a.md": "ZZ\n"})
        _, out, _ = run_cli(root, "diff", "--base", "dev-sync-1")
        self.assertEqual(out["files"], [])

    def test_diff_reports_a_file_deleted_locally(self):
        self.up.release("dev-sync-1", {"skills/a.md": BODY})
        root = self.adopter({})
        _, out, _ = run_cli(root, "diff", "--base", "dev-sync-1")
        self.assertEqual((out["files"][0]["path"], out["files"][0]["status"]), ("skills/a.md", "deleted"))

    def test_diff_flags_added_lines_that_hold_project_values(self):
        self.up.release("dev-sync-1", {"skills/a.md": BODY})
        root = self.adopter({"skills/a.md": BODY + "ask Demo about ZZ-12\n"})
        _, out, _ = run_cli(root, "diff", "--base", "dev-sync-1")
        self.assertEqual(out["files"][0]["project_values"], ["ask Demo about ZZ-12"])

    def test_diff_of_an_unknown_tag_is_an_error(self):
        self.up.release("dev-sync-1", {"skills/a.md": BODY})
        code, _, err = run_cli(self.adopter({}), "diff", "--base", "dev-sync-9")
        self.assertEqual(code, 3)
        self.assertIn("dev-sync-9", err)

    def test_diff_skips_never_sync_files(self):
        self.up.release("dev-sync-1", {"README.md": "r\n"})
        root = self.adopter({"README.md": "mine\n"})
        _, out, _ = run_cli(root, "diff", "--base", "dev-sync-1")
        self.assertEqual(out["files"], [])


class ImportTests(unittest.TestCase):
    def test_module_imports_without_tomllib(self):
        code = "import sys; sys.modules['tomllib'] = None; import scripts.sync.yab_sync"
        res = subprocess.run([sys.executable, "-W", "error", "-c", code], cwd=str(REPO), capture_output=True, text=True)
        self.assertEqual(res.returncode, 0, res.stderr)

    def test_script_runs_directly(self):
        res = subprocess.run([sys.executable, str(REPO / "scripts/sync/yab_sync.py"), "--help"],
                             capture_output=True, text=True, cwd="/")
        self.assertEqual(res.returncode, 0, res.stderr)


if __name__ == "__main__":
    unittest.main()
