"""
VirtuosoRuntime: Singleton wrapper around skillbridge.Workspace.
Provides lint-gated execution: code is validated before being
sent to a running Virtuoso instance.

skillbridge >= 1.8.0 API notes:
  - Workspace.open(workspace_id=None, direct=False, *, force_tcp=False)
  - On Linux: uses Unix socket /tmp/skill-server-{id}.sock by default
  - On Windows: uses TCP localhost:7777 by default (force_tcp is implicit)
  - workspace_id must be a string (e.g. '7777') when using TCP
"""

from __future__ import annotations

import platform
from typing import Any, Optional

from .linter import SkillLinter

_IS_WINDOWS = platform.system() == "Windows"

# skillbridge is optional — Virtuoso may not be available in all envs
try:
    from skillbridge import Workspace  # type: ignore
    _SKILLBRIDGE_AVAILABLE = True
except ImportError:
    _SKILLBRIDGE_AVAILABLE = False
    Workspace = None  # type: ignore


class VirtuosoRuntime:
    """Manages the connection to Virtuoso and lint-gated SKILL execution."""

    _instance: Optional["VirtuosoRuntime"] = None

    def __new__(cls) -> "VirtuosoRuntime":
        if cls._instance is None:
            cls._instance = super().__new__(cls)
            cls._instance._ws: Any = None
            cls._instance._workspace_id: Optional[str] = None  # None = default
            cls._instance._linter_obj: Optional[SkillLinter] = None  # lazy
        return cls._instance

    def _get_linter(self) -> SkillLinter:
        """Lazily initialize the linter (avoids DB load at import time)."""
        if self._linter_obj is None:
            self._linter_obj = SkillLinter()
        return self._linter_obj

    # ------------------------------------------------------------------
    # Connection management
    # ------------------------------------------------------------------

    def connect(self, workspace_id: Optional[str] = None) -> dict:
        """
        Establish connection to a running Virtuoso skillbridge server.

        Args:
            workspace_id: socket ID / port string passed to Workspace.open().
                - Linux/WSL: None → Unix socket /tmp/skill-server-default.sock
                - Windows:   None → TCP localhost:7777 (force_tcp auto-enabled)
                - Custom:    e.g. '7777' for a specific TCP port
        """
        if not _SKILLBRIDGE_AVAILABLE:
            return {
                "ok": False,
                "error": "skillbridge is not installed. Run: pip install skillbridge",
            }
        try:
            if _IS_WINDOWS:
                # Windows has no Unix sockets; always use TCP
                self._ws = Workspace.open(workspace_id, force_tcp=True)
            else:
                # Linux/WSL: default to Unix socket; force_tcp only if id looks like a port
                force = workspace_id is not None and workspace_id.isnumeric()
                self._ws = Workspace.open(workspace_id, force_tcp=force)
            self._workspace_id = workspace_id
            mode = "TCP" if _IS_WINDOWS else "Unix socket"
            label = workspace_id or "default"
            return {"ok": True, "message": f"Connected to Virtuoso ({mode}, id={label})"}
        except Exception as exc:
            self._ws = None
            return {"ok": False, "error": f"Connection failed: {exc}"}

    def _auto_connect(self) -> bool:
        """
        Try to establish connection automatically on first use.
        Windows: TCP localhost:7777 (requires socat bridge in WSL)
        Linux:   Unix socket /tmp/skill-server-default.sock
        Returns True if connected successfully.
        """
        if self._ws is not None:
            return True
        if not _SKILLBRIDGE_AVAILABLE:
            return False
        try:
            if _IS_WINDOWS:
                self._ws = Workspace.open("7777", force_tcp=True)
            else:
                self._ws = Workspace.open()  # Unix socket default
            return True
        except Exception:
            self._ws = None
            return False

    def disconnect(self) -> dict:
        """Close the Virtuoso connection."""
        if self._ws is not None:
            try:
                self._ws.close()
            except Exception:
                pass
            self._ws = None
        return {"ok": True, "message": "Disconnected"}

    # ------------------------------------------------------------------
    # Execution
    # ------------------------------------------------------------------

    def execute(self, code: str, skip_lint: bool = False) -> dict:
        """
        Execute SKILL code in Virtuoso.

        Steps:
          1. Run lint (unless skip_lint=True).
          2. If lint fails, return errors without executing.
          3. Send to Virtuoso via skillbridge.
          4. Return structured result.
        """
        lint_errors: list[str] = []
        lint_warnings: list[str] = []

        if not skip_lint:
            result = self._get_linter().lint(code)
            lint_errors = result.errors
            lint_warnings = result.warnings
            if not result.passed:
                return {
                    "ok": False,
                    "lint_errors": lint_errors,
                    "lint_warnings": lint_warnings,
                    "executed": False,
                    "message": "代码未通过静态校验，已阻止执行。请修正上述错误后重试。",
                }

        if not _SKILLBRIDGE_AVAILABLE:
            return {
                "ok": False,
                "lint_errors": lint_errors,
                "lint_warnings": lint_warnings,
                "executed": False,
                "error": "skillbridge 未安装，无法执行。Run: pip install skillbridge",
            }

        if self._ws is None:
            # Try auto-connect before giving up
            if not self._auto_connect():
                return {
                    "ok": False,
                    "lint_errors": lint_errors,
                    "lint_warnings": lint_warnings,
                    "executed": False,
                    "error": "未连接到 Virtuoso。请确认 Virtuoso 已运行且 skillbridge 服务端已启动。",
                }

        try:
            raw_result = self._ws["_run"](code)  # skillbridge raw eval
            return {
                "ok": True,
                "result": str(raw_result),
                "lint_warnings": lint_warnings,
                "executed": True,
            }
        except Exception as exc:
            return {
                "ok": False,
                "runtime_error": str(exc),
                "lint_warnings": lint_warnings,
                "executed": True,
            }

    def eval_expr(self, expr: str) -> dict:
        """
        Evaluate a single SKILL expression directly (no lint).
        Useful for reading object attributes or session state.
        """
        if not _SKILLBRIDGE_AVAILABLE:
            return {"ok": False, "error": "skillbridge 未安装"}
        if self._ws is None:
            # Try auto-connect before giving up
            if not self._auto_connect():
                return {"ok": False, "error": "未连接到 Virtuoso。请确认 Virtuoso 已运行且 skillbridge 服务端已启动。"}
        try:
            result = self._ws["_run"](expr)
            return {"ok": True, "result": str(result)}
        except Exception as exc:
            return {"ok": False, "error": str(exc)}

    def session_info(self) -> dict:
        """Return current connection status."""
        connected = self._ws is not None
        mode = "TCP (Windows)" if _IS_WINDOWS else "Unix socket (Linux/WSL)"
        info: dict = {
            "connected": connected,
            "skillbridge_available": _SKILLBRIDGE_AVAILABLE,
            "platform": "Windows" if _IS_WINDOWS else "Linux/WSL",
            "connection_mode": mode,
            "workspace_id": self._workspace_id or "default",
        }
        if not _SKILLBRIDGE_AVAILABLE:
            info["hint"] = "安装 skillbridge: pip install skillbridge"
        elif not connected:
            if _IS_WINDOWS:
                info["hint"] = (
                    "未连接（Windows TCP 模式）。"
                    "请在 WSL 中用 socat 将 Unix socket 转发到 TCP 端口后再试：\n"
                    "socat TCP-LISTEN:7777,reuseaddr,fork UNIX-CONNECT:/tmp/skill-server-default.sock"
                )
            else:
                info["hint"] = (
                    "未连接（Linux Unix socket 模式）。"
                    "确认 Virtuoso 已运行且 python_server.il 已加载，"
                    "然后在 CIW 执行 pyStartServer。"
                )
        return info
