"""
KnowledgeBase: NLP-based SKILL API search engine.
Loads the API database from virtuoso-skill and provides
fuzzy search and exact lookup for SKILL functions.
"""

import json
import gzip
import re
from pathlib import Path
from typing import Optional

# Default database paths (read-only reference to virtuoso-skill)
_SKILL_ROOT = Path(__file__).parents[3] / "virtuoso-skill" / "references"
_DB_CANDIDATES = [
    _SKILL_ROOT / "skill_api_database_full.gz.json",
    _SKILL_ROOT / "skill_api_database_full.json",
    _SKILL_ROOT / "skill_api_database.json",
]


def _read_json(path: Path) -> dict:
    """Read a JSON file, supports gzip compression."""
    if "gz" in path.name:
        with gzip.open(path, "rt", encoding="utf-8") as f:
            return json.load(f)
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def _normalize(raw: dict) -> dict:
    """
    Normalize a DB dict to always have a ``function_index`` key.

    Simplified DB  → {metadata, categories: {cat: {func: info}}}
    Full DB        → {metadata, categories, function_index: {func: info}}
    """
    if "function_index" in raw and raw["function_index"]:
        return raw
    # Flatten categories into a function_index
    index: dict = {}
    for cat_funcs in raw.get("categories", {}).values():
        if isinstance(cat_funcs, dict):
            index.update(cat_funcs)
    return {**raw, "function_index": index}


def _load_db(db_path: Optional[Path] = None) -> dict:
    """
    Load and merge API databases.
    • Simplified DB (52 curated funcs, Chinese descriptions) — priority
    • Full DB (10K+ funcs, English descriptions) — supplement
    Returns a normalized dict with ``function_index``.
    """
    if db_path:
        return _normalize(_read_json(Path(db_path)))

    merged_index: dict = {}
    found_any = False

    # Load full DB first (lower priority) as the base
    full_paths = [_SKILL_ROOT / "skill_api_database_full.gz.json",
                  _SKILL_ROOT / "skill_api_database_full.json"]
    for p in full_paths:
        if p.exists():
            raw = _normalize(_read_json(p))
            merged_index.update(raw["function_index"])
            found_any = True
            break

    # Load simplified DB (higher priority) — overwrite duplicates
    simple_path = _SKILL_ROOT / "skill_api_database.json"
    if simple_path.exists():
        raw = _normalize(_read_json(simple_path))
        merged_index.update(raw["function_index"])
        found_any = True

    if not found_any:
        raise FileNotFoundError(
            f"SKILL API database not found under: {_SKILL_ROOT}"
        )

    return {"function_index": merged_index}


class KnowledgeBase:
    """Token-based NLP search over the Cadence SKILL API database."""

    def __init__(self, db_path: Optional[str] = None):
        db = _load_db(Path(db_path) if db_path else None)
        self.functions: list[dict] = list(db["function_index"].values())
        self._index: dict[str, dict] = db["function_index"]

    # ------------------------------------------------------------------
    # Tokenization helpers
    # ------------------------------------------------------------------

    def tokenize(self, text: str) -> set[str]:
        """Split text into lowercase alphanumeric tokens + Chinese chars."""
        text = text.lower()
        tokens = re.findall(r"[a-z0-9]+", text)
        chinese_chars = re.findall(r"[\u4e00-\u9fff]", text)
        tokens.extend(chinese_chars)
        return {t for t in tokens if len(t) >= 1}

    def compute_similarity(self, query_tokens: set[str], func_info: dict) -> float:
        """Weighted token overlap between query and a function entry."""
        score = 0.0

        # Function name (weight 3)
        func_name = func_info["name"].lower()
        func_name_tokens = self.tokenize(func_name)
        score += len(query_tokens & func_name_tokens) * 3

        # Description (weight 2)
        desc_tokens = self.tokenize(func_info.get("description", "").lower())
        score += len(query_tokens & desc_tokens) * 2

        # Category (weight 1)
        if "category" in func_info:
            cat_tokens = self.tokenize(func_info["category"].lower())
            score += len(query_tokens & cat_tokens)

        # Parameters (weight 0.5)
        if "parameters" in func_info:
            for param in func_info["parameters"]:
                param_text = param.get("name", "") + " " + param.get("description", "")
                param_tokens = self.tokenize(param_text.lower())
                score += len(query_tokens & param_tokens) * 0.5
        elif "arguments" in func_info:
            arg_tokens = self.tokenize(func_info["arguments"].lower())
            score += len(query_tokens & arg_tokens) * 0.5

        # Return type (weight 0.2)
        if "return_type" in func_info:
            rt_tokens = self.tokenize(str(func_info["return_type"]).lower())
            score += len(query_tokens & rt_tokens) * 0.2

        # Prefix / substring bonus
        for token in query_tokens:
            if len(token) >= 2 and func_name.startswith(token):
                score += 1
            if token in func_name:
                score += 0.5

        return score

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def search(self, query: str, top_k: int = 5) -> list[dict]:
        """Return top_k functions most relevant to the natural-language query."""
        query_tokens = self.tokenize(query)
        scored = [
            (self.compute_similarity(query_tokens, fn), fn)
            for fn in self.functions
        ]
        scored.sort(key=lambda x: x[0], reverse=True)
        results = []
        for score, fn in scored[:top_k]:
            if score <= 0:
                break
            entry = {
                "name": fn.get("name"),
                "description": fn.get("description", ""),
                "syntax": fn.get("syntax", ""),
                "parameters": fn.get("parameters", []),
                "example": fn.get("example", ""),
                "return_type": fn.get("return_type", ""),
                "score": round(score, 2),
            }
            results.append(entry)
        return results

    def lookup(self, func_name: str) -> Optional[dict]:
        """Exact lookup by function name. Returns None if not found."""
        return self._index.get(func_name)
