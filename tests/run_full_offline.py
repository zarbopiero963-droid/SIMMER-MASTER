"""Discover every offline suite, including non-package historical directories.

The standard top-level discovery skips namespace directories on Python 3.12.
Some top-level wrappers import the same historical test classes; run each
physical test method exactly once rather than relying on wrapper coverage.
"""
from collections import Counter
import inspect
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parent
EXPLICIT = ("fast", "hard", "audit", "postgres")


def _leaves(suite):
    if isinstance(suite, unittest.TestSuite):
        for item in suite:
            yield from _leaves(item)
    else:
        yield suite


def collect():
    selected = {}
    counts = Counter()
    duplicate = 0
    for directory in (ROOT, *(ROOT / name for name in EXPLICIT)):
        loader = unittest.TestLoader()
        suite = loader.discover(str(directory), pattern="*test*.py",
                                top_level_dir=str(directory))
        for test in _leaves(suite):
            cls = type(test)
            # Discovery failures must remain failures, even if a different
            # discovery path also produced a class with the same test name.
            if isinstance(test, unittest.loader._FailedTest):
                key = ("discovery_failure", str(directory), test.id())
                label = "discovery_failure"
            else:
                origin = Path(inspect.getfile(cls)).resolve()
                key = (str(origin), cls.__qualname__, test.id().rsplit(".", 1)[-1])
                rel = origin.relative_to(ROOT)
                label = rel.parts[0] if len(rel.parts) > 1 else "top-level"
            if key in selected:
                duplicate += 1
                continue
            selected[key] = test
            counts[label] += 1
    # Guard against a missing/renamed suite silently reducing coverage.
    if not all(counts[name] for name in EXPLICIT):
        raise RuntimeError("Missing explicit offline test suite")
    return unittest.TestSuite(selected.values()), dict(counts), duplicate


def main():
    suite, counts, duplicate = collect()
    print(f"Offline unique test cases: {suite.countTestCases()}, by source: {counts}; "
          f"duplicate imports suppressed: {duplicate}", flush=True)
    if sys.argv[1:] == ["--list"]:
        return 0
    if sys.argv[1:]:
        raise SystemExit("Use no arguments or --list")
    return int(not unittest.TextTestRunner().run(suite).wasSuccessful())


if __name__ == "__main__":
    raise SystemExit(main())
