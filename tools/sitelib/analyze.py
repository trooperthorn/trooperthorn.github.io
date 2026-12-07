"""Local analysis of a checked-out repository: tests, manifest, app configs, quality, coverage.

Everything here reads files under a root folder and uses only the standard library. Nothing
raises on bad content; unparseable files are skipped and counted instead.
"""

import ast
import configparser
import json
import re
import tomllib
from pathlib import Path
from typing import Any

SKIP_DIRS = frozenset({".git", "node_modules", "__pycache__", ".venv", "venv", "dist", "build"})
TS_CALL = re.compile(r"(?<![\w.$])(?:it|test)\s*(?:\.\w+\s*)?\(")
APP_FLAGS = (
    "host_network",
    "privileged",
    "full_access",
    "docker_api",
    "hassio_role",
    "apparmor",
    "ingress",
    "homeassistant_config",
)


def _walk(root: Path) -> list[Path]:
    """Return every file under root, sorted, without descending into SKIP_DIRS."""
    found: list[Path] = []
    for child in sorted(root.iterdir(), key=lambda p: p.name):
        if child.is_dir():
            if child.name not in SKIP_DIRS and not child.is_symlink():
                found.extend(_walk(child))
        elif child.is_file():
            found.append(child)
    return found


def _read(path: Path) -> str | None:
    try:
        return path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return None


def _in_dir(root: Path, path: Path, accept: Any) -> bool:
    return any(accept(part) for part in path.relative_to(root).parts[:-1])


def _count_body(body: list[ast.stmt]) -> int:
    """Count test functions at this level and inside classes, not in nested functions."""
    total = 0
    for node in body:
        if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef):
            total += node.name.startswith("test_")
        elif isinstance(node, ast.ClassDef):
            total += _count_body(node.body)
    return total


def _count_python(source: str) -> int:
    return _count_body(ast.parse(source).body)


def count_tests(root: Path) -> dict[str, Any]:
    """Count test functions: {method, files, functions, skipped}; method is None if no tests."""
    py_files = py_funcs = ts_files = ts_funcs = skipped = 0
    for path in _walk(root):
        if path.suffix == ".py" and _in_dir(root, path, lambda n: n.startswith("tests")):
            text = _read(path)
            try:
                count = _count_python(text) if text is not None else None
            except (SyntaxError, ValueError, RecursionError):
                count = None
            if count is None:
                skipped += 1
            elif count:
                py_files += 1
                py_funcs += count
        elif path.suffix == ".ts" and _is_ts_test(root, path):
            text = _read(path)
            if text is None:
                skipped += 1
                continue
            count = len(TS_CALL.findall(text))
            if count:
                ts_files += 1
                ts_funcs += count
    methods = []
    if py_files:
        methods.append("python-ast")
    if ts_files:
        methods.append("ts-regex")
    return {
        "method": "+".join(methods) or None,
        "files": py_files + ts_files,
        "functions": py_funcs + ts_funcs,
        "skipped": skipped,
    }


def _is_ts_test(root: Path, path: Path) -> bool:
    if path.name.endswith((".test.ts", ".spec.ts")):
        return True
    return _in_dir(root, path, lambda n: n in ("test", "tests"))


def manifest(root: Path) -> dict[str, Any] | None:
    """Return the key fields of the first custom_components/*/manifest.json, or None."""
    base = root / "custom_components"
    if not base.is_dir():
        return None
    for path in sorted(base.glob("*/manifest.json")):
        text = _read(path)
        try:
            data = json.loads(text) if text is not None else None
        except ValueError:
            continue
        if not isinstance(data, dict):
            continue
        return {
            "domain": data.get("domain"),
            "version": data.get("version"),
            "iot_class": data.get("iot_class"),
            "quality_scale": data.get("quality_scale"),
            "requirements": list(data.get("requirements") or []),
            "dependencies": list(data.get("dependencies") or []),
        }
    return None


def _strip_comment(line: str) -> str:
    """Remove a trailing YAML comment (a # at the start or after whitespace, outside quotes)."""
    quote = ""
    for i, ch in enumerate(line):
        if quote:
            if ch == quote:
                quote = ""
        elif ch in "'\"":
            quote = ch
        elif ch == "#" and (i == 0 or line[i - 1] in " \t"):
            return line[:i].rstrip()
    return line.rstrip()


def _scalar(raw: str) -> Any:
    value = raw.strip()
    if len(value) >= 2 and value[0] == value[-1] and value[0] in "'\"":
        return value[1:-1]
    low = value.lower()
    if low in ("true", "false"):
        return low == "true"
    if re.fullmatch(r"-?\d+", value):
        return int(value)
    if value.startswith("[") and value.endswith("]"):
        inner = value[1:-1].strip()
        return [_scalar(p) for p in inner.split(",")] if inner else []
    return value


def _indent(line: str) -> int:
    return len(line) - len(line.lstrip(" "))


def _meaningful(text: str) -> list[str]:
    lines = (_strip_comment(raw.replace("\t", "  ")) for raw in text.splitlines())
    return [ln for ln in lines if ln.strip() and ln.strip() != "---"]


def _top_level_blocks(lines: list[str]) -> dict[str, tuple[str, list[str]]]:
    """Map each top-level key to (inline value, indented child lines)."""
    blocks: dict[str, tuple[str, list[str]]] = {}
    current: str | None = None
    for line in lines:
        if _indent(line) == 0 and not line.startswith("-"):
            key, sep, rest = line.partition(":")
            if not sep:
                current = None
                continue
            current = key.strip()
            blocks[current] = (rest.strip(), [])
        elif current is not None:
            blocks[current][1].append(line)
    return blocks


def _map_flag(children: list[str]) -> Any:
    """Read homeassistant_config from a top-level map: list ('name:mode' or 'type: name')."""
    for line in children:
        item = line.strip()
        if not item.startswith("-"):
            continue
        item = item[1:].strip()
        match = re.fullmatch(r"(?:type:\s*)?['\"]?homeassistant_config(?::(\w+))?['\"]?", item)
        if match:
            return match.group(1) or True
    return None


def _app_flags(text: str) -> dict[str, Any]:
    blocks = _top_level_blocks(_meaningful(text))
    flags: dict[str, Any] = {}
    for name in APP_FLAGS:
        if name not in blocks:
            continue
        inline, children = blocks[name]
        if inline:
            flags[name] = _scalar(inline)
        else:
            items = [_scalar(c.strip()[1:]) for c in children if c.strip().startswith("-")]
            if items:
                flags[name] = items
    if "homeassistant_config" not in flags and "map" in blocks:
        mapped = _map_flag(blocks["map"][1])
        if mapped is not None:
            flags["homeassistant_config"] = mapped
    return flags


def app_configs(root: Path) -> list[dict[str, Any]]:
    """Return every */config.yaml with a top-level slug: key, with its flags, sorted by path."""
    found: list[dict[str, Any]] = []
    for path in sorted(root.glob("*/config.yaml")):
        text = _read(path)
        if text is None or "slug" not in _top_level_blocks(_meaningful(text)):
            continue
        found.append({"path": f"{path.parent.name}/{path.name}", "flags": _app_flags(text)})
    return found


def _rule_statuses(lines: list[str]) -> list[str]:
    """Return the status of each rule entry, tracking indentation for both forms."""
    start = 0
    for i, line in enumerate(lines):
        if _indent(line) == 0 and line.strip() == "rules:":
            start = i + 1
            break
    entries = lines[start:]
    if not entries:
        return []
    level = _indent(entries[0])
    statuses: list[str] = []
    pending = False
    for line in entries:
        depth = _indent(line)
        if depth < level:
            break
        stripped = line.strip()
        if depth == level:
            pending = False
            key, sep, rest = stripped.partition(":")
            if not sep or not key:
                continue
            rest = rest.strip()
            if rest.startswith("{"):
                found = re.search(r"status:\s*['\"]?(\w+)", rest)
                statuses.append(found.group(1) if found else "")
            elif rest:
                statuses.append(str(_scalar(rest)))
            else:
                pending = True
        elif pending and stripped.startswith("status:"):
            statuses.append(str(_scalar(stripped.partition(":")[2])))
            pending = False
    return statuses


def quality(root: Path) -> dict[str, int] | None:
    """Return {done, exempt, todo} from quality_scale.yaml, or None when the file is absent."""
    candidates = [
        root / "quality_scale.yaml",
        *sorted(root.glob("custom_components/*/quality_scale.yaml")),
    ]
    for path in candidates:
        text = _read(path)
        if text is None:
            continue
        statuses = _rule_statuses(_meaningful(text))
        return {key: statuses.count(key) for key in ("done", "exempt", "todo")}
    return None


def _workflow_texts(root: Path) -> list[str]:
    folder = root / ".github" / "workflows"
    if not folder.is_dir():
        return []
    paths = sorted([*folder.glob("*.yml"), *folder.glob("*.yaml")])
    return [t for t in (_read(p) for p in paths) if t is not None]


def _config_gate(root: Path) -> int | None:
    text = _read(root / "pyproject.toml")
    if text is not None:
        try:
            value = tomllib.loads(text).get("tool", {}).get("coverage", {}).get("report", {})
        except tomllib.TOMLDecodeError:
            value = {}
        gate = _as_int(value.get("fail_under") if isinstance(value, dict) else None)
        if gate is not None:
            return gate
    text = _read(root / ".coveragerc")
    if text is not None:
        parser = configparser.ConfigParser(interpolation=None)
        try:
            parser.read_string(text)
        except configparser.Error:
            return None
        return _as_int(parser.get("report", "fail_under", fallback=None))
    return None


def _as_int(value: Any) -> int | None:
    if isinstance(value, bool) or value is None:
        return None
    try:
        return int(float(str(value).strip()))
    except ValueError:
        return None


def coverage_gate(root: Path) -> int | None:
    """Return the coverage threshold, only when a workflow runs pytest with --cov."""
    runners = [t for t in _workflow_texts(root) if "pytest" in t and re.search(r"--cov\b", t)]
    if not runners:
        return None
    gate = _config_gate(root)
    if gate is not None:
        return gate
    for text in runners:
        found = re.search(r"--cov-fail-under[= ]+['\"]?(\d+)", text)
        if found:
            return int(found.group(1))
    return None
