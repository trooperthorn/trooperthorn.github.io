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

from sitelib.content import path_error
from sitelib.problems import Problem

SKIP_DIRS = frozenset(
    {".git", "node_modules", "__pycache__", "venv", "dist", "build", "coverage", "vendor"}
)
JS_SUFFIXES = (".ts", ".tsx", ".js", ".mjs", ".cjs", ".jsx")
JS_TEST_NAMES = tuple(f".{kind}{suffix}" for kind in ("test", "spec") for suffix in JS_SUFFIXES)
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


def _walk(
    root: Path, skip: frozenset[str] = SKIP_DIRS, skip_hidden: bool = False
) -> list[Path]:
    """Return every file under root, sorted, without descending into the skip folders.

    With skip_hidden, folders whose name starts with a dot are skipped too.
    """
    found: list[Path] = []
    for child in sorted(root.iterdir(), key=lambda p: p.name):
        if child.is_dir():
            hidden = skip_hidden and child.name.startswith(".")
            if child.name not in skip and not hidden and not child.is_symlink():
                found.extend(_walk(child, skip, skip_hidden))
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


def _is_py_test(root: Path, path: Path) -> bool:
    if path.name.startswith("test_") or path.stem.endswith("_test"):
        return True
    return _in_dir(root, path, lambda n: n.startswith("tests"))


def _count_py_file(path: Path) -> int | None:
    text = _read(path)
    if text is None:
        return None
    try:
        return _count_python(text)
    except (SyntaxError, ValueError, RecursionError):
        return None


def count_python_tests(root: Path, files: list[Path]) -> tuple[int, int, int]:
    """Return (files with tests, test functions, skipped files) for Python test files."""
    n_files = n_funcs = skipped = 0
    for path in files:
        if path.suffix != ".py" or not _is_py_test(root, path):
            continue
        count = _count_py_file(path)
        if count is None:
            skipped += 1
        elif count:
            n_files += 1
            n_funcs += count
    return n_files, n_funcs, skipped


def count_js_tests(root: Path, files: list[Path]) -> tuple[int, int, int]:
    """Return (files with tests, test calls, skipped files) for JavaScript and TypeScript."""
    n_files = n_funcs = skipped = 0
    for path in files:
        if not _is_js_test(root, path):
            continue
        text = _read(path)
        if text is None:
            skipped += 1
            continue
        count = len(TS_CALL.findall(text))
        if count:
            n_files += 1
            n_funcs += count
    return n_files, n_funcs, skipped


def count_tests(root: Path) -> dict[str, Any]:
    """Count test functions: {method, files, functions, skipped}; method is None if no tests."""
    files = _walk(root, skip_hidden=True)
    py_files, py_funcs, py_skipped = count_python_tests(root, files)
    js_files, js_funcs, js_skipped = count_js_tests(root, files)
    methods = []
    if py_files:
        methods.append("python-ast")
    if js_files:
        methods.append("js-regex")
    return {
        "method": "+".join(methods) or None,
        "files": py_files + js_files,
        "functions": py_funcs + js_funcs,
        "skipped": py_skipped + js_skipped,
    }


def _is_js_test(root: Path, path: Path) -> bool:
    if path.name.endswith(JS_TEST_NAMES):
        return True
    in_test_dir = _in_dir(root, path, lambda n: n in ("test", "tests", "__tests__"))
    return in_test_dir and path.suffix in JS_SUFFIXES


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


USES_LINE = re.compile(r"^\s*(?:-\s*)?uses:\s*['\"]?([^\s'\"]+)")
SHA_REF = re.compile(r"@[0-9a-f]{40}$")
GRYPE_FAIL_ON = re.compile(r"\bgrype\b[^\n]*(?:--fail-on|\s-f)\b")
ATTEST_USES = ("actions/attest-build-provenance@", "actions/attest@")
GH_ATTEST_VERIFY = re.compile(r"\bgh\s+attestation\s+verify\b")


def _attests(text: str) -> bool:
    """True when a workflow uses a provenance attest action or runs gh attestation verify."""
    for line in text.splitlines():
        match = USES_LINE.match(line)
        if match and match.group(1).startswith(ATTEST_USES):
            return True
        if GH_ATTEST_VERIFY.search(line):
            return True
    return False


def _workflow_files(root: Path) -> list[Path]:
    folder = root / ".github" / "workflows"
    if not folder.is_dir():
        return []
    return sorted([*folder.glob("*.yml"), *folder.glob("*.yaml")], key=lambda p: p.name)


def workflows(root: Path) -> list[str]:
    """Return the sorted file names under .github/workflows (.yml and .yaml)."""
    return [p.name for p in _workflow_files(root)]


def _uncommented(text: str) -> str:
    return "\n".join(_strip_comment(line) for line in text.splitlines())


def _uses_refs(text: str) -> list[str]:
    refs = (USES_LINE.match(line) for line in text.splitlines())
    remote = (m.group(1) for m in refs if m)
    return [ref for ref in remote if not ref.startswith(("./", "docker://"))]


def _pinned(texts: list[str]) -> bool | None:
    if not texts:
        return None
    refs = [ref for text in texts for ref in _uses_refs(text)]
    return all(SHA_REF.search(ref) for ref in refs)


def _grype_gate(text: str) -> bool:
    if "anchore/scan-action" in text:
        return re.search(r"fail-build:\s*['\"]?false", text) is None
    return GRYPE_FAIL_ON.search(text) is not None


def _file_exists(root: Path, names: tuple[str, ...]) -> bool:
    return any((root / name).is_file() for name in names)


def controls(root: Path) -> dict[str, bool | None]:
    """Return the supply-chain controls found in workflow files and root documents."""
    texts = [_uncommented(t) for t in _workflow_texts(root)]
    joined = "\n".join(texts)
    return {
        "actions_sha_pinned": _pinned(texts),
        "dependabot": _file_exists(
            root, (".github/dependabot.yml", ".github/dependabot.yaml")
        ),
        "codeql": "codeql-action/analyze" in joined,
        "bandit": re.search(r"\bbandit\b", joined) is not None,
        "grype_gate": any(_grype_gate(t) for t in texts),
        "sbom": "anchore/sbom-action" in joined or "spdx" in joined.lower(),
        "attestation": any(_attests(t) for t in texts),
        "security_md": _file_exists(root, ("SECURITY.md", ".github/SECURITY.md")),
    }


def _decorator_name(node: ast.expr) -> str | None:
    if isinstance(node, ast.Call):
        node = node.func
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        return node.attr
    return None


def _count_decorated(tree: ast.AST, arg: str) -> int:
    functions = (n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef | ast.AsyncFunctionDef))
    return sum(any(_decorator_name(d) == arg for d in f.decorator_list) for f in functions)


def _count_calls(tree: ast.AST, arg: str) -> int:
    calls = (n for n in ast.walk(tree) if isinstance(n, ast.Call))
    return sum(_decorator_name(c) == arg for c in calls)


def _probe_value(method: str, text: str, arg: str) -> int:
    if method == "regex_count":
        return len(re.findall(arg, text))
    if method == "literal_count":
        return text.count(arg)
    tree = ast.parse(text)
    return _count_decorated(tree, arg) if method == "ast_decorated" else _count_calls(tree, arg)


PROBE_METHODS = ("ast_decorated", "ast_call_count", "regex_count", "literal_count")


def _run_probe(root: Path, probe: dict[str, Any]) -> tuple[int | None, str | None]:
    """Return (value, None) or (None, reason)."""
    path, method, arg = probe.get("path"), probe.get("method"), probe.get("arg")
    if not isinstance(path, str) or not isinstance(arg, str) or arg == "":
        return None, "probe needs a string path and a non-empty string arg"
    if method not in PROBE_METHODS:
        return None, f"unknown method {method!r}"
    reason = path_error(path)
    if reason:
        return None, reason
    text = _read(root / path)
    if text is None:
        return None, f"file {path} is missing or not text"
    try:
        return _probe_value(method, text, arg), None
    except (SyntaxError, ValueError, RecursionError):
        return None, f"{path} cannot be parsed for {method}"
    except re.error as exc:
        return None, f"bad regular expression: {exc}"


def probes(root: Path, probe_list: list[dict[str, Any]]) -> tuple[dict[str, int], list[Problem]]:
    """Evaluate probes: ({id: count}, problems); a failed probe has no value and a PROBE problem."""
    values: dict[str, int] = {}
    problems: list[Problem] = []
    for probe in probe_list:
        value, reason = _run_probe(root, probe)
        if value is None:
            file = str(probe.get("path", ""))
            problems.append(Problem("PROBE", file, f"probe {probe.get('id')}: {reason}"))
        else:
            values[str(probe.get("id"))] = value
    return values, problems


def paths_exist(root: Path, paths: list[str]) -> dict[str, bool]:
    """Map each path to whether it exists under root; invalid paths are False."""
    base = root.resolve()
    result: dict[str, bool] = {}
    for rel in paths:
        found = False
        if path_error(rel) is None:
            target = (root / rel).resolve()
            found = target.is_relative_to(base) and target.exists()
        result[rel] = found
    return result


_FENCE = re.compile(r"^ {0,3}(`{3,}|~{3,})")
_ATX = re.compile(r"^ {0,3}#{1,6}(?:[ \t]+(.*?))?[ \t]*$")
_ATX_CLOSE = re.compile(r"[ \t]+#+$")
_MD_LINK = re.compile(r"\[([^\]]*)\]\([^)]*\)")


def heading_slug(text: str) -> str:
    """GitHub's anchor for heading text, before any duplicate suffix is added."""
    text = _MD_LINK.sub(r"\1", text).lower()
    kept = [c for c in text if c.isalnum() or c in " -_"]
    return "".join(kept).replace(" ", "-")


def _heading_texts(text: str) -> list[str]:
    """The text of every ATX heading outside fenced code blocks, in document order."""
    found: list[str] = []
    fence = ""
    for line in text.splitlines():
        opener = _FENCE.match(line)
        if fence:
            marker = opener.group(1) if opener else ""
            closes = marker[:1] == fence[0] and len(marker) >= len(fence)
            if closes and not line.strip().lstrip(fence[0]):
                fence = ""
            continue
        if opener:
            fence = opener.group(1)
            continue
        match = _ATX.match(line)
        if match:
            found.append(_ATX_CLOSE.sub("", match.group(1) or ""))
    return found


def heading_slugs(text: str) -> list[str]:
    """Sorted unique anchors for the headings of a Markdown file; repeats get -1, -2 suffixes."""
    used: set[str] = set()
    counts: dict[str, int] = {}
    for heading in _heading_texts(text):
        base = heading_slug(heading)
        slug = base
        while slug in used:
            counts[base] = counts.get(base, 0) + 1
            slug = f"{base}-{counts[base]}"
        used.add(slug)
    return sorted(used)


def headings(root: Path, paths: list[str]) -> dict[str, list[str]]:
    """Map each readable Markdown path to its heading anchors; others are left out."""
    result: dict[str, list[str]] = {}
    for rel in sorted(set(paths)):
        if path_error(rel) is not None:
            continue
        text = _read(root / rel)
        if text is not None:
            result[rel] = heading_slugs(text)
    return result


def _blob_url(repo: str, sha: str, path: str, start: int, end: int) -> str:
    frag = f"#L{start}" if start == end else f"#L{start}-L{end}"
    return f"https://github.com/trooperthorn/{repo}/blob/{sha}/{path}{frag}"


def _enclosing(tree: ast.Module, line: int) -> tuple[int, int] | None:
    """Return the innermost def or class range containing line."""
    best: tuple[int, int] | None = None
    kinds = ast.FunctionDef | ast.AsyncFunctionDef | ast.ClassDef
    for node in ast.walk(tree):
        end = getattr(node, "end_lineno", None)
        if isinstance(node, kinds) and end is not None and node.lineno <= line <= end:
            if best is None or node.lineno >= best[0]:
                best = (node.lineno, end)
    return best


def _line_of(text: str, index: int) -> int:
    return text.count("\n", 0, index) + 1


def _code_range(path: str, text: str, anchor: str) -> tuple[int, int] | str:
    count = text.count(anchor)
    if count != 1:
        return f"anchor {anchor!r} occurs {count} times in {path}, expected exactly once"
    line = _line_of(text, text.index(anchor))
    if path.endswith(".py"):
        try:
            found = _enclosing(ast.parse(text), line)
        except (SyntaxError, ValueError, RecursionError):
            found = None
        if found:
            return found
    return line, line


def _line_comment_start(prefix: str) -> bool:
    """True when prefix holds a // outside any quoted string on that line."""
    quote = ""
    i = 0
    while i < len(prefix):
        char = prefix[i]
        if quote:
            if char == "\\":
                i += 1
            elif char == quote:
                quote = ""
        elif char in "'\"`":
            quote = char
        elif prefix.startswith("//", i):
            return True
        i += 1
    return False


def _in_js_comment(text: str, index: int) -> bool:
    prefix = text[text.rfind("\n", 0, index) + 1 : index]
    return _line_comment_start(prefix) or prefix.lstrip().startswith(("*", "/*"))


def _js_test_matches(text: str, name: str) -> list[int]:
    escaped = re.escape(name)
    quoted = rf"(['\"]){escaped}\1"
    if "${" not in name and "`" not in name:
        quoted = rf"(?:{quoted}|`{escaped}`)"
    pattern = re.compile(rf"(?<![\w.$])(?:it|test)\s*(?:\.\w+\s*)?\(\s*{quoted}")
    return [m.start() for m in pattern.finditer(text) if not _in_js_comment(text, m.start())]


def _js_test_range(path: str, text: str, name: str) -> tuple[int, int] | str:
    found = _js_test_matches(text, name)
    if not found:
        return f"test {name!r} not found in {path}"
    if len(found) > 1:
        return f"test {name!r} occurs {len(found)} times in {path}, expected exactly once"
    line = _line_of(text, found[0])
    return line, line


def _test_range(path: str, text: str, name: str) -> tuple[int, int] | str:
    if path.endswith(JS_SUFFIXES):
        return _js_test_range(path, text, name)
    if not path.endswith(".py"):
        allowed = ", ".join((".py", *JS_SUFFIXES))
        return f"test file {path} must end in one of: {allowed}"
    pattern = re.compile(
        rf"^[ \t]*(?:async\s+)?def\s+{re.escape(name)}\s*\(", re.MULTILINE
    )
    match = pattern.search(text)
    if not match:
        return f"test {name!r} not found in {path}"
    first = _line_of(text, match.start())
    return _py_def_range(text, first) or (first, first)


def _py_def_range(text: str, line: int) -> tuple[int, int] | None:
    try:
        tree = ast.parse(text)
    except (SyntaxError, ValueError, RecursionError):
        return None
    for node in ast.walk(tree):
        if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef) and node.lineno == line:
            return node.lineno, node.end_lineno or node.lineno
    return None


def _resolve_anchor(root: Path, ref: Any, kind: str) -> tuple[str, tuple[int, int] | str]:
    """Return (path, range or error message) for a code or test reference."""
    path = ref.get("path") if isinstance(ref, dict) else None
    key = ref.get("anchor" if kind == "code" else "name") if isinstance(ref, dict) else None
    if not isinstance(path, str) or not isinstance(key, str) or not key:
        return str(path or ""), f"{kind} reference needs a path and a non-empty {kind} key"
    reason = path_error(path)
    if reason:
        return path, reason
    text = _read(root / path)
    if text is None:
        return path, f"file {path} is missing or not text"
    return path, (_code_range(path, text, key) if kind == "code" else _test_range(path, text, key))


def anchors(
    root: Path, repo: str, sha: str, claims: list[dict[str, Any]]
) -> tuple[dict[str, dict[str, Any]], list[Problem]]:
    """Resolve claim anchors to {path, start, end, url}, keyed '<id>.code' and '<id>.test'."""
    found: dict[str, dict[str, Any]] = {}
    problems: list[Problem] = []
    for claim in claims:
        for kind in ("code", "test"):
            if kind not in claim:
                continue
            key = f"{claim.get('id')}.{kind}"
            path, result = _resolve_anchor(root, claim[kind], kind)
            if isinstance(result, str):
                problems.append(Problem("ANCHOR", path, f"{key}: {result}"))
                continue
            start, end = result
            found[key] = {
                "path": path,
                "start": start,
                "end": end,
                "url": _blob_url(repo, sha, path, start, end),
            }
    return found, problems


MAX_SCAN_BYTES = 2 * 1024 * 1024
VENDOR_SUFFIXES = (".exe", ".msi", ".dll")
_OCTET = r"(?:25[0-5]|2[0-4]\d|1\d\d|[1-9]?\d)"
_LEAD = r"(?<![\w.])"
HYGIENE_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("rfc1918", re.compile(
        rf"{_LEAD}(?:10(?:\.{_OCTET}){{3}}|172\.(?:1[6-9]|2\d|3[01])(?:\.{_OCTET}){{2}}|"
        rf"192\.168(?:\.{_OCTET}){{2}})(?![\w]|\.\d)"
    )),
    ("cgnat", re.compile(
        rf"{_LEAD}100\.(?:6[4-9]|[7-9]\d|1[01]\d|12[0-7])(?:\.{_OCTET}){{2}}(?![\w]|\.\d)"
    )),
    ("link_local", re.compile(rf"{_LEAD}169\.254(?:\.{_OCTET}){{2}}(?![\w]|\.\d)")),
    ("ula", re.compile(r"(?<![0-9a-f:])f[cd][0-9a-f]{2}(?::[0-9a-f]{0,4}){2,7}(?![0-9a-f])", re.I)),
)
INTERNAL_HOST = re.compile(
    r"(?<![\w.-])((?:[a-z0-9][a-z0-9-]*\.)+(?:local|lan|internal|home\.arpa))(?![\w-]|\.\w)", re.I
)


def _internal_host_hit(text: str) -> bool:
    return any(m.group(1).lower() != "homeassistant.local" for m in INTERNAL_HOST.finditer(text))


def _text_rules(text: str) -> list[str]:
    rules = [name for name, pattern in HYGIENE_PATTERNS if pattern.search(text)]
    if _internal_host_hit(text):
        rules.append("internal_host")
    return rules


def _scan_text(path: Path) -> str | None:
    try:
        if path.stat().st_size > MAX_SCAN_BYTES:
            return None
        data = path.read_bytes()
    except OSError:
        return None
    if b"\0" in data:
        return None
    try:
        return data.decode("utf-8")
    except UnicodeDecodeError:
        return None


def hygiene(root: Path) -> list[dict[str, str]]:
    """Return sorted unique [{rule, path}] findings; the matched text is never kept."""
    found: set[tuple[str, str]] = set()
    for path in _walk(root, frozenset({".git"})):
        rel = path.relative_to(root).as_posix()
        if path.suffix.lower() in VENDOR_SUFFIXES:
            found.add(("vendor_binary", rel))
        text = _scan_text(path)
        if text is not None:
            found.update((rule, rel) for rule in _text_rules(text))
    return [{"rule": rule, "path": rel} for rule, rel in sorted(found, key=lambda t: (t[1], t[0]))]


COPYRIGHT = re.compile(
    r"^\s*Copyright\s*(?:\(c\)|\u00a9)\s*\d{4}(?:\s*-\s*\d{4})?,?\s+(\S.*?)\s*$", re.I | re.M
)


LICENSE_TEXT_HOLDERS = ("free software foundation",)


def license_holders(root: Path) -> list[str]:
    """Unique holders from 'Copyright (c) YEAR[-YEAR] NAME' lines in LICENSE and NOTICE.

    The first of LICENSE and LICENSE.md that exists is read, then the first of NOTICE and
    NOTICE.md. Holders that belong to the licence text itself (the GPL's own copyright
    line) are dropped.
    """
    found: list[str] = []
    for names in (("LICENSE", "LICENSE.md"), ("NOTICE", "NOTICE.md")):
        for name in names:
            text = _read(root / name)
            if text is not None:
                found += COPYRIGHT.findall(text)
                break
    kept = [h for h in found if not h.lower().startswith(LICENSE_TEXT_HOLDERS)]
    return list(dict.fromkeys(kept))
