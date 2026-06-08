"""Tests for KnowledgeBase: search and lookup."""

import pytest
from virtuoso_copilot.knowledge import KnowledgeBase


@pytest.fixture(scope="module")
def kb():
    return KnowledgeBase()


def test_search_chinese_returns_dbOpenCellView(kb):
    results = kb.search("打开单元视图", top_k=5)
    assert results, "search() should return at least one result"
    top_name = results[0]["name"]
    assert top_name == "dbOpenCellView", (
        f"Expected 'dbOpenCellView' as top result, got '{top_name}'"
    )


def test_search_returns_required_fields(kb):
    results = kb.search("create rectangle layout", top_k=3)
    for r in results:
        assert "name" in r
        assert "description" in r
        assert "syntax" in r
        assert "score" in r


def test_lookup_known_function(kb):
    entry = kb.lookup("dbOpenCellView")
    assert entry is not None
    assert "syntax" in entry
    assert "dbOpenCellView" in entry["syntax"]


def test_lookup_unknown_function_returns_none(kb):
    result = kb.lookup("notExistFunction")
    assert result is None


def test_search_by_function_name(kb):
    # Searching with the exact function name should return it as top result
    results = kb.search("dbOpenCellView", top_k=3)
    assert results, "search should return results for a known function name"
    assert results[0]["name"] == "dbOpenCellView"
