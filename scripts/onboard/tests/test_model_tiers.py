"""The skill capability map in docs/MODEL_TIERS.md must list every shipped skill with its declared tier (YD-50)."""

import re
import unittest

from scripts.onboard.tests import ROOT, template_only

MAP_ROW = re.compile(r"^\| `([\w-]+)` \| (\w+) \| (\w+) \|", re.M)


def declared_tiers():
    """{skill name: (effort, reasoning)} from each shipped skill's frontmatter."""
    out = {}
    for path in sorted(ROOT.glob("skills/*/*/SKILL.md")):
        head = path.read_text(encoding="utf-8").split("---", 2)[1]
        out[path.parent.name] = (
            re.search(r"^effort: (\w+)$", head, re.M).group(1),
            re.search(r"^reasoning: (\w+)$", head, re.M).group(1),
        )
    return out


def mapped_tiers():
    text = (ROOT / "docs" / "MODEL_TIERS.md").read_text(encoding="utf-8")
    capability_map = text.split("## Skill capability map", 1)[1].split("\n## ", 1)[0]
    return {name: (effort, reasoning) for name, effort, reasoning in MAP_ROW.findall(capability_map)}


# Template-only: an adopter may ship skills of its own, which /calibrate adds to its table.
@template_only
class ModelTiersMapTest(unittest.TestCase):
    def test_every_shipped_skill_has_a_row(self):
        self.assertEqual(sorted(set(declared_tiers()) - set(mapped_tiers())), [])

    def test_no_row_names_a_skill_that_is_gone(self):
        self.assertEqual(sorted(set(mapped_tiers()) - set(declared_tiers())), [])

    def test_every_row_matches_the_skills_declared_tier(self):
        declared, mapped = declared_tiers(), mapped_tiers()
        self.assertEqual({n: mapped[n] for n in mapped if n in declared and mapped[n] != declared[n]}, {})


if __name__ == "__main__":
    unittest.main()
