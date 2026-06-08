"""Tests for VirtuosoRuntime — offline (no Virtuoso required)."""

import pytest
from virtuoso_copilot.runtime import VirtuosoRuntime


@pytest.fixture
def runtime():
    # Reset singleton connection state before each test
    rt = VirtuosoRuntime()
    rt._ws = None
    return rt


def test_session_info_not_connected(runtime):
    info = runtime.session_info()
    assert info["connected"] is False


def test_execute_hallucinated_function_blocked(runtime):
    """A function not in the API database must not reach Virtuoso."""
    result = runtime.execute('(dbCreatInst "mylib" "inv" "symbol" nil)')
    assert result["executed"] is False
    assert result["ok"] is False
    assert len(result["lint_errors"]) > 0


def test_execute_when_not_connected_returns_friendly_error(runtime):
    """Valid code should fail gracefully when Virtuoso is not connected."""
    result = runtime.execute('(dbOpenCellView "mylib" "mycell" "schematic" "r")')
    assert result["executed"] is False
    assert result["ok"] is False
    # Should contain a helpful message, not a Python traceback
    error_text = result.get("error", "") + " ".join(result.get("lint_errors", []))
    assert "Virtuoso" in error_text or "skillbridge" in error_text or "连接" in error_text


def test_execute_skip_lint_still_fails_without_connection(runtime):
    result = runtime.execute(
        '(dbOpenCellView "mylib" "mycell" "schematic" "r")',
        skip_lint=True,
    )
    assert result["executed"] is False
    assert result["ok"] is False


def test_eval_expr_without_connection(runtime):
    result = runtime.eval_expr("(getCurrentWindow)")
    assert result["ok"] is False
    assert "error" in result


def test_singleton_identity():
    rt1 = VirtuosoRuntime()
    rt2 = VirtuosoRuntime()
    assert rt1 is rt2
