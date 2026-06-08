"""Tests for SkillLinter: static code validation."""

import pytest
from virtuoso_copilot.linter import SkillLinter, LintResult


@pytest.fixture(scope="module")
def linter():
    return SkillLinter()


def test_lint_undefined_function(linter):
    result = linter.lint('(dbCreatInst "mylib" "inv" "symbol" nil)')
    assert not result.passed
    assert any("dbCreatInst" in e for e in result.errors)


def test_lint_insufficient_args(linter):
    # dbOpenCellView requires libName cellName viewName mode (4 args minimum)
    result = linter.lint('(dbOpenCellView "mylib" "mycell")')
    assert not result.passed
    assert any("dbOpenCellView" in e for e in result.errors)


def test_lint_valid_code_passes(linter):
    code = '(dbOpenCellView "mylib" "mycell" "schematic" "r")'
    result = linter.lint(code)
    assert result.passed
    assert result.errors == []


def test_lint_result_is_dataclass(linter):
    result = linter.lint("(dbOpenCellView)")
    assert isinstance(result, LintResult)
    assert isinstance(result.errors, list)
    assert isinstance(result.warnings, list)
    assert isinstance(result.passed, bool)


def test_lint_comments_ignored(linter):
    code = """;; This is a comment
    ;; (dbCreatInst "fake" "call")
    (dbOpenCellView "mylib" "mycell" "schematic" "r")
    """
    result = linter.lint(code)
    # The fake call in the comment should be ignored
    assert result.passed


def test_lint_skill_keywords_not_flagged(linter):
    code = "(let ((x 1)) (if x (printf \"hello\")))"
    result = linter.lint(code)
    # let / if / printf are keywords, not API functions — no errors expected
    assert result.errors == []
