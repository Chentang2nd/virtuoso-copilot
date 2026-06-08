"""
SkillLinter: Static validation for Cadence Virtuoso SKILL code.
Checks function names against the official API database and warns
on argument-count mismatches. No print() calls — all output is
returned as a structured LintResult.
"""

import json
import gzip
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional

# Read-only reference to virtuoso-skill
_SKILL_ROOT = Path(__file__).parents[3] / "virtuoso-skill" / "references"
_DB_CANDIDATES = [
    _SKILL_ROOT / "skill_api_database_full.gz.json",
    _SKILL_ROOT / "skill_api_database_full.json",
    _SKILL_ROOT / "skill_api_database.json",
]

# SKILL language keywords (not function calls)
SKILL_KEYWORDS = {
    "if", "else", "when", "unless", "let", "let*", "lambda", "defun", "procedure",
    "setq", "setf", "quote", "list", "car", "cdr", "cons", "append", "length",
    "nth", "member", "assoc", "strcmp", "strlen", "substring", "strcat",
    "printf", "sprintf", "t", "nil", "and", "or", "not", "equal", "eq", "ne",
    "lt", "gt", "le", "ge", "for", "foreach", "while", "do", "loop",
    "return", "break", "continue", "case", "cond", "progn", "prog1", "prog2",
    "eval", "apply", "funcall", "error",
}

# Function name prefixes that imply Virtuoso API (used when name not in DB)
FUNC_PREFIXES = {
    "db", "le", "ge", "sch", "hi", "axl", "pc", "tech", "abe", "abs",
    "aa", "aaxl", "lm", "env", "parse", "tx", "ciw", "se", "dd", "cdf",
    "cv", "load", "save", "print", "format", "str", "math", "file", "dir", "sys",
}

_FUNC_CALL_RE = re.compile(r'\(([a-zA-Z][a-zA-Z0-9_\-\?\!]*)(\s+[^)]*)?\)')


def _read_json(path: Path) -> dict:
    if "gz" in path.name:
        with gzip.open(path, "rt", encoding="utf-8") as f:
            return json.load(f)
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def _normalize(raw: dict) -> dict:
    if "function_index" in raw and raw["function_index"]:
        return raw
    index: dict = {}
    for cat_funcs in raw.get("categories", {}).values():
        if isinstance(cat_funcs, dict):
            index.update(cat_funcs)
    return {**raw, "function_index": index}


def _load_db(db_path: Optional[Path] = None) -> dict:
    """Load and merge both DBs; simplified DB entries override full DB."""
    if db_path:
        return _normalize(_read_json(db_path))

    merged: dict = {}
    found = False
    for p in [_SKILL_ROOT / "skill_api_database_full.gz.json",
              _SKILL_ROOT / "skill_api_database_full.json"]:
        if p.exists():
            merged.update(_normalize(_read_json(p))["function_index"])
            found = True
            break

    simple = _SKILL_ROOT / "skill_api_database.json"
    if simple.exists():
        merged.update(_normalize(_read_json(simple))["function_index"])
        found = True

    if not found:
        raise FileNotFoundError(f"SKILL API database not found under: {_SKILL_ROOT}")
    return {"function_index": merged}


@dataclass
class LintResult:
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    function_calls_found: int = 0

    @property
    def passed(self) -> bool:
        return len(self.errors) == 0


class SkillLinter:
    """Statically validates SKILL code against the official API database."""

    def __init__(self, db_path: Optional[str] = None):
        db = _load_db(Path(db_path) if db_path else None)
        self._db = db["function_index"]
        self.valid_functions: set[str] = set(self._db.keys())

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------

    def _extract_function_calls(self, code: str) -> list[dict]:
        """Extract function calls from SKILL code using regex."""
        # Strip comments
        code = re.sub(r";;.*$", "", code, flags=re.MULTILINE)
        code = re.sub(r";.*$", "", code, flags=re.MULTILINE)

        calls = []
        for func_name, args_str in _FUNC_CALL_RE.findall(code):
            if func_name in SKILL_KEYWORDS:
                continue

            # Only consider names in the DB or with a known prefix
            is_func = func_name in self.valid_functions
            if not is_func:
                for prefix in FUNC_PREFIXES:
                    if func_name.startswith(prefix) and len(func_name) > len(prefix):
                        is_func = True
                        break
            if not is_func:
                continue

            args = [a.strip() for a in args_str.split() if a.strip()] if args_str else []
            calls.append({"name": func_name, "args": args, "arg_count": len(args)})
        return calls

    def _check_call(self, call: dict) -> tuple[list[str], list[str]]:
        """Validate a single function call. Returns (errors, warnings)."""
        errors: list[str] = []
        warnings: list[str] = []
        name = call["name"]

        if name not in self.valid_functions:
            errors.append(f"未定义的函数: {name} (不在官方 API 数据库中)")
            return errors, warnings

        func_def = self._db[name]
        actual = call["arg_count"]

        # Determine expected arg count: prefer `parameters` list, fall back to syntax parsing
        expected = 0
        if "parameters" in func_def and isinstance(func_def["parameters"], list):
            # Count required parameters only
            required = [p for p in func_def["parameters"] if p.get("required", True)]
            expected = len(required)
        elif "arguments" in func_def:
            # Full DB uses single-line arguments string: count tokens that aren't optional
            arg_str = func_def["arguments"]
            # Required args: tokens not wrapped in []
            required_tokens = re.findall(r'(?<!\[)\b[a-zA-Z]\w+\b(?!\])', arg_str)
            optional_tokens = re.findall(r'\[([^\]]+)\]', arg_str)
            expected = len(required_tokens)
        else:
            syntax = func_def.get("syntax", "")
            if syntax:
                # Multi-line format: each line after the first is a parameter
                lines = [ln.strip() for ln in syntax.split("\n") if ln.strip()]
                expected = len(lines) - 1

        if expected > 0 and actual < expected:
            errors.append(
                f"函数 {name} 参数不足: 至少需要 {expected} 个，实际提供 {actual} 个"
            )
        elif expected > 0 and actual > expected + 5:
            warnings.append(
                f"函数 {name} 参数过多: 通常需要 {expected} 个，实际提供 {actual} 个"
            )
        return errors, warnings

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def lint(self, code: str) -> LintResult:
        """Validate SKILL code. Returns a LintResult with errors and warnings."""
        result = LintResult()
        calls = self._extract_function_calls(code)
        result.function_calls_found = len(calls)
        for call in calls:
            errs, warns = self._check_call(call)
            result.errors.extend(errs)
            result.warnings.extend(warns)
        return result
