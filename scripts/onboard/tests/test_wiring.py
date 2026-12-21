"""Cutover wiring (HAB-278 WU7): the committed hook settings and the .yab-template sentinel.

Readers of .claude/settings.json: Claude Code (hooks), this file. Readers of .yab-template: onboard._template_mode
(check, apply, mark), test_skill.make_clone (writes its own), this file.

State table (what must hold for the committed files):
    settings.json   | events SessionStart/UserPromptExpansion/PreToolUse each present exactly once
                    | command = "${CLAUDE_PROJECT_DIR}/scripts/onboard/gate.sh <Event>" (event == its own row)
                    | timeout >= 4 and > gate.sh watchdog default; gate.sh tracked executable
    .yab-template   | parses to YAB_REPO; with origin YAB -> template mode, with another origin -> not
"""

import json
import re
import subprocess
import tempfile
import unittest
from pathlib import Path

from scripts.onboard import onboard
from scripts.onboard.tests import YAB_REPOSITORY, template_only, template_state_expected
from scripts.onboard.tests.test_onboard import YAB_SENTINEL

ROOT = Path(__file__).resolve().parents[3]
SETTINGS = ROOT / ".claude" / "settings.json"
EVENTS = ("SessionStart", "UserPromptExpansion", "PreToolUse")
COMMAND_RE = re.compile(r'^"\$\{CLAUDE_PROJECT_DIR\}/scripts/onboard/gate\.sh" (\w+)$')


def gate_rows():
    hooks = json.loads(SETTINGS.read_text(encoding="utf-8"))["hooks"]
    rows = []
    for event, groups in hooks.items():
        for group in groups:
            for hook in group["hooks"]:
                rows.append((event, group, hook))
    return rows


class SettingsWiringTests(unittest.TestCase):
    def test_all_three_events_wired_once(self):
        self.assertEqual(sorted(EVENTS), sorted(e for e, _, _ in gate_rows()))

    def test_each_row_passes_its_own_event_to_gate_sh(self):
        for event, _, hook in gate_rows():
            self.assertEqual("command", hook["type"])
            m = COMMAND_RE.match(hook["command"])
            self.assertIsNotNone(m, hook["command"])
            self.assertEqual(event, m.group(1))

    def test_timeout_above_watchdog(self):
        sh = (ROOT / "scripts/onboard/gate.sh").read_text(encoding="utf-8")
        deadline = float(re.search(r'YAB_GATE_DEADLINE:-(\d+(?:\.\d+)?)', sh).group(1))
        for event, _, hook in gate_rows():
            self.assertGreaterEqual(hook["timeout"], 4, event)
            self.assertGreater(hook["timeout"], deadline, event)

    def test_session_start_only_on_startup_and_others_unfiltered(self):
        for event, group, _ in gate_rows():
            if event == "SessionStart":
                self.assertEqual("startup", group.get("matcher"))
            else:
                self.assertIn(group.get("matcher", ""), ("", "*"), event)

    def test_gate_sh_is_tracked_executable(self):
        out = subprocess.run(["git", "-C", str(ROOT), "ls-files", "-s", "scripts/onboard/gate.sh"],
                             capture_output=True, text=True, check=True).stdout
        self.assertTrue(out.startswith("100755"), out)

    def test_settings_json_tracked_and_local_ignored(self):
        def ignored(p):
            return subprocess.run(["git", "-C", str(ROOT), "check-ignore", "-q", p]).returncode == 0
        self.assertFalse(ignored(".claude/settings.json"))
        self.assertTrue(ignored(".claude/settings.local.json"))


class CiRunnerTests(unittest.TestCase):
    """A floating `-latest` runner moves under us: ubuntu-latest became 26.04, which has no Python 3.9 (YD-10 WU1b)."""

    def test_every_job_runs_on_a_pinned_runner(self):
        workflows = sorted((ROOT / ".github" / "workflows").glob("*.yml"))
        self.assertTrue(workflows)
        for path in workflows:
            runners = re.findall(r"^\s*runs-on:\s*(\S+)", path.read_text(encoding="utf-8"), re.M)
            self.assertTrue(runners, path.name)
            for runner in runners:
                with self.subTest(path.name, runner=runner):
                    self.assertFalse(runner.endswith("-latest"), "%s: pin %s to a versioned image" % (path.name, runner))


DISCOVER_RE = re.compile(r"unittest discover\b[^\n]*?\s-s\s+(\S+)")


def discovery_starts(workflow_text):
    """The `-s <dir>` start directories of every `unittest discover` call in a workflow."""
    return [Path(start) for start in DISCOVER_RE.findall(workflow_text)]


def find_test_folders(scripts_dir):
    """Every folder under scripts_dir holding a test_*.py, relative to scripts_dir's parent."""
    root = scripts_dir.parent
    return sorted({path.parent.relative_to(root) for path in scripts_dir.rglob("test_*.py")})


def uncovered(folders, starts):
    """Test folders that no discovery start directory equals or contains."""
    return [f for f in folders if not any(f == s or s in f.parents for s in starts)]


def unpackaged(folders, starts, root):
    """Covered test folders that discovery would skip: a folder from its start directory down lacks __init__.py."""
    skipped = []
    for folder in folders:
        for start in starts:
            if folder == start or start in folder.parents:
                chain = [start] + [p for p in reversed(folder.parents) if start in p.parents] + ([folder] if folder != start else [])
                if any(not (root / d / "__init__.py").exists() for d in chain):
                    skipped.append(folder)
                break
    return skipped


class CiCoverageHelperTests(unittest.TestCase):
    def test_start_directories_are_read_from_discover_calls(self):
        text = "run: python -W error -m unittest discover -s scripts/a/tests -t .\nrun: python3 -m unittest discover -t . -s scripts/b -v"
        self.assertEqual([Path("scripts/a/tests"), Path("scripts/b")], discovery_starts(text))

    def test_other_dash_s_flags_are_ignored(self):
        self.assertEqual([], discovery_starts("run: pip install -s foo"))

    def test_folder_equal_to_a_start_is_covered(self):
        self.assertEqual([], uncovered([Path("scripts/a/tests")], [Path("scripts/a/tests")]))

    def test_folder_below_a_start_is_covered(self):
        self.assertEqual([], uncovered([Path("scripts/a/core/tests")], [Path("scripts/a")]))

    def test_folder_beside_a_start_is_uncovered(self):
        self.assertEqual([Path("scripts/a/core/tests")], uncovered([Path("scripts/a/core/tests")], [Path("scripts/a/tests")]))

    def test_folder_with_no_start_is_uncovered(self):
        self.assertEqual([Path("scripts/notes/tests")], uncovered([Path("scripts/notes/tests")], []))

    def test_folders_are_found_by_their_test_files(self):
        with tempfile.TemporaryDirectory() as tmp:
            scripts = Path(tmp) / "scripts"
            (scripts / "a" / "tests").mkdir(parents=True)
            (scripts / "a" / "tests" / "test_x.py").write_text("")
            (scripts / "a" / "helper.py").write_text("")
            self.assertEqual([Path("scripts/a/tests")], find_test_folders(scripts))

    def _tree(self, tmp, packages):
        for rel in packages:
            (Path(tmp) / rel).mkdir(parents=True, exist_ok=True)
            (Path(tmp) / rel / "__init__.py").write_text("")

    def test_folder_with_a_full_package_chain_is_discovered(self):
        with tempfile.TemporaryDirectory() as tmp:
            self._tree(tmp, ["scripts/x", "scripts/x/sub", "scripts/x/sub/tests"])
            self.assertEqual([], unpackaged([Path("scripts/x/sub/tests")], [Path("scripts/x")], Path(tmp)))

    def test_folder_below_a_folder_without_init_is_skipped_by_discovery(self):
        with tempfile.TemporaryDirectory() as tmp:
            self._tree(tmp, ["scripts/x", "scripts/x/sub/tests"])
            self.assertEqual([Path("scripts/x/sub/tests")], unpackaged([Path("scripts/x/sub/tests")], [Path("scripts/x")], Path(tmp)))

    def test_start_folder_without_init_is_skipped_by_discovery(self):
        with tempfile.TemporaryDirectory() as tmp:
            (Path(tmp) / "scripts/x/tests").mkdir(parents=True)
            self.assertEqual([Path("scripts/x/tests")], unpackaged([Path("scripts/x/tests")], [Path("scripts/x/tests")], Path(tmp)))

    def test_uncovered_folder_is_not_reported_as_unpackaged(self):
        self.assertEqual([], unpackaged([Path("scripts/y/tests")], [Path("scripts/x")], Path("/nonexistent")))


class CiCoverageTests(unittest.TestCase):
    """Every test folder under scripts/ is run by tests.yml (YD-17; yab-promo found 116 tests CI never ran)."""

    def test_every_test_folder_is_under_a_discovery_start(self):
        starts = discovery_starts((ROOT / ".github" / "workflows" / "tests.yml").read_text(encoding="utf-8"))
        self.assertTrue(starts)
        self.assertEqual([], uncovered(find_test_folders(ROOT / "scripts"), starts))

    def test_every_covered_test_folder_is_a_package_chain_discovery_can_enter(self):
        starts = discovery_starts((ROOT / ".github" / "workflows" / "tests.yml").read_text(encoding="utf-8"))
        self.assertEqual([], unpackaged(find_test_folders(ROOT / "scripts"), starts, ROOT))


COMPLEXITY_RE = re.compile(r"scripts/complexity/check\.py[ \t]+([^\n]+)")


def complexity_paths(workflow_text):
    """The paths the workflow hands to the complexity check, as `scripts/<package>` strings."""
    match = COMPLEXITY_RE.search(workflow_text)
    return match.group(1).split() if match else []


def unchecked_packages(scripts_dir, paths):
    """Packages under scripts/ with Python code that the complexity check is not given."""
    packages = {p.parent.relative_to(scripts_dir.parent).as_posix() for p in scripts_dir.glob("*/*.py")}
    return sorted(packages - set(paths))


class ComplexityCoverageHelperTests(unittest.TestCase):
    def test_paths_are_read_from_the_check_command(self):
        text = "run: python scripts/complexity/check.py scripts/a scripts/b\n  - next: step"
        self.assertEqual(["scripts/a", "scripts/b"], complexity_paths(text))

    def test_no_check_command_gives_no_paths(self):
        self.assertEqual([], complexity_paths("run: python -m unittest"))

    def test_package_missing_from_the_paths_is_reported(self):
        with tempfile.TemporaryDirectory() as tmp:
            scripts = Path(tmp) / "scripts"
            (scripts / "a").mkdir(parents=True)
            (scripts / "a" / "mod.py").write_text("", encoding="utf-8")
            self.assertEqual(["scripts/a"], unchecked_packages(scripts, []))

    def test_package_in_the_paths_is_not_reported(self):
        with tempfile.TemporaryDirectory() as tmp:
            scripts = Path(tmp) / "scripts"
            (scripts / "a").mkdir(parents=True)
            (scripts / "a" / "mod.py").write_text("", encoding="utf-8")
            self.assertEqual([], unchecked_packages(scripts, ["scripts/a"]))

    def test_folder_without_python_files_is_ignored(self):
        with tempfile.TemporaryDirectory() as tmp:
            scripts = Path(tmp) / "scripts"
            (scripts / "docs").mkdir(parents=True)
            (scripts / "docs" / "note.md").write_text("", encoding="utf-8")
            self.assertEqual([], unchecked_packages(scripts, []))


class ComplexityCoverageTests(unittest.TestCase):
    """Every template package under scripts/ is given to the complexity check (YD-70)."""

    @template_only  # an onboarded project's own scripts/ folders are not the template's to list
    def test_every_script_package_is_checked_by_ci(self):
        text = (ROOT / ".github" / "workflows" / "tests.yml").read_text(encoding="utf-8")
        paths = complexity_paths(text)
        self.assertTrue(paths)
        self.assertEqual([], unchecked_packages(ROOT / "scripts", paths))


class SentinelTests(unittest.TestCase):
    @template_only
    def test_committed_sentinel_names_yab(self):
        text = (ROOT / ".yab-template").read_text(encoding="utf-8")
        fields = dict(ln.split("=", 1) for ln in text.splitlines() if "=" in ln)
        self.assertEqual(onboard.YAB_REPO, fields["repo"].strip())

    def _mode(self, origin):
        with tempfile.TemporaryDirectory() as tmp:
            subprocess.run(["git", "-C", tmp, "init", "-q"], check=True)
            subprocess.run(["git", "-C", tmp, "remote", "add", "origin", origin], check=True)
            (Path(tmp) / ".yab-template").write_text(YAB_SENTINEL, encoding="utf-8")
            return onboard._template_mode(Path(tmp), [])

    def test_template_mode_only_with_yab_origin(self):
        self.assertTrue(self._mode("https://github.com/%s.git" % onboard.YAB_REPO))
        self.assertFalse(self._mode("https://github.com/someone/else.git"))


class TemplateGuardTests(unittest.TestCase):
    def _expected(self, sentinel, env):
        with tempfile.TemporaryDirectory() as tmp:
            if sentinel:
                (Path(tmp) / ".yab-template").write_text(YAB_SENTINEL, encoding="utf-8")
            return template_state_expected(Path(tmp), env)

    def test_sentinel_present_runs_template_tests(self):
        self.assertTrue(self._expected(True, {}))

    def test_onboarded_repo_outside_yab_ci_skips(self):
        self.assertFalse(self._expected(False, {}))
        self.assertFalse(self._expected(False, {"GITHUB_REPOSITORY": "someone/else"}))

    def test_missing_sentinel_in_yab_ci_does_not_skip(self):
        self.assertTrue(self._expected(False, {"GITHUB_REPOSITORY": YAB_REPOSITORY}))


if __name__ == "__main__":
    unittest.main()
