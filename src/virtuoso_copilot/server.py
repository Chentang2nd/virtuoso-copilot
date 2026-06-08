"""
virtuoso-copilot MCP Server
Exposes 6 tools for LLM-assisted Cadence Virtuoso IC design:
  - skill_search      : NLP API search
  - skill_lookup      : Exact function documentation
  - skill_lint        : Static code validation
  - skill_execute     : Lint-gated Virtuoso execution
  - skill_eval_expr   : Direct expression evaluation
  - skill_session_info: Connection status
"""

import json

from mcp.server.fastmcp import FastMCP

from .knowledge import KnowledgeBase
from .linter import SkillLinter
from .runtime import VirtuosoRuntime

mcp = FastMCP("virtuoso-copilot")

# Singletons — loaded once when the server starts
_kb = KnowledgeBase()
_linter = SkillLinter()
_runtime = VirtuosoRuntime()


# ---------------------------------------------------------------------------
# Tool: skill_search
# ---------------------------------------------------------------------------

@mcp.tool()
def skill_search(query: str, top_k: int = 5) -> str:
    """
    根据自然语言描述搜索最相关的 Cadence Virtuoso SKILL API 函数。
    支持中英文混合查询，例如"打开单元视图"或"create layout rectangle"。
    返回 top_k 个候选函数，每个包含名称、语法、参数说明和代码示例。
    """
    results = _kb.search(query, top_k=top_k)
    if not results:
        return json.dumps({"found": 0, "results": [], "hint": "未找到相关函数，请尝试更换关键词"}, ensure_ascii=False)
    return json.dumps({"found": len(results), "results": results}, ensure_ascii=False, indent=2)


# ---------------------------------------------------------------------------
# Tool: skill_lookup
# ---------------------------------------------------------------------------

@mcp.tool()
def skill_lookup(func_name: str) -> str:
    """
    精确查询指定函数名的完整文档：包括语法、参数列表、返回类型和示例代码。
    func_name 必须是准确的 SKILL 函数名，例如 "dbOpenCellView"。
    """
    entry = _kb.lookup(func_name)
    if entry is None:
        # Try case-insensitive fallback suggestion
        close = _kb.search(func_name, top_k=3)
        return json.dumps(
            {
                "found": False,
                "func_name": func_name,
                "message": f"函数 '{func_name}' 不在 API 数据库中",
                "suggestions": [r["name"] for r in close],
            },
            ensure_ascii=False,
        )
    return json.dumps({"found": True, "function": entry}, ensure_ascii=False, indent=2)


# ---------------------------------------------------------------------------
# Tool: skill_lint
# ---------------------------------------------------------------------------

@mcp.tool()
def skill_lint(code: str) -> str:
    """
    对 SKILL 代码进行静态校验：
    - 检查所有函数调用是否存在于官方 API 数据库
    - 检查参数数量是否符合函数签名
    返回 passed（是否通过）、errors（错误列表）和 warnings（警告列表）。
    """
    result = _linter.lint(code)
    return json.dumps(
        {
            "passed": result.passed,
            "function_calls_found": result.function_calls_found,
            "errors": result.errors,
            "warnings": result.warnings,
        },
        ensure_ascii=False,
        indent=2,
    )


# ---------------------------------------------------------------------------
# Tool: skill_execute
# ---------------------------------------------------------------------------

@mcp.tool()
def skill_execute(code: str, skip_lint: bool = False) -> str:
    """
    在运行中的 Virtuoso 实例中执行 SKILL 代码。
    执行前强制进行静态校验（lint），校验失败则拒绝执行。
    skip_lint=True 可跳过校验（不推荐）。
    前提：Virtuoso 已运行且加载了 skillbridge server.il。
    """
    result = _runtime.execute(code, skip_lint=skip_lint)
    return json.dumps(result, ensure_ascii=False, indent=2)


# ---------------------------------------------------------------------------
# Tool: skill_eval_expr
# ---------------------------------------------------------------------------

@mcp.tool()
def skill_eval_expr(expr: str) -> str:
    """
    在 Virtuoso 中求值单个 SKILL 表达式并直接返回结果。
    不经过 lint 校验，适合读取对象属性、查询会话状态等只读操作。
    示例：(getCurrentWindow)、(car (getOpenWindows))
    """
    result = _runtime.eval_expr(expr)
    return json.dumps(result, ensure_ascii=False, indent=2)


# ---------------------------------------------------------------------------
# Tool: skill_session_info
# ---------------------------------------------------------------------------

@mcp.tool()
def skill_session_info() -> str:
    """
    查询当前 Virtuoso 连接状态：是否已连接、连接的 host/port、
    skillbridge 是否已安装，以及未连接时的操作提示。
    """
    info = _runtime.session_info()
    return json.dumps(info, ensure_ascii=False, indent=2)


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------

def main() -> None:
    mcp.run()


if __name__ == "__main__":
    main()
