"""Repo guards: role separation enforced by commit rules (DECISIONS D41).

One developer writes tests, code and detectors, so separation comes from isolated agent contexts plus these checks. They look at git, not
at the physics:

1. The last commit never touches both `engine/ushma/` and `engine/tests/` (tests and implementation are committed separately).
2. `reference/golden.py` equals its committed version.
3. No golden value in `engine/tests/test_golden.py` changed in the last commit.

Each guard is a function of a repo path, so the self-tests at the bottom prove it fires on a throwaway repo. Limits: the guards see only the
last commit and the working tree; a golden.py edit that was committed on purpose is not caught here (reviewer and the agent rules cover it).
"""
import ast
import shutil
import subprocess
from collections import Counter
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
SRC_PREFIX = "engine/ushma/"
TEST_PREFIX = "engine/tests/"
GOLDEN_REFERENCE = "reference/golden.py"
GOLDEN_TESTS = "engine/tests/test_golden.py"

pytestmark = pytest.mark.skipif(shutil.which("git") is None, reason="git is not installed")


def _git(repo: Path, *args: str) -> subprocess.CompletedProcess:
    return subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True, encoding="utf-8")


def has_previous_commit(repo: Path) -> bool:
    """True when HEAD has a parent, so 'the last commit' is a diff against something."""
    return _git(repo, "rev-parse", "--verify", "--quiet", "HEAD~1^{commit}").returncode == 0


def files_in_last_commit(repo: Path) -> list[str]:
    """Paths changed by HEAD relative to its first parent (forward slashes)."""
    out = _git(repo, "diff", "--name-only", "HEAD~1", "HEAD").stdout
    return [line.strip() for line in out.splitlines() if line.strip()]


def touches_source_and_tests(files: list[str]) -> bool:
    return any(f.startswith(SRC_PREFIX) for f in files) and any(f.startswith(TEST_PREFIX) for f in files)


def golden_reference_differs(repo: Path) -> bool | None:
    """True when reference/golden.py differs from HEAD (staged or not); None when it is not tracked."""
    if _git(repo, "ls-files", "--error-unmatch", GOLDEN_REFERENCE).returncode != 0:
        return None
    return _git(repo, "diff", "--quiet", "HEAD", "--", GOLDEN_REFERENCE).returncode != 0


def numeric_literals(source: str) -> Counter:
    """Every int/float literal in the source (negatives as negatives, bools excluded), as a multiset."""
    found: Counter = Counter()

    class Visitor(ast.NodeVisitor):
        def visit_UnaryOp(self, node: ast.UnaryOp) -> None:
            operand = node.operand
            if (isinstance(node.op, ast.USub) and isinstance(operand, ast.Constant)
                    and isinstance(operand.value, (int, float)) and not isinstance(operand.value, bool)):
                found[-operand.value] += 1
                return
            self.generic_visit(node)

        def visit_Constant(self, node: ast.Constant) -> None:
            if isinstance(node.value, (int, float)) and not isinstance(node.value, bool):
                found[node.value] += 1

    Visitor().visit(ast.parse(source))
    return found


def numbers_removed(old_source: str, new_source: str) -> list[float]:
    """Numeric literals present in the old source and missing from the new one (a changed or deleted golden value)."""
    gone = numeric_literals(old_source) - numeric_literals(new_source)
    return sorted(gone.elements())


def golden_values_changed_in_last_commit(repo: Path) -> list[float]:
    old = _git(repo, "show", f"HEAD~1:{GOLDEN_TESTS}")
    new = _git(repo, "show", f"HEAD:{GOLDEN_TESTS}")
    if old.returncode != 0 or new.returncode != 0 or old.stdout == new.stdout:
        return []
    return numbers_removed(old.stdout, new.stdout)


# ---------------------------------------------------------------- the guards, on this repo

def test_last_commit_does_not_touch_both_engine_source_and_engine_tests():
    if not has_previous_commit(ROOT):
        pytest.skip("no git history yet")
    files = files_in_last_commit(ROOT)
    assert not touches_source_and_tests(files), (
        "The last commit changes both engine/ushma/ and engine/tests/. Commit tests and implementation separately "
        f"(DECISIONS D41). Files: {[f for f in files if f.startswith((SRC_PREFIX, TEST_PREFIX))]}")


def test_reference_golden_matches_the_committed_version():
    differs = golden_reference_differs(ROOT)
    if differs is None:
        pytest.skip("reference/golden.py is not committed yet")
    assert not differs, "reference/golden.py differs from the committed version. It is frozen: restore it with git checkout."


def test_last_commit_leaves_the_golden_values_in_test_golden_unchanged():
    if not has_previous_commit(ROOT):
        pytest.skip("no git history yet")
    changed = golden_values_changed_in_last_commit(ROOT)
    assert not changed, f"Numbers removed or changed in {GOLDEN_TESTS} by the last commit: {changed}. Golden values are frozen."


# ---------------------------------------------------------------- self-tests: each guard really fires

def _repo(tmp_path: Path) -> Path:
    repo = tmp_path / "repo"
    repo.mkdir()
    assert _git(repo, "init", "-q").returncode == 0
    return repo


def _commit(repo: Path, files: dict[str, str], message: str = "c") -> None:
    for rel, text in files.items():
        path = repo / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8", newline="\n")
    assert _git(repo, "add", "-A").returncode == 0
    done = _git(repo, "-c", "user.name=t", "-c", "user.email=t@example.com", "-c", "commit.gpgsign=false", "commit", "-q", "-m", message)
    assert done.returncode == 0, done.stderr


def test_selftest_no_previous_commit_is_detected(tmp_path):
    repo = _repo(tmp_path)
    assert not has_previous_commit(repo)                       # empty repo
    _commit(repo, {"engine/ushma/a.py": "x = 1\n", "engine/tests/test_a.py": "y = 1\n"})
    assert not has_previous_commit(repo)                       # a root commit has nothing to compare with


def test_selftest_mixed_commit_is_caught_and_clean_commits_are_not(tmp_path):
    repo = _repo(tmp_path)
    _commit(repo, {"README.md": "a\n"})
    _commit(repo, {"engine/ushma/a.py": "x = 1\n", "engine/tests/test_a.py": "y = 1\n"})
    assert touches_source_and_tests(files_in_last_commit(repo))
    _commit(repo, {"engine/tests/test_a.py": "y = 2\n"})
    assert not touches_source_and_tests(files_in_last_commit(repo))
    _commit(repo, {"engine/ushma/a.py": "x = 2\n", "docs/x.md": "d\n"})
    assert not touches_source_and_tests(files_in_last_commit(repo))
    _commit(repo, {"engine/ushma/b.py": "z = 1\n", "api/tests/test_b.py": "w = 1\n"})   # api tests are not engine tests
    assert not touches_source_and_tests(files_in_last_commit(repo))


def test_selftest_golden_reference_edit_is_caught(tmp_path):
    repo = _repo(tmp_path)
    assert golden_reference_differs(repo) is None              # not committed yet
    _commit(repo, {GOLDEN_REFERENCE: "mult_peak = 1.2\n"})
    assert golden_reference_differs(repo) is False
    (repo / GOLDEN_REFERENCE).write_text("mult_peak = 1.25\n", encoding="utf-8", newline="\n")
    assert golden_reference_differs(repo) is True              # unstaged edit
    assert _git(repo, "add", "-A").returncode == 0
    assert golden_reference_differs(repo) is True              # staged edit is still a difference from HEAD
    (repo / GOLDEN_REFERENCE).unlink()
    assert golden_reference_differs(repo) is True              # deleting it counts too


GOLDEN_V1 = "def test_a():\n    assert f() == pytest.approx(865, abs=1)\n\ndef test_b():\n    assert g() == -0.5\n"


def test_selftest_changed_golden_value_is_caught(tmp_path):
    repo = _repo(tmp_path)
    _commit(repo, {GOLDEN_TESTS: GOLDEN_V1})
    _commit(repo, {GOLDEN_TESTS: GOLDEN_V1.replace("865", "866")})
    assert golden_values_changed_in_last_commit(repo) == [865]


def test_selftest_changed_negative_and_tolerance_values_are_caught(tmp_path):
    repo = _repo(tmp_path)
    _commit(repo, {GOLDEN_TESTS: GOLDEN_V1})
    _commit(repo, {GOLDEN_TESTS: GOLDEN_V1.replace("-0.5", "-0.6")})
    assert golden_values_changed_in_last_commit(repo) == [-0.5]
    _commit(repo, {GOLDEN_TESTS: GOLDEN_V1.replace("-0.5", "-0.6").replace("abs=1", "abs=5")})
    assert golden_values_changed_in_last_commit(repo) == [1]   # a loosened tolerance is a changed golden value too


def test_selftest_deleted_golden_test_is_caught(tmp_path):
    repo = _repo(tmp_path)
    _commit(repo, {GOLDEN_TESTS: GOLDEN_V1})
    _commit(repo, {GOLDEN_TESTS: "def test_a():\n    assert f() == pytest.approx(865, abs=1)\n"})
    assert golden_values_changed_in_last_commit(repo) == [-0.5]


def test_selftest_added_golden_test_and_unrelated_commits_pass(tmp_path):
    repo = _repo(tmp_path)
    _commit(repo, {GOLDEN_TESTS: GOLDEN_V1})
    _commit(repo, {GOLDEN_TESTS: GOLDEN_V1 + "\ndef test_c():\n    assert h() == 42\n"})        # a new row only adds numbers
    assert golden_values_changed_in_last_commit(repo) == []
    _commit(repo, {"README.md": "x\n"})                                                        # test_golden.py untouched
    assert golden_values_changed_in_last_commit(repo) == []


def test_selftest_numeric_literal_reader():
    assert numeric_literals("a = 1e5\nb = 100000\nc = -3\nd = True\ne = 'x'\n") == Counter({100000.0: 2, -3: 1})
    assert numbers_removed("x = 865\ny = 2\n", "x = 865\ny = 2\nz = 7\n") == []
    assert numbers_removed("x = 865\n", "x = 866\n") == [865]
