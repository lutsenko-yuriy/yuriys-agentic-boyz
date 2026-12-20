import tempfile
import unittest
from pathlib import Path

from scripts.onboard.tests.test_onboard import needs_toml
from scripts.sync.tests.fixtures import Upstream, git, make_adopter, run_cli, write

BODY = "one\ntwo\nthree\nfour\nfive\nsix\nseven\n"


@needs_toml
class MergeCase(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = tmp.name
        self.up = Upstream(self.tmp)

    def adopter(self, files, sync=""):
        self.root = make_adopter(self.tmp, self.up, files, sync)
        return self.root

    def merge(self, base="dev-sync-1", *extra):
        return run_cli(self.root, "merge", "--base", base, *extra)

    def read(self, rel):
        return (self.root / rel).read_bytes()


class FileOutcomeTests(MergeCase):
    def test_upstream_change_is_taken_when_the_file_is_untouched_locally(self):
        self.up.release("dev-sync-1", {"skills/a.md": BODY})
        self.up.release("dev-sync-2", {"skills/a.md": BODY + "eight\n"})
        self.adopter({"skills/a.md": BODY})
        code, out, _ = self.merge()
        self.assertEqual((code, out["updated"], self.read("skills/a.md")), (0, ["skills/a.md"], (BODY + "eight\n").encode()))

    def test_local_edit_survives_when_upstream_did_not_change_the_file(self):
        self.up.release("dev-sync-1", {"skills/a.md": BODY})
        self.up.release("dev-sync-2", {})
        self.adopter({"skills/a.md": BODY + "mine\n"})
        self.merge()
        self.assertEqual(self.read("skills/a.md"), (BODY + "mine\n").encode())

    def test_non_overlapping_edits_merge_cleanly(self):
        self.up.release("dev-sync-1", {"skills/a.md": BODY})
        self.up.release("dev-sync-2", {"skills/a.md": "ONE\n" + BODY.split("\n", 1)[1]})
        self.adopter({"skills/a.md": BODY + "mine\n"})
        code, out, _ = self.merge()
        self.assertEqual((code, self.read("skills/a.md")), (0, ("ONE\n" + BODY.split("\n", 1)[1] + "mine\n").encode()))

    def test_overlapping_edits_conflict_with_diff3_markers(self):
        self.up.release("dev-sync-1", {"skills/a.md": BODY})
        self.up.release("dev-sync-2", {"skills/a.md": BODY.replace("three", "THEIRS")})
        self.adopter({"skills/a.md": BODY.replace("three", "OURS")})
        code, out, _ = self.merge()
        text = self.read("skills/a.md").decode()
        self.assertEqual((code, [c["path"] for c in out["conflicts"]]), (1, ["skills/a.md"]))
        self.assertTrue("<<<<<<<" in text and "|||||||" in text and ">>>>>>>" in text)

    def test_file_removed_upstream_is_deleted_when_untouched_locally(self):
        self.up.release("dev-sync-1", {"skills/a.md": BODY, "skills/b.md": "b\n"})
        self.up.release("dev-sync-2", {}, remove=["skills/b.md"])
        self.adopter({"skills/a.md": BODY, "skills/b.md": "b\n"})
        _, out, _ = self.merge()
        self.assertEqual((out["deleted"], (self.root / "skills/b.md").exists()), (["skills/b.md"], False))

    def test_file_removed_upstream_but_edited_locally_conflicts_and_is_kept(self):
        self.up.release("dev-sync-1", {"skills/b.md": "b\n"})
        self.up.release("dev-sync-2", {}, remove=["skills/b.md"])
        self.adopter({"skills/b.md": "b edited\n"})
        _, out, _ = self.merge()
        self.assertEqual((out["conflicts"][0]["kind"], self.read("skills/b.md")), ("modified_deleted", b"b edited\n"))

    def test_file_removed_locally_but_changed_upstream_conflicts_and_stays_removed(self):
        self.up.release("dev-sync-1", {"skills/b.md": "b\n"})
        self.up.release("dev-sync-2", {"skills/b.md": "b new\n"})
        self.adopter({})
        _, out, _ = self.merge()
        self.assertEqual((out["conflicts"][0]["kind"], (self.root / "skills/b.md").exists()), ("deleted_changed", False))

    def test_file_removed_locally_and_unchanged_upstream_stays_removed(self):
        self.up.release("dev-sync-1", {"skills/b.md": "b\n"})
        self.up.release("dev-sync-2", {})
        self.adopter({})
        _, out, _ = self.merge()
        self.assertEqual((out["conflicts"], (self.root / "skills/b.md").exists()), ([], False))

    def test_new_upstream_file_is_added(self):
        self.up.release("dev-sync-1", {"skills/a.md": BODY})
        self.up.release("dev-sync-2", {"skills/new.md": "new\n"})
        self.adopter({"skills/a.md": BODY})
        _, out, _ = self.merge()
        self.assertEqual((out["added"], self.read("skills/new.md")), (["skills/new.md"], b"new\n"))

    def test_file_added_on_both_sides_with_different_content_conflicts(self):
        self.up.release("dev-sync-1", {})
        self.up.release("dev-sync-2", {"skills/new.md": "theirs\n"})
        self.adopter({"skills/new.md": "ours\n"})
        _, out, _ = self.merge()
        self.assertEqual(out["conflicts"][0]["kind"], "add_add")

    def test_project_only_files_are_never_touched(self):
        self.up.release("dev-sync-1", {"skills/a.md": BODY})
        self.up.release("dev-sync-2", {"skills/a.md": BODY + "x\n"})
        self.adopter({"skills/a.md": BODY, "app/main.py": "print(1)\n"})
        self.merge()
        self.assertEqual(self.read("app/main.py"), b"print(1)\n")

    def test_merge_never_commits(self):
        self.up.release("dev-sync-1", {"skills/a.md": BODY})
        self.up.release("dev-sync-2", {"skills/a.md": BODY + "x\n"})
        self.adopter({"skills/a.md": BODY})
        head = git(self.root, "rev-parse", "HEAD")
        self.merge()
        self.assertEqual(git(self.root, "rev-parse", "HEAD"), head)


class RenderingTests(MergeCase):
    def test_placeholder_only_difference_is_not_a_change(self):
        self.up.release("dev-sync-1", {"skills/a.md": "prefix {{ISSUE_PREFIX}}\n"})
        self.up.release("dev-sync-2", {"skills/a.md": "prefix {{ISSUE_PREFIX}}\n"})
        self.adopter({"skills/a.md": "prefix ZZ\n"})
        _, out, _ = self.merge()
        self.assertEqual((out["updated"], out["conflicts"]), ([], []))

    def test_upstream_change_arrives_rendered_with_the_project_values(self):
        self.up.release("dev-sync-1", {"skills/a.md": "prefix {{ISSUE_PREFIX}}\n"})
        self.up.release("dev-sync-2", {"skills/a.md": "prefix {{ISSUE_PREFIX}} v2\n"})
        self.adopter({"skills/a.md": "prefix ZZ\n"})
        self.merge()
        self.assertEqual(self.read("skills/a.md"), b"prefix ZZ v2\n")

    def test_files_apply_does_not_render_are_compared_as_they_are(self):
        self.up.release("dev-sync-1", {"docs/knowledge/notes/x.md": "{{ISSUE_PREFIX}}\n"})
        self.up.release("dev-sync-2", {"docs/knowledge/notes/x.md": "{{ISSUE_PREFIX}} v2\n"})
        self.adopter({"docs/knowledge/notes/x.md": "{{ISSUE_PREFIX}}\n"})
        self.merge()
        self.assertEqual(self.read("docs/knowledge/notes/x.md"), b"{{ISSUE_PREFIX}} v2\n")


class ModeAndBinaryTests(MergeCase):
    def test_added_executable_file_stays_executable(self):
        self.up.release("dev-sync-1", {})
        self.up.release("dev-sync-2", {"scripts/run.sh": ("#!/bin/sh\n", True)})
        self.adopter({})
        self.merge()
        self.assertTrue((self.root / "scripts/run.sh").stat().st_mode & 0o111)

    def test_updated_executable_file_stays_executable(self):
        self.up.release("dev-sync-1", {"scripts/run.sh": ("#!/bin/sh\n", True)})
        self.up.release("dev-sync-2", {"scripts/run.sh": ("#!/bin/sh\necho 2\n", True)})
        self.adopter({"scripts/run.sh": ("#!/bin/sh\n", True)})
        self.merge()
        self.assertTrue((self.root / "scripts/run.sh").stat().st_mode & 0o111)

    def test_binary_changed_upstream_only_is_taken_byte_for_byte(self):
        self.up.release("dev-sync-1", {"assets/i.bin": b"\xff\x00\x01"})
        self.up.release("dev-sync-2", {"assets/i.bin": b"\xff\x00\x02"})
        self.adopter({"assets/i.bin": b"\xff\x00\x01"})
        self.merge()
        self.assertEqual(self.read("assets/i.bin"), b"\xff\x00\x02")

    def test_binary_changed_on_both_sides_conflicts_and_keeps_ours(self):
        self.up.release("dev-sync-1", {"assets/i.bin": b"\xff\x00\x01"})
        self.up.release("dev-sync-2", {"assets/i.bin": b"\xff\x00\x02"})
        self.adopter({"assets/i.bin": b"\xff\x00\x03"})
        _, out, _ = self.merge()
        self.assertEqual((out["conflicts"][0]["kind"], self.read("assets/i.bin")), ("binary", b"\xff\x00\x03"))


class NeverSyncTests(MergeCase):
    def setUp(self):
        super().setUp()
        self.up.release("dev-sync-1", {"README.md": "r\n", "skills/a.md": BODY, "extra/x.md": "x\n"})
        self.up.release("dev-sync-2", {"README.md": "r2\n", "skills/a.md": BODY + "y\n", "extra/x.md": "x2\n"})

    def test_default_never_sync_paths_are_untouched(self):
        self.adopter({"README.md": "mine\n", "skills/a.md": BODY, "extra/x.md": "x\n"})
        self.merge()
        self.assertEqual(self.read("README.md"), b"mine\n")

    def test_project_never_sync_glob_is_untouched(self):
        self.adopter({"README.md": "r\n", "skills/a.md": BODY, "extra/x.md": "x\n"}, 'never_sync = ["extra/**"]\n')
        self.merge()
        self.assertEqual(self.read("extra/x.md"), b"x\n")

    def test_other_files_still_sync_when_a_project_list_is_set(self):
        self.adopter({"README.md": "r\n", "skills/a.md": BODY, "extra/x.md": "x\n"}, 'never_sync = ["extra/**"]\n')
        self.merge()
        self.assertEqual(self.read("skills/a.md"), (BODY + "y\n").encode())

    def test_path_the_target_tag_protects_is_untouched_in_the_same_sync(self):
        guard = 'DEFAULT_NEVER_SYNC = ["extra/x.md"]\n'
        self.up.release("dev-sync-3", {"scripts/sync/yab_sync.py": guard, "extra/x.md": "x3\n"})
        self.adopter({"README.md": "r\n", "skills/a.md": BODY, "extra/x.md": "x\n"})
        self.merge("dev-sync-1", "--target", "dev-sync-3")
        self.assertEqual(self.read("extra/x.md"), b"x\n")


class AiResolveTests(MergeCase):
    def setUp(self):
        super().setUp()
        self.up.release("dev-sync-1", {"skills/a.md": BODY, "docs/b.md": BODY})
        self.up.release("dev-sync-2", {"skills/a.md": BODY.replace("three", "T"), "docs/b.md": BODY.replace("three", "T")})
        self.files = {"skills/a.md": BODY.replace("three", "O"), "docs/b.md": BODY.replace("three", "O")}

    def test_conflict_on_an_ai_resolve_path_is_flagged(self):
        self.adopter(self.files, 'ai_resolve = ["skills/**"]\n')
        _, out, _ = self.merge()
        flags = {c["path"]: c["ai_resolve"] for c in out["conflicts"]}
        self.assertTrue(flags["skills/a.md"])

    def test_conflict_elsewhere_is_not_flagged(self):
        self.adopter(self.files, 'ai_resolve = ["skills/**"]\n')
        _, out, _ = self.merge()
        flags = {c["path"]: c["ai_resolve"] for c in out["conflicts"]}
        self.assertFalse(flags["docs/b.md"])


class NoBaseTests(MergeCase):
    def test_identical_files_merge_cleanly_without_a_base(self):
        self.up.release("dev-sync-1", {"skills/a.md": BODY})
        self.adopter({"skills/a.md": BODY})
        _, out, _ = self.merge("none", "--target", "dev-sync-1")
        self.assertEqual((out["updated"], out["conflicts"]), ([], []))

    def test_differing_files_conflict_without_a_base(self):
        self.up.release("dev-sync-1", {"skills/a.md": BODY})
        self.adopter({"skills/a.md": BODY + "mine\n"})
        _, out, _ = self.merge("none", "--target", "dev-sync-1")
        self.assertEqual(out["conflicts"][0]["kind"], "add_add")

    def test_missing_files_are_added_without_a_base(self):
        self.up.release("dev-sync-1", {"skills/a.md": BODY})
        self.adopter({})
        _, out, _ = self.merge("none", "--target", "dev-sync-1")
        self.assertEqual(out["added"], ["skills/a.md"])


class ConfigDriftTests(MergeCase):
    def test_new_template_toml_key_is_reported(self):
        self.up.release("dev-sync-1", {"skill_router.toml": '[sync]\nupstream = "x"\n'})
        self.up.release("dev-sync-2", {"skill_router.toml": '[sync]\nupstream = "x"\nnew_key = 1\n\n[newtable]\na = 1\n'})
        self.adopter({})
        _, out, _ = self.merge()
        self.assertEqual(out["config_drift"], ["newtable.a", "sync.new_key"])

    def test_key_the_project_already_has_is_not_reported(self):
        self.up.release("dev-sync-1", {"skill_router.toml": '[sync]\nupstream = "x"\n'})
        self.up.release("dev-sync-2", {"skill_router.toml": '[sync]\nupstream = "x"\nhints = true\n'})
        self.adopter({}, "hints = false\n")
        _, out, _ = self.merge()
        self.assertEqual(out["config_drift"], [])


class FetchTests(MergeCase):
    def test_fetched_tags_land_in_the_private_namespace(self):
        self.up.release("dev-sync-1", {"skills/a.md": BODY})
        self.adopter({"skills/a.md": BODY})
        self.merge("none", "--target", "dev-sync-1")
        refs = git(self.root, "for-each-ref", "--format=%(refname)").split()
        self.assertIn("refs/yab-sync/dev-sync-1", refs)

    def test_fetched_tags_do_not_pollute_refs_tags(self):
        self.up.release("dev-sync-1", {"skills/a.md": BODY})
        self.adopter({"skills/a.md": BODY})
        self.merge("none", "--target", "dev-sync-1")
        self.assertEqual(git(self.root, "tag", "--list").strip(), "")

    def test_unknown_target_tag_is_an_error(self):
        self.up.release("dev-sync-1", {})
        self.adopter({})
        code, _, err = self.merge("none", "--target", "dev-sync-9")
        self.assertEqual(code, 3)
        self.assertIn("dev-sync-9", err)

    def test_default_target_is_the_latest_sync_tag(self):
        self.up.release("dev-sync-1", {"skills/a.md": "1\n"})
        self.up.release("dev-sync-10", {"skills/a.md": "10\n"})
        self.up.release("dev-sync-9", {"skills/a.md": "9\n"})
        self.adopter({"skills/a.md": "1\n"})
        _, out, _ = self.merge()
        self.assertEqual(out["target"], "dev-sync-10")

    def test_moved_marker_tag_is_warned(self):
        self.up.release("dev-sync-1", {"skills/a.md": "1\n"})
        self.up.release("dev-sync-2", {"skills/a.md": "2\n"})
        self.adopter({"skills/a.md": "1\n"})
        write(self.root, ".yab-synced", "tag=dev-sync-1\ncommit=%s\n" % ("0" * 40))
        _, out, _ = self.merge()
        self.assertTrue(any("moved" in w for w in out["warnings"]))


if __name__ == "__main__":
    unittest.main()
