"""GitHub REST client for the facts collector.

The client takes an injectable fetch(url) -> (status, parsed_json, headers), so tests run
offline. The token is read by get_token, used only in the Authorization header of the
default fetch, and never printed or placed in an exception message.
"""

import json
import os
import re
import subprocess
import urllib.error
import urllib.request
from collections.abc import Callable, Mapping
from typing import Any

API_ROOT = "https://api.github.com"
TIMEOUT_SECONDS = 30
USER_AGENT = "site-facts-collector"
NEXT_LINK = re.compile(r'<([^>]+)>\s*;[^,]*\brel="?next"?')
MAX_PAGES = 50

Headers = Mapping[str, str]
Fetch = Callable[[str], tuple[int, Any, Headers]]


class GitHubError(Exception):
    """A GitHub request failed. The message never contains the token."""


def get_token(
    env: Mapping[str, str] | None = None,
    runner: Callable[..., Any] = subprocess.run,
) -> str:
    """Return GITHUB_TOKEN, else the output of 'gh auth token'. Raises GitHubError without it."""
    source = os.environ if env is None else env
    token = source.get("GITHUB_TOKEN", "").strip()
    if token:
        return token
    try:
        result = runner(
            ["gh", "auth", "token"], capture_output=True, text=True, check=True, timeout=30
        )
    except (OSError, subprocess.SubprocessError):
        raise GitHubError("no GITHUB_TOKEN and 'gh auth token' failed") from None
    token = str(result.stdout).strip()
    if not token:
        raise GitHubError("no GITHUB_TOKEN and 'gh auth token' printed nothing")
    return token


def _parse_body(raw: bytes) -> Any:
    try:
        return json.loads(raw.decode("utf-8")) if raw.strip() else None
    except ValueError:
        return None


def make_fetch(token: str) -> Fetch:
    """Return a fetch function that sends the token to api.github.com only."""

    def fetch(url: str) -> tuple[int, Any, Headers]:
        if not url.startswith(API_ROOT + "/"):
            raise GitHubError("refusing to send a request outside api.github.com")
        request = urllib.request.Request(  # noqa: S310
            url,
            headers={
                "Authorization": f"Bearer {token}",
                "Accept": "application/vnd.github+json",
                "X-GitHub-Api-Version": "2022-11-28",
                "User-Agent": USER_AGENT,
            },
        )
        try:
            with urllib.request.urlopen(request, timeout=TIMEOUT_SECONDS) as response:  # noqa: S310
                return response.status, _parse_body(response.read()), dict(response.headers)
        except urllib.error.HTTPError as exc:
            return exc.code, _parse_body(exc.read()), dict(exc.headers)
        except (urllib.error.URLError, OSError, TimeoutError) as exc:
            reason = type(exc).__name__
            raise GitHubError(f"request to GitHub failed ({reason})") from None

    return fetch


def _next_url(headers: Headers) -> str | None:
    for key, value in headers.items():
        if key.lower() == "link":
            found = NEXT_LINK.search(value)
            return found.group(1) if found else None
    return None


class Client:
    def __init__(self, fetch: Fetch, owner: str) -> None:
        self.fetch = fetch
        self.owner = owner

    def _get(self, path: str) -> tuple[int, Any, Headers]:
        return self.fetch(API_ROOT + path)

    def _ok(self, path: str) -> Any:
        status, body, _ = self._get(path)
        if status != 200:
            raise GitHubError(f"GET {path} returned HTTP {status}")
        return body

    def _pages(self, path: str) -> list[Any]:
        items: list[Any] = []
        url: str | None = API_ROOT + path
        for _ in range(MAX_PAGES):
            if url is None:
                return items
            status, body, headers = self.fetch(url)
            if status != 200 or not isinstance(body, list):
                raise GitHubError(f"GET {url.removeprefix(API_ROOT)} returned HTTP {status}")
            items.extend(body)
            url = _next_url(headers)
        raise GitHubError("too many pages")

    def list_public_repos(self) -> list[dict[str, Any]]:
        """Return the owner's repositories that are neither private nor archived."""
        repos = self._pages(f"/users/{self.owner}/repos?type=owner&per_page=100")
        return [r for r in repos if not r.get("private") and not r.get("archived")]

    def repo(self, name: str) -> dict[str, Any]:
        """Return repository metadata (a fork includes its parent)."""
        body = self._ok(f"/repos/{self.owner}/{name}")
        if not isinstance(body, dict):
            raise GitHubError(f"repository {name} returned an unexpected body")
        return body

    def latest_release(self, name: str) -> dict[str, Any] | None:
        """Return the latest release, or None when the repository has none."""
        status, body, _ = self._get(f"/repos/{self.owner}/{name}/releases/latest")
        if status == 404:
            return None
        if status != 200 or not isinstance(body, dict):
            raise GitHubError(f"latest release of {name} returned HTTP {status}")
        return body

    def attested(self, name: str, digest: str) -> bool:
        """Return True when GitHub holds an attestation for the digest ('sha256:<hex>')."""
        status, body, _ = self._get(f"/repos/{self.owner}/{name}/attestations/{digest}")
        if status == 404:
            return False
        if status != 200:
            raise GitHubError(f"attestations of {name} returned HTTP {status}")
        found = body.get("attestations") if isinstance(body, dict) else None
        return bool(found)
