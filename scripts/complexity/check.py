#!/usr/bin/env python3
"""check.py — fail when a function in the given Python files or folders is too big.

A function is too big when it spans more than --max-lines lines or contains more than
--max-branches branches (if/elif, for, while, try, each except, each boolean operator,
conditional expression, comprehension). Folders named `tests` are skipped. A nested
function counts toward the function around it.

Usage:
    python3 scripts/complexity/check.py [--max-lines N] [--max-branches N] <path>...

Exit status: 0 all within limits, 1 a function is too big, 2 a path is missing.
"""

from __future__ import annotations

import argparse
import ast
import sys
from pathlib import Path
from typing import List, NamedTuple, Optional, Sequence

MAX_LINES = 60
MAX_BRANCHES = 30

_BRANCH_NODES = (ast.If, ast.For, ast.While, ast.Try, ast.ExceptHandler, ast.BoolOp, ast.IfExp, ast.comprehension)
_FUNCTION_NODES = (ast.FunctionDef, ast.AsyncFunctionDef)
SYNTAX_ERROR = "<syntax error>"
NOT_UTF8 = "<not utf-8>"


class Metrics(NamedTuple):
    name: str
    lineno: int
    lines: int
    branches: int


class Violation(NamedTuple):
    path: Path
    name: str
    lineno: int
    lines: int
    branches: int


def function_metrics(source: str) -> List[Metrics]:
    """Size and branch count of every function and method in `source`; raises SyntaxError."""
    found = []
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, _FUNCTION_NODES):
            branches = sum(isinstance(n, _BRANCH_NODES) for n in ast.walk(node))
            found.append(Metrics(node.name, node.lineno, node.end_lineno - node.lineno + 1, branches))
    return found


def _python_files(path: Path) -> List[Path]:
    if path.is_file():
        return [path]
    return sorted(p for p in path.rglob("*.py") if "tests" not in p.relative_to(path).parts[:-1])


def violations(paths: Sequence[Path], max_lines: int = MAX_LINES, max_branches: int = MAX_BRANCHES) -> List[Violation]:
    found: List[Violation] = []
    for root in paths:
        for path in _python_files(root):
            try:
                metrics = function_metrics(path.read_text(encoding="utf-8"))
            except UnicodeDecodeError:
                found.append(Violation(path, NOT_UTF8, 1, 0, 0))
                continue
            except (SyntaxError, ValueError) as e:  # before 3.12 a null byte raises ValueError
                found.append(Violation(path, SYNTAX_ERROR, getattr(e, "lineno", None) or 1, 0, 0))
                continue
            found.extend(Violation(path, m.name, m.lineno, m.lines, m.branches)
                         for m in metrics if m.lines > max_lines or m.branches > max_branches)
    return found


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("paths", nargs="+", type=Path)
    parser.add_argument("--max-lines", type=int, default=MAX_LINES)
    parser.add_argument("--max-branches", type=int, default=MAX_BRANCHES)
    args = parser.parse_args(argv)
    missing = [p for p in args.paths if not p.exists()]
    if missing:
        print("not found: %s" % ", ".join(str(p) for p in missing), file=sys.stderr)
        return 2
    found = violations(args.paths, args.max_lines, args.max_branches)
    for v in found:
        print("%s:%d %s: %d lines (max %d), %d branches (max %d)"
              % (v.path, v.lineno, v.name, v.lines, args.max_lines, v.branches, args.max_branches))
    return 1 if found else 0


if __name__ == "__main__":
    sys.exit(main())
