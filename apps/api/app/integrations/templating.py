"""Configuration-driven request templates shared by the generic HTTP adapters.

Templates are JSON documents written by the operator in ``.env``. Placeholders such as
``{amount}`` are substituted inside the *parsed* string leaves only, so values that come from
users or gateways can never change the structure of a request.
"""

from __future__ import annotations

import json
import re
from typing import Any

_ONE = re.compile(r"^\{([a-z_]+)\}$")


def fill(value: Any, params: dict[str, Any]) -> Any:
    """Substitute ``{name}`` placeholders in string leaves. A leaf that is exactly one
    placeholder keeps the parameter's type (so ``"{amount}"`` becomes the integer amount)."""
    if isinstance(value, str):
        m = _ONE.match(value)
        if m and m.group(1) in params:
            return params[m.group(1)]
        out = value
        for k, v in params.items():
            out = out.replace("{" + k + "}", str(v))
        return out
    if isinstance(value, dict):
        return {k: fill(v, params) for k, v in value.items()}
    if isinstance(value, list):
        return [fill(v, params) for v in value]
    return value


def fill_text(template: str, params: dict[str, Any]) -> str:
    out = template
    for k, v in params.items():
        out = out.replace("{" + k + "}", str(v))
    return out


def dig(data: Any, path: str | None) -> Any:
    """Read a dotted path (``data.code``, ``items.0.ref``) from a parsed JSON response.
    Returns None when any step is missing. An empty path returns the whole document."""
    if not path:
        return data
    cur = data
    for part in path.split("."):
        if isinstance(cur, dict):
            cur = cur.get(part)
        elif isinstance(cur, list) and part.isdigit() and int(part) < len(cur):
            cur = cur[int(part)]
        else:
            return None
        if cur is None:
            return None
    return cur


def parse_json_template(raw: str, name: str) -> Any:
    try:
        return json.loads(raw)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"{name} must be valid JSON") from exc


def csv_values(raw: str) -> set[str]:
    return {v.strip() for v in raw.split(",") if v.strip()}
