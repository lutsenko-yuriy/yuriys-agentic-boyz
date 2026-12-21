import contextlib
import io
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from complexity import check


def metrics(source):
    return {m.name: m for m in check.function_metrics(source)}


class FunctionMetricsTests(unittest.TestCase):
    def test_line_count_is_the_span_of_the_definition(self):
        m = metrics("def f():\n    a = 1\n    return a\n")["f"]
        self.assertEqual(3, m.lines)

    def test_straight_line_function_has_no_branches(self):
        self.assertEqual(0, metrics("def f():\n    return 1\n")["f"].branches)

    def test_if_counts_as_a_branch(self):
        self.assertEqual(1, metrics("def f(x):\n    if x:\n        return 1\n")["f"].branches)

    def test_elif_counts_as_a_branch(self):
        src = "def f(x):\n    if x == 1:\n        pass\n    elif x == 2:\n        pass\n"
        self.assertEqual(2, metrics(src)["f"].branches)

    def test_loops_count_as_branches(self):
        src = "def f(xs):\n    for x in xs:\n        pass\n    while xs:\n        pass\n"
        self.assertEqual(2, metrics(src)["f"].branches)

    def test_try_and_each_except_count_as_branches(self):
        src = "def f():\n    try:\n        pass\n    except A:\n        pass\n    except B:\n        pass\n"
        self.assertEqual(3, metrics(src)["f"].branches)

    def test_boolean_operator_counts_once_however_many_operands(self):
        self.assertEqual(1, metrics("def f(a, b, c):\n    return a and b and c\n")["f"].branches)

    def test_conditional_expression_counts_as_a_branch(self):
        self.assertEqual(1, metrics("def f(a):\n    return 1 if a else 2\n")["f"].branches)

    def test_comprehension_counts_as_a_branch(self):
        self.assertEqual(1, metrics("def f(xs):\n    return [x for x in xs]\n")["f"].branches)

    def test_methods_are_reported_by_name(self):
        self.assertIn("m", metrics("class C:\n    def m(self):\n        pass\n"))

    def test_nested_function_branches_count_toward_the_outer_function(self):
        src = "def outer():\n    def inner(x):\n        if x:\n            pass\n"
        self.assertEqual(1, metrics(src)["outer"].branches)

    def test_async_function_is_measured(self):
        self.assertIn("f", metrics("async def f():\n    pass\n"))


class ViolationTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)

    def write(self, rel, source):
        path = self.root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(source, encoding="utf-8")

    @staticmethod
    def long_function(lines):
        return "def big():\n" + "    pass\n" * (lines - 1)

    @staticmethod
    def branchy_function(branches):
        return "def busy(x):\n" + "    if x:\n        pass\n" * branches

    def test_function_at_the_line_limit_passes(self):
        self.write("pkg/a.py", self.long_function(60))
        self.assertEqual([], check.violations([self.root / "pkg"], 60, 30))

    def test_function_over_the_line_limit_is_reported(self):
        self.write("pkg/a.py", self.long_function(61))
        self.assertEqual(["big"], [v.name for v in check.violations([self.root / "pkg"], 60, 30)])

    def test_function_at_the_branch_limit_passes(self):
        self.write("pkg/a.py", self.branchy_function(30))
        self.assertEqual([], check.violations([self.root / "pkg"], 1000, 30))

    def test_function_over_the_branch_limit_is_reported(self):
        self.write("pkg/a.py", self.branchy_function(31))
        self.assertEqual(["busy"], [v.name for v in check.violations([self.root / "pkg"], 1000, 30)])

    def test_files_in_subfolders_are_checked(self):
        self.write("pkg/sub/deep/a.py", self.long_function(61))
        self.assertEqual(1, len(check.violations([self.root / "pkg"], 60, 30)))

    def test_test_folders_are_skipped(self):
        self.write("pkg/tests/test_a.py", self.long_function(61))
        self.assertEqual([], check.violations([self.root / "pkg"], 60, 30))

    def test_a_single_file_can_be_checked(self):
        self.write("a.py", self.long_function(61))
        self.assertEqual(1, len(check.violations([self.root / "a.py"], 60, 30)))

    def test_violation_names_file_and_line(self):
        self.write("pkg/a.py", "x = 1\n" + self.long_function(61))
        v = check.violations([self.root / "pkg"], 60, 30)[0]
        self.assertEqual((self.root / "pkg" / "a.py", 2), (v.path, v.lineno))

    def test_function_over_both_limits_is_reported_once(self):
        self.write("pkg/a.py", "def both(x):\n" + "    if x:\n        pass\n" * 31)
        self.assertEqual(1, len(check.violations([self.root / "pkg"], 60, 30)))

    def test_unparseable_file_is_a_violation_not_a_crash(self):
        self.write("pkg/a.py", "def broken(:\n")
        self.assertEqual(["<syntax error>"], [v.name for v in check.violations([self.root / "pkg"], 60, 30)])


class UnreadableFileTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.path = Path(self._tmp.name) / "a.py"

    def test_file_that_is_not_utf8_is_reported_not_a_crash(self):
        self.path.write_bytes(b"x = '\xff\xfe'\n")
        self.assertEqual(["<not utf-8>"], [v.name for v in check.violations([self.path], 60, 30)])

    def test_value_error_from_the_parser_is_reported_not_a_crash(self):
        # Python before 3.12 raises ValueError, not SyntaxError, for source with a null byte.
        self.path.write_text("x = 1\n", encoding="utf-8")
        with mock.patch.object(check, "function_metrics", side_effect=ValueError("null bytes")):
            self.assertEqual(["<syntax error>"], [v.name for v in check.violations([self.path], 60, 30)])

    def test_other_files_are_still_checked_after_an_unreadable_one(self):
        self.path.write_bytes(b"\xff")
        (self.path.parent / "b.py").write_text("def big():\n" + "    pass\n" * 70, encoding="utf-8")
        self.assertEqual({"<not utf-8>", "big"}, {v.name for v in check.violations([self.path.parent], 60, 30)})


class MainTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)

    def run_main(self, source, *extra):
        (self.root / "a.py").write_text(source, encoding="utf-8")
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = check.main([str(self.root), *extra])
        return code, out.getvalue()

    def test_clean_tree_exits_zero(self):
        self.assertEqual(0, self.run_main("def f():\n    pass\n")[0])

    def test_oversized_function_exits_one(self):
        self.assertEqual(1, self.run_main("def f():\n" + "    pass\n" * 70)[0])

    def test_report_names_the_function(self):
        self.assertIn("f", self.run_main("def f():\n" + "    pass\n" * 70)[1])

    def test_limits_can_be_overridden(self):
        self.assertEqual(1, self.run_main("def f():\n" + "    pass\n" * 10, "--max-lines", "5")[0])

    def test_missing_path_exits_two(self):
        with contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(2, check.main([str(self.root / "nope")]))


if __name__ == "__main__":
    unittest.main()
