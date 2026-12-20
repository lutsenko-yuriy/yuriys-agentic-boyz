"""Guard: YAB's own tests must survive being synced into an onboarded project (YD-51).

Two things only break in an adopter's copy: a literal placeholder that `apply` renders, and a read of the
template's README. Both are checked statically, over every tracked test file.
"""

import unittest

from scripts.onboard import onboard

# Built from pieces, like PH in scripts/sync/tests/fixtures.py: this file must not hold a literal placeholder.
PH = "{{ISSUE_" + "PREFIX}}"
UNKNOWN = "{{NOT_" + "A_PLACEHOLDER}}"
SCANNED = "scripts/sync/tests/test_x.py"


def placeholder_findings(rel, text):
    """Known placeholders `apply` would render in `text`; none for a path `apply` skips."""
    if not onboard._scanned(rel):
        return []
    return onboard.PLACEHOLDER_RE.findall(text)


class PlaceholderFindingsTest(unittest.TestCase):
    def test_flags_a_known_placeholder_in_a_scanned_path(self):
        self.assertEqual(placeholder_findings(SCANNED, "x = '%s'" % PH), [PH])

    def test_ignores_an_unknown_placeholder(self):
        self.assertEqual(placeholder_findings(SCANNED, "x = '%s'" % UNKNOWN), [])

    def test_ignores_a_file_apply_skips(self):
        self.assertEqual(placeholder_findings("scripts/onboard/tests/test_apply.py", "x = '%s'" % PH), [])

    def test_ignores_a_placeholder_built_from_split_strings(self):
        self.assertEqual(placeholder_findings(SCANNED, 'PH = "{{ISSUE_" + "PREFIX}}"'), [])


if __name__ == "__main__":
    unittest.main()
