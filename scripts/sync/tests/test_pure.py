import unittest

from scripts.sync import yab_sync as ys


class TagOrderTests(unittest.TestCase):
    def test_sync_tags_order_numerically(self):
        self.assertEqual(ys.order_tags(["dev-sync-10", "dev-sync-9", "dev-sync-1"]),
                         ["dev-sync-1", "dev-sync-9", "dev-sync-10"])

    def test_release_tags_order_by_semver(self):
        self.assertEqual(ys.order_tags(["v1.10.0", "v1.2.0", "v0.9.9"]), ["v0.9.9", "v1.2.0", "v1.10.0"])

    def test_release_tags_rank_after_sync_tags(self):
        self.assertEqual(ys.order_tags(["v0.1.0", "dev-sync-3"]), ["dev-sync-3", "v0.1.0"])

    def test_other_tags_are_ignored(self):
        self.assertEqual(ys.order_tags(["dev-sync-1", "nightly", "v1.0", "dev-sync-x"]), ["dev-sync-1"])

    def test_ahead_counts_tags_after_the_marker(self):
        self.assertEqual(ys.ahead("dev-sync-1", ["dev-sync-1", "dev-sync-2", "dev-sync-3"]), 2)

    def test_ahead_is_zero_at_the_latest_tag(self):
        self.assertEqual(ys.ahead("dev-sync-2", ["dev-sync-1", "dev-sync-2"]), 0)

    def test_ahead_is_none_for_a_tag_upstream_does_not_have(self):
        self.assertIsNone(ys.ahead("dev-sync-7", ["dev-sync-1", "dev-sync-2"]))


class GlobTests(unittest.TestCase):
    def test_literal_path_matches_itself(self):
        self.assertTrue(ys.matches("docs/a.md", ["docs/a.md"]))

    def test_star_stays_inside_one_segment(self):
        self.assertFalse(ys.matches("docs/sub/a.md", ["docs/*.md"]))

    def test_star_matches_inside_a_segment(self):
        self.assertTrue(ys.matches("docs/a.md", ["docs/*.md"]))

    def test_double_star_crosses_segments(self):
        self.assertTrue(ys.matches("docs/sub/deep/a.md", ["docs/**/a.md"]))

    def test_double_star_matches_zero_segments(self):
        self.assertTrue(ys.matches("docs/a.md", ["docs/**/a.md"]))

    def test_directory_entry_matches_everything_below(self):
        self.assertTrue(ys.matches("docs/knowledge/notes/x.md", ["docs/knowledge/notes"]))

    def test_trailing_slash_means_directory(self):
        self.assertTrue(ys.matches("docs/knowledge/notes/x.md", ["docs/knowledge/"]))

    def test_unrelated_path_does_not_match(self):
        self.assertFalse(ys.matches("skills/a.md", ["docs/**", "README.md"]))

    def test_prefix_of_a_name_is_not_a_directory_match(self):
        self.assertFalse(ys.matches("docs2/a.md", ["docs"]))


class DecideTests(unittest.TestCase):
    """The per-file merge table: base B, ours O, theirs T (None = absent)."""

    def test_ours_equal_to_theirs_is_unchanged(self):
        self.assertEqual(ys.decide(b"b", b"t", b"t"), "unchanged")

    def test_both_absent_is_unchanged(self):
        self.assertEqual(ys.decide(b"b", None, None), "unchanged")

    def test_untouched_locally_takes_theirs(self):
        self.assertEqual(ys.decide(b"b", b"b", b"t"), "take_theirs")

    def test_unchanged_upstream_keeps_ours(self):
        self.assertEqual(ys.decide(b"b", b"o", b"b"), "keep_ours")

    def test_changed_on_both_sides_merges(self):
        self.assertEqual(ys.decide(b"b", b"o", b"t"), "merge")

    def test_removed_upstream_and_untouched_locally_is_deleted(self):
        self.assertEqual(ys.decide(b"b", b"b", None), "delete")

    def test_removed_upstream_but_edited_locally_conflicts(self):
        self.assertEqual(ys.decide(b"b", b"o", None), "conflict_modified_deleted")

    def test_removed_locally_but_changed_upstream_conflicts(self):
        self.assertEqual(ys.decide(b"b", None, b"t"), "conflict_deleted_changed")

    def test_removed_locally_and_unchanged_upstream_stays_deleted(self):
        self.assertEqual(ys.decide(b"b", None, b"b"), "stay_deleted")

    def test_new_upstream_file_is_added(self):
        self.assertEqual(ys.decide(None, None, b"t"), "add")

    def test_new_file_on_both_sides_with_different_content_conflicts(self):
        self.assertEqual(ys.decide(None, b"o", b"t"), "conflict_add_add")


class ConfigTests(unittest.TestCase):
    def test_defaults_without_a_sync_table(self):
        cfg = ys.load_sync_config(None)
        self.assertEqual(cfg["upstream"], "lutsenko-yuriy/yuriys-agentic-boyz")

    def test_never_sync_defaults_are_always_present(self):
        cfg = ys.load_sync_config({"never_sync": ["extra/"]})
        self.assertIn("skill_router.toml", cfg["never_sync"])

    def test_project_never_sync_entries_are_added(self):
        cfg = ys.load_sync_config({"never_sync": ["extra/"]})
        self.assertIn("extra/", cfg["never_sync"])

    def test_glossary_is_never_synced_by_default(self):
        self.assertIn("docs/GLOSSARY.md", ys.load_sync_config(None)["never_sync"])

    def test_analytics_catalogue_is_never_synced_by_default(self):
        self.assertIn("docs/ANALYTICS_EVENTS.md", ys.load_sync_config(None)["never_sync"])

    def test_ai_resolve_defaults_to_empty(self):
        self.assertEqual(ys.load_sync_config({})["ai_resolve"], [])

    def test_target_defaults_are_read_without_running_the_code(self):
        source = b'X = 1\nDEFAULT_NEVER_SYNC = ["a.md", "b/"]\nraise SystemExit(9)\n'
        self.assertEqual(ys.defaults_from_source(source), ["a.md", "b/"])

    def test_unreadable_target_defaults_are_empty(self):
        self.assertEqual(ys.defaults_from_source(b"def broken(:\n"), [])

    def test_missing_target_defaults_are_empty(self):
        self.assertEqual(ys.defaults_from_source(b"X = 1\n"), [])


class MarkerTests(unittest.TestCase):
    def test_marker_round_trips(self):
        text = ys.marker_text("dev-sync-2", "abc123")
        self.assertEqual(ys.parse_marker(text), {"tag": "dev-sync-2", "commit": "abc123"})

    def test_marker_without_a_tag_is_rejected(self):
        self.assertIsNone(ys.parse_marker("commit=abc\n"))

    def test_marker_ignores_blank_and_comment_lines(self):
        self.assertEqual(ys.parse_marker("# note\n\ntag=dev-sync-1\ncommit=ff\n")["tag"], "dev-sync-1")


class UpstreamUrlTests(unittest.TestCase):
    def test_slug_becomes_a_github_url(self):
        self.assertEqual(ys.upstream_url("owner/repo", "/x"), "https://github.com/owner/repo.git")

    def test_git_url_is_kept(self):
        self.assertEqual(ys.upstream_url("git@host:o/r.git", "/x"), "git@host:o/r.git")

    def test_value_that_looks_like_a_git_option_is_rejected(self):
        with self.assertRaises(ys.SyncError):
            ys.upstream_url("--upload-pack=x", "/x")

    def test_relative_path_resolves_against_the_root(self):
        self.assertEqual(ys.upstream_url("../yab", "/work/proj"), "/work/yab")


if __name__ == "__main__":
    unittest.main()
