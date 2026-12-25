import json
import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from scripts.changelog import changelog
from scripts.onboard import bash_policy, gate, onboard
from scripts.onboard.tests import template_only

ROOT = Path(__file__).resolve().parents[3]
SKILL_DIR = ROOT / "skills" / "configure" / "onboard"
SKILL = SKILL_DIR / "SKILL.md"
RESOURCES = SKILL_DIR / "resources"
STUB = ROOT / ".claude" / "commands" / "onboard.md"
CALIBRATE = ROOT / "skills" / "configure" / "calibrate" / "SKILL.md"

VERBS = "edit|write|create|modify|fill|replace|delete|add|update|change|append|set|remove|rewrite|overwrite|rename|move|save"
VERB = r"\b(?:%s)(?:s|es)?\b:?" % VERBS  # whole word, optional inflection or colon
WRITE_RE = re.compile(VERB + r"\s+`([^`]+)`", re.IGNORECASE)
HUMAN_MARK = "separate terminal"
BASH_FENCE_RE = re.compile(r"^```bash\n(.*?)^```", re.MULTILINE | re.DOTALL)
INLINE_CMD_RE = re.compile(r"`((?:python3[\w.]*|/\S*python3[\w.]*|git|gh|ls|cat|grep|rg|find|head|tail|wc) [^`]*)`")
MCP_RE = re.compile(r"\bmcp__\w+__\w+")


def skill_files():
    return [SKILL] + sorted(RESOURCES.glob("*.md"))


def text_of(paths):
    return "\n".join(p.read_text(encoding="utf-8") for p in paths)


def block(name, text):
    m = re.search(r"<!-- onboard:%s\b(.*?)-->" % name, text, re.DOTALL)
    return m.group(1) if m else None


def declared_writes(text):
    m = re.search(r"<!-- onboard:writes -->(.*?)<!-- /onboard:writes -->", text, re.DOTALL)
    return re.findall(r"^- `([^`]+)`", m.group(1), re.MULTILINE) if m else []


def human_commands(text):
    """Backticked commands on lines that send the human to a separate terminal window."""
    return [c for ln in text.splitlines() if HUMAN_MARK in ln for c in re.findall(r"`([^`]+)`", ln)]


def agent_text(text):
    """The skill text minus the human-only commands."""
    out = []
    for ln in text.splitlines():
        out.append(re.sub(r"`[^`]+`", "", ln) if HUMAN_MARK in ln else ln)
    return "\n".join(out)


def bash_lines(text):
    text = agent_text(text).replace("<git-common-dir>", ".git")  # stands for the output of the previous command
    lines = []
    for body in BASH_FENCE_RE.findall(text):
        lines += [ln.strip() for ln in body.splitlines() if ln.strip() and not ln.strip().startswith("#")]
    return lines + INLINE_CMD_RE.findall(text)


class SkillFilesTest(unittest.TestCase):
    def test_files_exist(self):
        for p in (SKILL, RESOURCES / "orientation.md", RESOURCES / "artifact-guide.md", STUB):
            self.assertTrue(p.is_file(), p)

    def test_frontmatter(self):
        head = SKILL.read_text(encoding="utf-8").split("---")[1]
        fm = dict(re.findall(r"^(\w+):\s*(.*)$", head, re.MULTILINE))
        self.assertEqual("onboard", fm["name"])
        for key in ("effort", "reasoning", "description"):
            self.assertTrue(fm.get(key), key)

    def test_stub_runs_inline(self):
        stub = STUB.read_text(encoding="utf-8")
        self.assertIn("skills/configure/onboard/SKILL.md", stub)
        for banned in ("skill_router", "subagent", "Agent"):
            self.assertNotIn(banned, stub)

    def test_no_known_placeholder_tokens(self):
        # apply would substitute them and check would flag them; the skill must not contain any.
        for p in skill_files() + [STUB]:
            self.assertEqual([], onboard.PLACEHOLDER_RE.findall(p.read_text(encoding="utf-8")), p)

    def test_no_spawning_or_other_skills(self):
        text = text_of(skill_files())
        self.assertNotRegex(text, r"(?i)\bspawn")
        self.assertNotRegex(text, r"(?i)Agent tool|\bSkill tool")


class WritePathsTest(unittest.TestCase):
    def test_declared_writes_are_bootstrap_paths(self):
        declared = declared_writes(SKILL.read_text(encoding="utf-8"))
        self.assertTrue(declared)
        for path in declared:
            self.assertIn(path, gate.BOOTSTRAP_PATHS)

    def test_every_write_instruction_is_declared_and_allowed(self):
        text = text_of(skill_files())
        declared = set(declared_writes(SKILL.read_text(encoding="utf-8")))
        found = set(WRITE_RE.findall(text))
        self.assertTrue(found)
        self.assertEqual(set(), found - declared, "write instruction for an undeclared path")
        self.assertEqual(set(), declared - found, "declared path with no write instruction")
        for path in found:
            self.assertIn(path, gate.BOOTSTRAP_PATHS)

    def test_artifacts_all_written(self):
        found = set(WRITE_RE.findall(text_of(skill_files())))
        for rel in onboard.ARTIFACTS + ["skill_router.toml", "docs/MODEL_TIERS.md"]:
            self.assertIn(rel, found)

    def test_never_writes_command_stubs(self):
        self.assertNotRegex(text_of(skill_files()), r"(?i)(Edit|Write|Create|update)\s+`?\.claude/commands")


class BashAndToolsTest(unittest.TestCase):
    def test_every_command_is_allowlisted(self):
        cmds = bash_lines(text_of(skill_files()))
        self.assertTrue(cmds)
        for cmd in cmds:
            allowed, reason = bash_policy.is_allowed(cmd)
            self.assertTrue(allowed, "%s: %s" % (cmd, reason))

    def test_all_four_subcommands_used(self):
        cmds = " ".join(bash_lines(text_of(skill_files())))
        for sub in sorted(bash_policy.ONBOARD_SUBCOMMANDS):
            self.assertIn("scripts/onboard/onboard.py %s" % sub, cmds)

    def test_step_a_uses_every_remote_form(self):
        cmds = bash_lines(text_of(skill_files()))
        for tail in ("remote --new NAME", "remote --new NAME --public", "remote --url URL", "remote --none"):
            self.assertIn("python3 scripts/onboard/onboard.py " + tail, cmds)
        step_a = next(ln for ln in SKILL.read_text(encoding="utf-8").splitlines() if ln.startswith("Step A"))
        self.assertIn("gh_authenticated", step_a)
        self.assertIn("consent", step_a)
        self.assertIn("only a URL the user typed", step_a)

    def test_never_uses_force(self):
        self.assertNotIn("--force", " ".join(bash_lines(text_of(skill_files()))))

    def test_mcp_tools_are_read_verbs(self):
        for name in MCP_RE.findall(text_of(skill_files())):
            self.assertTrue(name.split("__", 2)[2].startswith(gate.MCP_READ_PREFIXES), name)

    def test_declared_tools_pass_the_gate(self):
        tools = block("tools", SKILL.read_text(encoding="utf-8"))
        self.assertIsNotNone(tools)
        allowed = gate.PASS_TOOLS | set(gate.WRITE_TOOLS) | {"Bash"}
        names = [t.strip() for t in tools.replace("\n", " ").split(",") if t.strip()]
        self.assertTrue(names)
        for name in names:
            self.assertIn(name, allowed)
        self.assertIn("AskUserQuestion", names)


class ConfigAgreementTest(unittest.TestCase):
    def test_project_keys_are_known_and_required_ones_covered(self):
        keys = (block("project-keys", SKILL.read_text(encoding="utf-8")) or "").split()
        self.assertTrue(keys)
        self.assertEqual(onboard.PROJECT_KEYS, set(keys))
        for field in onboard.REQUIRED_PROJECT_FIELDS:
            self.assertIn(field, keys)

    def test_pm_choices_match_providers(self):
        text = text_of(skill_files())
        for pm in onboard.PM_TOOLS:
            self.assertIn('"%s"' % pm, text)
        self.assertNotIn("github_issues", text)

    def test_manual_placeholders_are_named(self):
        # Placeholders apply never fills, still present in tracked files, must have a manual step in the skill.
        out = subprocess.run(["git", "-C", str(ROOT), "ls-files", "-z"], capture_output=True, text=True).stdout
        manual = set(onboard.KNOWN_PLACEHOLDERS) - set(onboard.PLACEHOLDER_FIELDS) - onboard.DERIVED_PLACEHOLDERS
        present = set()
        for rel in (f for f in out.split("\0") if f and onboard._scanned(f)):
            if rel.startswith("skills/configure/onboard/"):
                continue
            try:
                found = onboard.PLACEHOLDER_RE.findall((ROOT / rel).read_text(encoding="utf-8"))
            except (UnicodeDecodeError, OSError):
                continue
            present |= {f[2:-2] for f in found}
        text = text_of(skill_files())
        for name in sorted(manual & present):
            self.assertIn("`%s`" % name, text)  # the bare backticked name, not e.g. CODE_STYLE.md

    def test_none_and_real_value_keys_partition_the_project_keys(self):
        text = SKILL.read_text(encoding="utf-8")
        none_ok = set((block("none-ok", text) or "").split())
        real = set((block("real-value", text) or "").split())
        empty_ok = set((block("empty-ok", text) or "").split())
        self.assertTrue(none_ok and real and empty_ok)
        self.assertEqual(set(), (none_ok & real) | (empty_ok & (none_ok | real)))
        self.assertEqual(onboard.PROJECT_KEYS - {"keep_licence"}, none_ok | real | empty_ok)

    @template_only
    def test_none_is_only_allowed_where_no_consumer_pastes_it(self):
        # Every consumer of a none-ok key's placeholder must be a file where `none` reads naturally.
        harmless = {"docs/experiments/README.md"}
        none_ok = set((block("none-ok", SKILL.read_text(encoding="utf-8")) or "").split())
        out = subprocess.run(["git", "-C", str(ROOT), "ls-files", "-z"], capture_output=True, text=True).stdout
        # EXPERIMENT_TOOL is derived from [tools].feature_flags, which may be none.
        names = [next(n for n, f in onboard.PLACEHOLDER_FIELDS.items() if f == key) for key in sorted(none_ok)]
        for key, name in zip(sorted(none_ok) + ["feature_flags"], names + ["EXPERIMENT_TOOL"]):
            token = "{{%s}}" % name
            users = {f for f in out.split("\0") if f and onboard._scanned(f)
                     and (ROOT / f).is_file() and not f.startswith("skills/configure/onboard/")
                     and token in (ROOT / f).read_text(encoding="utf-8")}
            self.assertLessEqual(users, harmless, "%s: %s" % (key, sorted(users - harmless)))

    def test_tool_keys_match(self):
        keys = (block("tool-keys", SKILL.read_text(encoding="utf-8")) or "").split()
        self.assertEqual(onboard.TOOL_KEYS, keys)

    def test_tools_rule_covers_missing_table_and_empty_value(self):
        config = (ROOT / "skills/shared/project-config.md").read_text(encoding="utf-8")
        rule = config.split("## Tools", 1)[1].split("\n## ", 1)[0]
        self.assertIn("missing `[tools]` table", rule)
        self.assertIn("empty value", rule)
        self.assertRegex(rule, r"(?i)consumers act only on `none`")

    def test_tool_consumers_name_their_key(self):
        config = (ROOT / "skills/shared/project-config.md").read_text(encoding="utf-8")
        for key in onboard.TOOL_KEYS:
            self.assertIn("`[tools].%s`" % key, config)
        for rel, key in [
            ("skills/design/analyze/SKILL.md", "analytics"),
            ("docs/workflows/FEATURE.md", "feature_flags"),
            ("skills/manage/checkup/resources/light-dimensions.md", "feature_flags"),
        ]:
            with self.subTest(rel):
                text = (ROOT / rel).read_text(encoding="utf-8")
                self.assertIn("[tools].%s" % key, text)
                # The missing-table / empty-value rule lives once in project-config.md; consumers point to it.
                self.assertIn("skills/shared/project-config.md", text)
                self.assertNotRegex(text, r"(?i)(missing|no) `\[tools\]` table|empty value")

    def test_release_keys_match(self):
        keys = (block("release-keys", SKILL.read_text(encoding="utf-8")) or "").split()
        self.assertEqual(onboard.RELEASE_KEYS, keys)

    def test_onboard_asks_release_questions_after_tools(self):
        step = SKILL.read_text(encoding="utf-8").split("### 4.")[1].split("### 5.")[0]
        self.assertLess(step.index("[tools]"), step.index("[release]"))
        for key in onboard.RELEASE_KEYS:
            self.assertIn("`%s`" % key, step)
        self.assertRegex(step, r"`none` for `version_gates` without asking")

    def test_release_rule_covers_missing_table_and_empty_value(self):
        config = (ROOT / "skills/shared/project-config.md").read_text(encoding="utf-8")
        rule = config.split("## Release", 1)[1].split("\n## ", 1)[0]
        for key in onboard.RELEASE_KEYS:
            self.assertIn("`[release].%s`" % key, rule)
        self.assertIn("missing `[release]` table", rule)
        self.assertIn("empty value", rule)
        self.assertIn("docs/VERSIONING.md", rule)
        self.assertIn("{tag}", rule)
        self.assertIn("{version}", rule)

    def test_version_management_points_to_prepare_release(self):
        config = (ROOT / "skills/shared/project-config.md").read_text(encoding="utf-8")
        section = config.split("## Version management", 1)[1].split("\n## ", 1)[0]
        self.assertIn("/prepare-release", section)
        self.assertNotRegex(section, r"(?i)bump version name manually")

    @template_only
    def test_analytics_catalogue_names_its_key(self):
        # Adopters own docs/ANALYTICS_EVENTS.md (their event catalogue), so only the shipped template is checked.
        self.assertIn("[tools].analytics", (ROOT / "docs/ANALYTICS_EVENTS.md").read_text(encoding="utf-8"))

    def test_every_key_needs_a_concrete_value(self):
        text = SKILL.read_text(encoding="utf-8")
        self.assertRegex(text, r"never leave a key empty")
        self.assertIn("`none`", text)
        self.assertNotRegex(text, r"(?i)leave a key empty if")

    def test_calibrate_step_forbids_shell_and_fetching(self):
        step = SKILL.read_text(encoding="utf-8").split("### 8.")[1].split("### 9.")[0]
        self.assertRegex(step, r"(?i)do not run any shell")
        self.assertRegex(step, r"(?i)ask the user for the model ids")

    def test_calibrate_reused_by_reference(self):
        text = SKILL.read_text(encoding="utf-8")
        self.assertIn("skills/configure/calibrate/SKILL.md", text)
        self.assertTrue(CALIBRATE.is_file())


class BriefStepTest(unittest.TestCase):
    def brief_step(self):
        text = SKILL.read_text(encoding="utf-8")
        m = re.search(r"### \d+\. Project brief.*?(?=\n### \d+\.)", text, re.DOTALL)
        self.assertIsNotNone(m, "Project brief step not found in SKILL.md")
        return m.group(0)

    def mark_step(self):
        text = SKILL.read_text(encoding="utf-8")
        m = re.search(r"### \d+\. Check, mark, orient(.*)", text, re.DOTALL)
        self.assertIsNotNone(m, "Check, mark, orient step not found in SKILL.md")
        return m.group(1)

    def test_brief_step_exists(self):
        self.assertRegex(SKILL.read_text(encoding="utf-8"), r"### \d+\. Project brief")

    def test_brief_step_has_publication_check(self):
        self.assertRegex(self.brief_step(), r"(?i)private|proprietary")

    def test_brief_step_writes_product_spec(self):
        self.assertIn("docs/PRODUCT_SPEC.md", self.brief_step())

    def test_brief_step_writes_glossary(self):
        self.assertIn("docs/GLOSSARY.md", self.brief_step())

    def test_brief_step_lists_existing_tickets(self):
        self.assertIn("gh issue list", self.brief_step())

    def test_brief_step_proposes_backlog(self):
        self.assertRegex(self.brief_step(), r"(?i)backlog|ticket")

    def test_brief_docs_verified_before_mark(self):
        self.assertRegex(self.mark_step(), r"(?i)PRODUCT_SPEC\.md|brief")


class StepReferenceTest(unittest.TestCase):
    def test_references_point_at_existing_steps(self):
        text = SKILL.read_text(encoding="utf-8")
        headings = dict(re.findall(r"^### (\d+)\. (.*)$", text, re.MULTILINE))
        for n in re.findall(r"\bstep (\d+)\b", text):
            self.assertIn(n, headings)

    def test_already_configured_path_is_in_the_mode_step(self):
        text = SKILL.read_text(encoding="utf-8")
        headings = dict(re.findall(r"^### (\d+)\. (.*)$", text, re.MULTILINE))
        n = re.search(r"already-configured path of step (\d+)", text).group(1)
        self.assertIn("mode", headings[n].lower())


class NoStrayWriteVerbsTest(unittest.TestCase):
    VERB_RE = re.compile(VERB + r"\s+(?!`)", re.IGNORECASE)

    def offenders(self, name, text, declared):
        out = []
        for ln in text.splitlines():
            if ln.lstrip().startswith(("description:", "<!-- onboard:", "<!-- /onboard:")):
                continue  # frontmatter and the structured declaration markers
            scrubbed = re.sub(r"`[^`]*`", "``", ln) if HUMAN_MARK in ln else ln  # human-only commands are not prose
            if self.VERB_RE.search(scrubbed):
                out.append("%s: %s" % (name, ln.strip()[:100]))
            for tok in WRITE_RE.findall(ln):
                if tok not in declared:
                    out.append("%s: unlisted target %s" % (name, tok))
        return out

    def test_write_verbs_are_followed_by_a_listed_path(self):
        declared = set(declared_writes(SKILL.read_text(encoding="utf-8")))
        offenders = []
        for p in skill_files():
            offenders += self.offenders(p.name, p.read_text(encoding="utf-8"), declared)
        self.assertEqual([], offenders)

    def test_backticked_write_on_an_agent_line_is_flagged(self):
        for ln in ("Then `Write docs/PRODUCT_SPEC.md` with a summary.", "Then `update README.md` with the name."):
            self.assertTrue(self.offenders("x", ln, set()), ln)

    def test_backticked_command_on_a_human_line_is_not_flagged(self):
        ln = "Ask the user to open a separate terminal and paste `git remote remove origin`."
        self.assertEqual([], self.offenders("x", ln, set()))


def make_clone(parent, origin=None, sentinel=False):
    """A scratch git repo holding this working tree's tracked files (README included)."""
    dest = Path(parent) / "clone"
    dest.mkdir()
    out = subprocess.run(["git", "-C", str(ROOT), "ls-files", "-z"], capture_output=True, text=True, check=True).stdout
    for rel in (f for f in out.split("\0") if f):
        src = ROOT / rel
        if src.is_file() and not src.is_symlink():
            (dest / rel).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src, dest / rel)
    subprocess.run(["git", "-C", str(dest), "init", "-q"], check=True)
    subprocess.run(["git", "-C", str(dest), "add", "-A"], check=True)  # apply and check only see tracked files
    if origin:
        subprocess.run(["git", "-C", str(dest), "remote", "add", "origin", origin], check=True)
    if sentinel:
        (dest / ".yab-template").write_text("repo=%s\n" % onboard.YAB_REPO)
    return dest.resolve()


def has_tomllib():
    try:
        import tomllib  # noqa: F401
        return True
    except ImportError:
        return False


def write_config(root, empty=()):
    project = {k: "none" for k in onboard.PROJECT_KEYS if k not in ("keep_licence", "code_repo_dir")}
    project.update(name="Demo", description="A demo", issue_prefix="DEM", architecture_summary="Layered")
    tools = {k: "none" for k in onboard.TOOL_KEYS}
    for key in empty:
        (tools if key in tools else project)[key] = ""
    lines = ['[providers]', 'pm = "github"', 'vcs = "github"', "", "[project]"]
    lines += ['%s = %s' % (k, json.dumps(v)) for k, v in sorted(project.items())]
    lines += ["", "[tools]"] + ['%s = %s' % (k, json.dumps(v)) for k, v in tools.items()]
    lines += ["", "[release]"] + ['%s = "none"' % k for k in onboard.RELEASE_KEYS]
    (root / "skill_router.toml").write_text("\n".join(lines) + "\n")


def stranded(root):
    """Placeholders left after apply in files the skill may not write."""
    writes = set(declared_writes(SKILL.read_text(encoding="utf-8")))
    left = {}
    for rel in onboard._tracked_files(root):
        if not onboard._scanned(rel) or not (root / rel).is_file():
            continue
        found = onboard.PLACEHOLDER_RE.findall((root / rel).read_text(encoding="utf-8"))
        if found and rel not in writes:
            left[rel] = found
    return left


@unittest.skipUnless(has_tomllib(), "needs Python 3.11+")
class ApplyEndToEndTest(unittest.TestCase):
    @template_only
    def test_concrete_values_leave_no_placeholder_outside_the_writes_list(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = make_clone(tmp)
            write_config(root)
            onboard.apply(root)
            self.assertEqual({}, stranded(root))

    def test_applied_adopter_clone_has_no_readme_placeholders(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = make_clone(tmp)
            write_config(root)
            onboard.apply(root)
            self.assertNotIn("README.md", onboard.check(root)["placeholders"])

    @template_only
    def test_an_empty_value_would_strand_onboarding(self):
        # Why the skill demands `none`: this placeholder lives in a file the gate will not let the agent edit.
        with tempfile.TemporaryDirectory() as tmp:
            root = make_clone(tmp)
            write_config(root, empty=["feature_flags"])
            onboard.apply(root)
            self.assertIn("docs/experiments/README.md", stranded(root))


@unittest.skipUnless(has_tomllib(), "needs Python 3.11+")
class TemplateFlowTest(unittest.TestCase):
    """State table: sentinel x origin x answer.

    no sentinel                 -> ordinary flow (setup-incomplete or configured)
    sentinel, origin YAB, (a)   -> template_mode; agent runs plain `mark` (check is ok in template mode)
    sentinel, origin YAB, (b)   -> template_mode; apply refuses; human repoints origin, then as the next row
    sentinel, origin not YAB    -> template_mode false + sentinel error; ordinary flow; apply deletes the sentinel
    (fork maintenance: the human runs `mark --force`, the one case where check stays not ok)
    """

    YAB_URL = "https://github.com/%s.git" % onboard.YAB_REPO

    @template_only
    def test_yab_origin_is_template_mode_and_plain_mark_works(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = make_clone(tmp, self.YAB_URL, sentinel=True)
            result = onboard.check(root)
            self.assertTrue(result["template_mode"])
            self.assertTrue(result["ok"], result["errors"])
            self.assertEqual(0, onboard.mark(root, force=False))

    def test_yab_origin_refuses_apply(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = make_clone(tmp, self.YAB_URL, sentinel=True)
            write_config(root)
            with self.assertRaises(onboard.Refused):
                onboard.apply(root)

    def test_after_repointing_origin_the_flow_continues_and_apply_removes_the_sentinel(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = make_clone(tmp, self.YAB_URL, sentinel=True)
            subprocess.run(["git", "-C", str(root), "remote", "set-url", "origin", "https://github.com/me/proj.git"], check=True)
            result = onboard.check(root)
            self.assertFalse(result["template_mode"])
            self.assertTrue(any(".yab-template present" in e for e in result["errors"]))
            write_config(root)
            self.assertTrue(onboard.apply(root)["sentinel_deleted"])
            self.assertFalse((root / ".yab-template").exists())
            self.assertFalse(any(".yab-template" in e for e in onboard.check(root)["errors"]))

    def test_fresh_changelog_strips_unreleased_entries(self):
        text = "# Changelog\n\n---\n\n## [Unreleased]\n- entry\n\n<!-- comment -->\n"
        result = onboard._fresh_changelog(text)
        self.assertNotIn("## [Unreleased]", result)
        self.assertIn("<!-- comment -->", result)

    def test_fresh_changelog_already_clean_is_unchanged(self):
        text = "# Changelog\n\n---\n\n<!-- comment -->\n"
        result = onboard._fresh_changelog(text)
        self.assertEqual(text, result)

    def test_fresh_changelog_strips_versioned_release_sections(self):
        text = "# Changelog\n\n---\n\n## [1.0.0] — 2026-01-01\n- entry\n\n<!-- comment -->\n"
        result = onboard._fresh_changelog(text)
        self.assertNotIn("## [1.0.0]", result)
        self.assertIn("<!-- comment -->", result)

    def test_fresh_changelog_preserves_blank_line_before_footer_comment(self):
        text = "# Changelog\n\n---\n\n## [Unreleased]\n- entry\n\n<!-- footer -->\n"
        result = onboard._fresh_changelog(text)
        self.assertIn("\n\n<!-- footer -->", result)

    def test_fresh_changelog_no_separator_returns_unchanged(self):
        text = "# Changelog\nno separator here\n"
        result = onboard._fresh_changelog(text)
        self.assertEqual(text, result)

    @template_only
    def test_new_project_gets_an_empty_changelog_and_must_replace_the_readme(self):
        # Template-only: YAB ships an empty CHANGELOG; an onboarded project's CHANGELOG and README are its own.
        with tempfile.TemporaryDirectory() as tmp:
            root = make_clone(tmp, "https://github.com/me/proj.git", sentinel=True)
            write_config(root)
            onboard.apply(root)
            text = (root / "docs/CHANGELOG.md").read_text()
            self.assertNotIn("## [Unreleased]", onboard._strip_comments(text))  # the footer comment shows the format
            self.assertIn(changelog.MARKER, text.splitlines())  # a new project's CHANGELOG is linted from the start
            errors = onboard.check(root)["errors"]
            self.assertTrue(any(e.startswith("README.md is still the YAB template README") for e in errors))

    @template_only
    def test_readme_step_names_the_template_title(self):
        title = onboard.TEMPLATE_README_TITLE
        self.assertTrue((ROOT / "README.md").read_text(encoding="utf-8").startswith("# %s\n" % title))
        self.assertIn('Write `README.md` for the project', SKILL.read_text(encoding="utf-8"))
        self.assertIn('titled "%s"' % title, SKILL.read_text(encoding="utf-8"))

    def test_origin_not_yab_never_asks_the_template_question(self):
        text = SKILL.read_text(encoding="utf-8")
        self.assertIn("`template_mode` is true", text)
        self.assertIn(".yab-template present", text)

    def test_human_only_commands_run_in_a_separate_terminal_not_via_bang(self):
        text = text_of(skill_files())
        human = human_commands(text)
        self.assertEqual(3, len(human))
        self.assertTrue(any(c.endswith("&& gh auth login") for c in human))
        self.assertTrue(any("&& git add <the files it listed>" in c for c in human))
        self.assertTrue(any(c.endswith("onboard.py mark --force") for c in human))
        for c in human:
            # A new terminal opens in ~: the line must cd to the repo root and use the interpreter probe found.
            self.assertTrue(c.startswith("cd <absolute repo root> && "), c)
            self.assertNotIn("python3.12", c)
            self.assertFalse(c.startswith("!"), c)
        self.assertTrue(any("<interpreter> scripts/onboard/onboard.py mark --force" in c for c in human))
        self.assertIn("git rev-parse --show-toplevel", text)
        self.assertNotRegex(text, r"`! ")
        self.assertNotRegex(text, r"runs as the user")
        for ln in (ln for ln in text.splitlines() if HUMAN_MARK in ln):
            self.assertRegex(ln, r'say "done"')
        step_a = next(ln for ln in text.splitlines() if ln.startswith("Human step A"))
        step_b = next(ln for ln in text.splitlines() if ln.startswith("Human step B"))
        self.assertIn("re-run check", step_a)
        self.assertRegex(step_b, r"\bstop\b")
        self.assertNotIn("re-run check", step_b)
        self.assertNotRegex(step_b, r"(?i)re-run `?apply|step 9")
        # The marker lives in the git common dir (also right for linked worktrees); no fallback to asking the user.
        for cmd in ("git rev-parse --git-common-dir", "ls .git/yab/onboarded"):
            self.assertTrue(bash_policy.is_allowed(cmd)[0], cmd)
        self.assertIn("`ls <git-common-dir>/yab/onboarded`", text)
        self.assertNotIn("ask the user to confirm instead", text)
        self.assertNotIn("`ls .git/yab", text)
        # Outside those instructions the agent must never be told to run set-url or --force.
        stripped = agent_text(text)
        self.assertNotIn("set-url", stripped)
        self.assertNotIn("--force", stripped)


class RegistrationTest(unittest.TestCase):
    def test_agents_md_lists_onboard_and_scopes_calibrate(self):
        rows = [ln for ln in (ROOT / "AGENTS.md").read_text(encoding="utf-8").splitlines() if ln.startswith("| skills/")]
        onboard_row = [ln for ln in rows if "skills/configure/onboard/SKILL.md" in ln]
        self.assertEqual(1, len(onboard_row))
        calibrate_row = next(ln for ln in rows if "skills/configure/calibrate/SKILL.md" in ln)
        self.assertIn("re-map", calibrate_row.lower())
        self.assertIn("/onboard", calibrate_row)


class MergePrChangelogTest(unittest.TestCase):
    MERGE_PR = ROOT / "skills" / "manage" / "merge-pr"

    def merge_pr_text(self):
        return text_of([self.MERGE_PR / "SKILL.md"] + sorted((self.MERGE_PR / "resources").glob("*.md")))

    def test_named_changelog_subcommands_exist(self):
        named = set(re.findall(r"changelog\.py (\w+)", self.merge_pr_text()))
        self.assertIn("lint", named)
        self.assertLessEqual(named, set(changelog.SUBCOMMANDS))

    def test_merge_pr_writes_unreleased_and_never_bumps(self):
        text = (self.MERGE_PR / "SKILL.md").read_text(encoding="utf-8")
        self.assertIn("## [Unreleased]", text)
        self.assertNotRegex(text, r"(?im)^#+ .*bump the version")
        self.assertNotRegex(text, r"(?m)^## \[X\.Y\.Z\]")  # no numbered heading template

    def test_merge_pr_never_writes_inside_the_footer_comment(self):
        step = (self.MERGE_PR / "SKILL.md").read_text(encoding="utf-8").split("### 2.")[1].split("### 3.")[0]
        self.assertIn("outside any HTML comment", step)

    def test_tag_table_lists_every_tag(self):
        table = (self.MERGE_PR / "resources" / "changelog-tags.md").read_text(encoding="utf-8")
        for tag in changelog.TAGS:
            self.assertIn("`[%s]`" % tag, table)
        for mark in changelog.MARKS:
            self.assertIn(mark, table)


    def test_merge_pr_prefers_merge_commits_and_falls_back(self):
        text = (self.MERGE_PR / "SKILL.md").read_text(encoding="utf-8")
        self.assertIn("gh repo view --json mergeCommitAllowed,squashMergeAllowed,rebaseMergeAllowed", text)
        merge, squash, rebase = (text.index("gh pr merge {number} --%s --delete-branch" % m)
                                 for m in ("merge", "squash", "rebase"))
        self.assertLess(merge, squash)
        self.assertLess(squash, rebase)
        self.assertRegex(text, r"`glab mr merge[^`]*`.*GitLab project's own merge (method|setting)")
        self.assertRegex(text, r"(?i)first-parent.*every (merge )?method")


class PrepareReleaseTest(unittest.TestCase):
    DIR = ROOT / "skills" / "manage" / "prepare-release"
    SKILL = DIR / "SKILL.md"

    def text(self):
        return text_of([self.SKILL] + sorted((self.DIR / "resources").glob("*.md")))

    def test_frontmatter(self):
        head = self.SKILL.read_text(encoding="utf-8").split("---")[1]
        for line in ["name: prepare-release", "effort: FOCUSED", "reasoning: TACTICAL", "needs_session_tools: true"]:
            self.assertIn(line, head)

    def test_named_changelog_subcommands_exist(self):
        named = set(re.findall(r"changelog\.py (\w+)", self.text()))
        self.assertLessEqual({"lint", "unreleased", "propose", "latest", "cut"}, named)
        self.assertLessEqual(named, set(changelog.SUBCOMMANDS))

    def test_names_its_config_keys_and_points_to_project_config(self):
        text = self.SKILL.read_text(encoding="utf-8")
        for key in onboard.RELEASE_KEYS:
            self.assertIn("[release].%s" % key, text)
        self.assertIn("[tools].feature_flags", text)
        self.assertIn("skills/shared/project-config.md", text)
        # The missing-table / empty-value rule lives once in project-config.md.
        self.assertNotRegex(text, r"(?i)(missing|no) `\[release\]` table|empty value")

    def test_supplied_marks_go_through_the_script(self):
        text = self.SKILL.read_text(encoding="utf-8")
        for step in ("## 5.", "## 6."):
            self.assertIn("--mark", text.split(step)[1].split("\n## ")[0], step)
        self.assertNotRegex(text, r"(?i)yourself \(MAJOR > MINOR > PATCH\)|edit those lines")

    def test_flags_switch_on_only_after_the_job_succeeded(self):
        step = self.SKILL.read_text(encoding="utf-8").split("## 9.")[1].split("\n## ")[0]
        self.assertIn("only after the release job succeeded", step)
        self.assertRegex(step, r"(?i)failed.*still running.*`none`")
        self.assertIn("manual step", step)

    def test_rejected_push_names_the_branch_reset(self):
        step = self.SKILL.read_text(encoding="utf-8").split("## 7.")[1].split("\n## ")[0]
        self.assertIn("`git branch -f <default> origin/<default>`", step)
        self.assertRegex(step, r"(?i)safe")
        self.assertLess(step.index("git push -u origin release/vX.Y.Z"), step.index("git branch -f"))

    def test_protected_branch_opens_a_release_pr_and_never_merges(self):
        text = self.SKILL.read_text(encoding="utf-8")
        self.assertIn("release/vX.Y.Z", text)
        self.assertRegex(text, r"(?i)never merge")
        self.assertNotRegex(text, r"(gh pr merge|glab mr merge)")

    def test_waits_for_go_and_uses_the_notes_checklist(self):
        text = self.SKILL.read_text(encoding="utf-8")
        self.assertIn('"go"', text)
        self.assertIn("skills/manage/prepare-release/resources/notes-checklist.md", text)
        self.assertTrue((self.DIR / "resources" / "notes-checklist.md").is_file())

    def test_stub_and_registrations(self):
        stub = (ROOT / ".claude" / "commands" / "prepare-release.md").read_text(encoding="utf-8")
        self.assertIn("skills/manage/prepare-release/SKILL.md", stub)
        self.assertIn("$ARGUMENTS", stub)
        agents = (ROOT / "AGENTS.md").read_text(encoding="utf-8")
        self.assertIn("| skills/manage/prepare-release/SKILL.md |", agents)
        self.assertIn("/prepare-release", agents.split("## Versioning", 1)[1].split("\n## ", 1)[0])
        self.assertRegex((ROOT / "docs" / "MODEL_TIERS.md").read_text(encoding="utf-8"),
                         r"\| `prepare-release` \| FOCUSED \| TACTICAL \|")
        tier_map = (ROOT / "skills" / "configure" / "calibrate" / "resources" / "skill-tier-map.md").read_text(encoding="utf-8")
        row = next(ln for ln in tier_map.splitlines() if ln.startswith("| FOCUSED | TACTICAL |"))
        self.assertIn("`prepare-release`", row)

    @template_only
    def test_template_readme_lists_it(self):
        # Template-only: an onboarded project's README is its own.
        readme = (ROOT / "README.md").read_text(encoding="utf-8")
        self.assertIn("prepare-release", readme.split("## Skill workflow", 1)[1].split("\n## ", 1)[0])
        self.assertRegex(readme, r"`manage` \([^)]*prepare-release")

    def test_feature_toggle_gate_names_the_changelog_flag(self):
        gate = (ROOT / "docs" / "workflows" / "FEATURE.md").read_text(encoding="utf-8").split("4. **Feature toggle.**")[1]
        gate = gate.split("\n   5. ")[0]
        self.assertIn("flags:", gate)
        self.assertIn("version gate", gate)

if __name__ == "__main__":
    unittest.main()


class SyncYabTest(unittest.TestCase):
    DIR = ROOT / "skills" / "manage" / "sync-yab"
    SKILL = DIR / "SKILL.md"
    PROTOCOL = DIR / "resources" / "conflict-protocol.md"
    BASE = ROOT / "skills" / "shared" / "yab-base.md"

    def skill(self):
        return self.SKILL.read_text(encoding="utf-8")

    def test_frontmatter(self):
        head = self.skill().split("---")[1]
        for line in ["name: sync-yab", "effort: FOCUSED", "reasoning: ARCHITECTURAL", "needs_session_tools: true"]:
            self.assertIn(line, head)

    def test_named_helper_subcommands_exist(self):
        text = self.skill() + self.BASE.read_text(encoding="utf-8")
        named = set(re.findall(r"yab_sync\.py (?:--root \S+ )?(\w[\w-]*)", text))
        self.assertLessEqual({"tags", "infer-base", "merge", "mark"}, named)
        self.assertLessEqual(named, {"tags", "status", "infer-base", "merge", "diff", "mark"})

    def test_requires_a_clean_tree_before_merge(self):
        text = self.skill()
        self.assertRegex(text, r"(?i)working tree must be clean")
        self.assertLess(text.index("working tree must be clean"), text.index("yab_sync.py merge"))

    def test_runs_on_a_ticketless_sync_branch(self):
        text = self.skill()
        self.assertIn("chore/sync-yab-<tag>", text)
        self.assertRegex(text, r"(?i)no ticket.*no CHANGELOG")

    def test_stages_the_merge_before_apply(self):
        text = self.skill()
        self.assertLess(text.index("git add -A"), text.index("onboard.py apply"))

    def test_uses_the_python_311_interpreter_from_local_settings(self):
        self.assertRegex(self.skill(), r"(?s)CLAUDE\.local\.md.*3\.11\+")

    def test_reports_config_drift_and_asks_for_calibrate(self):
        text = self.skill()
        self.assertIn("config_drift", text)
        self.assertIn("/calibrate", text)

    def test_asks_one_conflict_at_a_time(self):
        self.assertRegex(self.skill() + self.PROTOCOL.read_text(encoding="utf-8"), r"(?i)one conflict at a time")

    def test_conflict_protocol_is_linked_and_covers_every_kind(self):
        self.assertIn("skills/manage/sync-yab/resources/conflict-protocol.md", self.skill())
        protocol = self.PROTOCOL.read_text(encoding="utf-8")
        for kind in ("overlap", "modified_deleted", "deleted_changed", "add_add", "binary"):
            self.assertIn("`%s`" % kind, protocol)

    def test_ai_resolve_is_limited_to_the_listed_paths(self):
        protocol = self.PROTOCOL.read_text(encoding="utf-8")
        self.assertIn("ai_resolve", protocol)
        self.assertRegex(protocol, r"(?i)every other conflict.*(ask|stops)")

    def test_marks_the_tag_only_after_the_merge_is_resolved(self):
        text = self.skill()
        self.assertLess(text.index("yab_sync.py merge"), text.index("yab_sync.py mark"))
        self.assertRegex(text, r"(?i)only after (every|all) conflict")

    def test_opens_a_pr_and_never_merges_it(self):
        text = self.skill()
        self.assertRegex(text, r"(?i)never merge")
        self.assertNotRegex(text, r"(gh pr merge|glab mr merge)")

    def test_never_touches_skill_router_toml(self):
        self.assertRegex(self.skill(), r"(?i)never (overwrite|edit)s? `skill_router\.toml`")

    def test_base_inference_is_shared_and_confirmed_by_the_user(self):
        self.assertIn("skills/shared/yab-base.md", self.skill())
        base = self.BASE.read_text(encoding="utf-8")
        self.assertIn("infer-base", base)
        self.assertRegex(base, r"(?i)confirm")
        self.assertIn("no_match", base)

    def test_stub_points_at_the_skill(self):
        stub = (ROOT / ".claude" / "commands" / "sync-yab.md").read_text(encoding="utf-8")
        self.assertIn("skills/manage/sync-yab/SKILL.md", stub)
        self.assertIn("$ARGUMENTS", stub)

    def test_registered_in_agents(self):
        self.assertIn("| skills/manage/sync-yab/SKILL.md |", (ROOT / "AGENTS.md").read_text(encoding="utf-8"))

    @template_only
    def test_registered_in_readme(self):
        readme = (ROOT / "README.md").read_text(encoding="utf-8")
        self.assertRegex(readme, r"`manage` \([^)]*sync-yab")

    def test_registered_in_model_tiers(self):
        self.assertRegex((ROOT / "docs" / "MODEL_TIERS.md").read_text(encoding="utf-8"),
                         r"\| `sync-yab` \| FOCUSED \| ARCHITECTURAL \|")

    def test_registered_in_the_calibrate_tier_map(self):
        tier_map = ROOT / "skills" / "configure" / "calibrate" / "resources" / "skill-tier-map.md"
        self.assertRegex(tier_map.read_text(encoding="utf-8"), r"FOCUSED \| ARCHITECTURAL \|[^\n]*`sync-yab`")


class CheckupSyncStatusTest(unittest.TestCase):
    CHECKUP = ROOT / "skills" / "manage" / "checkup"

    def light(self):
        return (self.CHECKUP / "resources" / "light-dimensions.md").read_text(encoding="utf-8")

    def test_light_tier_prints_the_status_line(self):
        self.assertIn("yab_sync.py status", self.light())

    def test_status_line_is_not_a_sixth_dimension(self):
        self.assertNotIn("## 6.", self.light())
        self.assertRegex(self.light(), r"(?i)status line.*not a dimension")

    def test_status_line_suggests_sync_yab_and_uses_the_311_interpreter(self):
        light = self.light()
        self.assertIn("/sync-yab", light)
        self.assertRegex(light, r"3\.11\+")

    def test_checkup_skill_mentions_the_status_line(self):
        self.assertIn("status line", (self.CHECKUP / "SKILL.md").read_text(encoding="utf-8"))


class ProposeYabTest(unittest.TestCase):
    DIR = ROOT / "skills" / "manage" / "propose-yab"
    SKILL = DIR / "SKILL.md"
    FORMAT = DIR / "resources" / "proposal-format.md"
    GENERALISE = DIR / "resources" / "generalise.md"

    def skill(self):
        return self.SKILL.read_text(encoding="utf-8")

    def test_frontmatter(self):
        head = self.skill().split("---")[1]
        for line in ["name: propose-yab", "effort: FOCUSED", "reasoning: ARCHITECTURAL", "needs_session_tools: true"]:
            self.assertIn(line, head)

    def test_named_helper_subcommands_exist(self):
        text = self.skill() + (ROOT / "skills" / "shared" / "yab-base.md").read_text(encoding="utf-8")
        named = set(re.findall(r"yab_sync\.py (?:--root \S+ )?(\w[\w-]*)", text))
        self.assertLessEqual({"infer-base", "diff"}, named)
        self.assertLessEqual(named, {"tags", "status", "infer-base", "merge", "diff", "mark"})

    def test_reuses_the_shared_base_inference(self):
        self.assertIn("skills/shared/yab-base.md", self.skill())

    def test_reads_the_base_from_the_marker_first(self):
        self.assertIn(".yab-synced", self.skill())

    def test_uses_the_python_311_interpreter_from_local_settings(self):
        self.assertRegex(self.skill(), r"(?s)CLAUDE\.local\.md.*3\.11\+")

    def test_stops_in_the_yab_template_itself(self):
        self.assertRegex(self.skill(), r"(?s)\.yab-template.*stop")

    def test_files_proposals_in_the_configured_repo(self):
        self.assertIn("[sync].proposal_repo", self.skill())

    def test_validates_the_proposal_repo_slug_before_anything_else(self):
        text = self.skill()
        self.assertRegex(text, r"(?i)not an? `owner/repo`.*stop|stop.*not an? `owner/repo`")
        self.assertLess(text.index("owner/repo"), text.index("yab_sync.py diff"))

    def test_proposals_are_issues_never_pull_requests(self):
        text = self.skill()
        self.assertIn("gh issue create", text)
        self.assertNotIn("gh pr create", text)
        self.assertRegex(text, r"(?i)never (?:open )?a pull request")

    def test_nothing_is_sent_before_the_user_approves(self):
        text = self.skill()
        self.assertRegex(text, r"(?i)nothing is sent until the user approves")
        self.assertLess(text.lower().index("nothing is sent until the user approves"), text.index("gh issue create"))

    def test_groups_related_changes_into_one_issue_with_a_checklist(self):
        self.assertRegex(self.skill() + self.FORMAT.read_text(encoding="utf-8"), r"(?is)related.*one issue.*checklist")

    def test_strips_project_details_using_the_helper_flags(self):
        self.assertIn("project_values", self.skill())

    def test_generalise_resource_is_linked_and_names_what_to_strip(self):
        self.assertIn("resources/generalise.md", self.skill())
        text = self.GENERALISE.read_text(encoding="utf-8")
        for word in ["ticket", "name", "command"]:
            self.assertRegex(text, r"(?i)\b" + word)

    def test_format_resource_is_linked_and_describes_the_issue_body(self):
        self.assertIn("resources/proposal-format.md", self.skill())
        self.assertRegex(self.FORMAT.read_text(encoding="utf-8"), r"(?i)checklist")

    def test_back_link_to_the_project_only_with_the_users_consent(self):
        self.assertRegex(self.FORMAT.read_text(encoding="utf-8"), r"(?i)back-link.*only.*user")

    def test_never_edits_project_files(self):
        self.assertRegex(self.skill(), r"(?i)never (?:edit|modif)\w* (?:any )?project files")

    def test_does_not_write_the_marker(self):
        self.assertNotIn("yab_sync.py mark", self.skill())

    def test_stub_points_at_the_skill(self):
        stub = (ROOT / ".claude" / "commands" / "propose-yab.md").read_text(encoding="utf-8")
        self.assertIn("skills/manage/propose-yab/SKILL.md", stub)
        self.assertIn("$ARGUMENTS", stub)

    def test_registered_in_agents(self):
        self.assertIn("| skills/manage/propose-yab/SKILL.md |", (ROOT / "AGENTS.md").read_text(encoding="utf-8"))

    @template_only
    def test_registered_in_readme(self):
        self.assertRegex((ROOT / "README.md").read_text(encoding="utf-8"), r"`manage` \([^)]*propose-yab")

    def test_registered_in_model_tiers(self):
        self.assertRegex((ROOT / "docs" / "MODEL_TIERS.md").read_text(encoding="utf-8"),
                         r"\| `propose-yab` \| FOCUSED \| ARCHITECTURAL \|")

    def test_registered_in_the_calibrate_tier_map(self):
        tier_map = ROOT / "skills" / "configure" / "calibrate" / "resources" / "skill-tier-map.md"
        self.assertRegex(tier_map.read_text(encoding="utf-8"), r"FOCUSED \| ARCHITECTURAL \|[^\n]*`propose-yab`")


class DebriefProposeHintTest(unittest.TestCase):
    DEBRIEF = ROOT / "skills" / "manage" / "debrief" / "SKILL.md"

    def step8(self):
        text = self.DEBRIEF.read_text(encoding="utf-8")
        return text[text.index("### 8. Report back"):text.index("## Constraints")]

    def test_step_8_prints_the_propose_yab_hint(self):
        self.assertIn("/propose-yab", self.step8())

    def test_step_8_prints_the_opt_out_line(self):
        self.assertIn("Tell me if you do not want to see this hint again", self.step8())

    def test_hint_never_asks_a_question_or_blocks(self):
        self.assertRegex(self.step8(), r"(?i)never asks a question and never blocks")

    def test_hint_only_after_a_workflow_or_skill_change_was_applied(self):
        self.assertRegex(self.step8(), r"(?i)only when step 5 applied")

    def test_hint_skips_never_sync_files(self):
        self.assertRegex(self.step8(), r"(?i)never-sync")

    def test_hint_skips_the_yab_template_itself(self):
        self.assertIn(".yab-template", self.step8())

    def test_hint_respects_hints_false(self):
        self.assertIn("[sync].hints", self.step8())

    def test_only_an_explicit_request_turns_the_hint_off(self):
        self.assertRegex(self.step8(), r"(?is)explicit.*hints = false")


class DebriefShowsNotesTest(unittest.TestCase):
    def test_notes_are_shown_before_the_opening_question(self):
        text = (ROOT / "skills" / "manage" / "debrief" / "SKILL.md").read_text(encoding="utf-8")
        step2 = text[text.index("### 2. Open the dialog"):text.index("### 3.")]
        self.assertIn("docs/knowledge/notes/", step2)
        self.assertLess(step2.index("docs/knowledge/notes/"), step2.index("Ask one open question"))
