"""Number tokens in prose: {n:<repo>.<dotted.path>} and {n:agg.<name>}."""

import re
from collections.abc import Callable
from typing import Any, NamedTuple

_SEGMENT = r"[A-Za-z0-9_\-]+"
TOKEN_RE = re.compile(r"\{n:(" + _SEGMENT + r"(?:\." + _SEGMENT + r")*)\}")

Resolver = Callable[[str], int | None]


class Token(NamedTuple):
    raw: str
    path: str
    start: int
    end: int


def find_tokens(text: str) -> list[Token]:
    """Return every token in text, in order of appearance."""
    return [Token(m.group(0), m.group(1), m.start(), m.end()) for m in TOKEN_RE.finditer(text)]


def _walk(node: Any, keys: list[str]) -> Any:
    for key in keys:
        if not isinstance(node, dict) or key not in node:
            return None
        node = node[key]
    return node


def resolve_token(path: str, facts: dict[str, Any]) -> int | None:
    """Resolve a token path against facts to an int, or None if missing or not a number."""
    head, _, rest = path.partition(".")
    if not rest:
        return None
    if head == "agg":
        value = _walk(facts.get("aggregates"), [rest])
    else:
        value = _walk(facts.get("repos"), [head, *rest.split(".")])
    if isinstance(value, bool) or not isinstance(value, int):
        return None
    return value


def make_resolver(facts: dict[str, Any]) -> Resolver:
    """Bind facts into the single-argument callback that markup.render_prose expects."""

    def resolver(path: str) -> int | None:
        return resolve_token(path, facts)

    return resolver
