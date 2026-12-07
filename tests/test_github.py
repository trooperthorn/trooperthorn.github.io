"""GitHub client tests: a fake fetch serves JSON fixtures, so nothing touches the network."""

import json
import subprocess
import unittest
import urllib.error
from pathlib import Path
from unittest import mock

from sitelib import github

FIXTURES = Path(__file__).resolve().parent / "fixtures" / "github"
API = github.API_ROOT
TOKEN = "ghp_faketokenvalue1234567890"


def load(name: str):
    return json.loads((FIXTURES / name).read_text(encoding="utf-8"))


def page_url(page: int) -> str:
    return f"{API}/users/trooperthorn/repos?type=owner&per_page=100&page={page}"


class FakeFetch:
    """Maps URLs to (status, fixture name or body, headers) and records every call."""

    def __init__(self, routes: dict[str, tuple[int, object, dict[str, str]]]) -> None:
        self.routes = routes
        self.calls: list[str] = []

    def __call__(self, url: str):
        self.calls.append(url)
        status, body, headers = self.routes.get(url, (404, "not_found.json", {}))
        return status, load(body) if isinstance(body, str) else body, headers


def routes() -> dict[str, tuple[int, object, dict[str, str]]]:
    first = f"{API}/users/trooperthorn/repos?type=owner&per_page=100"
    link = f'<{page_url(2)}>; rel="next", <{page_url(2)}>; rel="last"'
    digest = "sha256:" + "1" * 64
    return {
        first: (200, "repos_page1.json", {"Link": link}),
        page_url(2): (200, "repos_page2.json", {"link": f'<{first}>; rel="prev"'}),
        f"{API}/repos/trooperthorn/ha_int_demo": (200, "repo_original.json", {}),
        f"{API}/repos/trooperthorn/ha_int_demo_fork": (200, "repo_fork.json", {}),
        f"{API}/repos/trooperthorn/ha_int_demo/releases/latest": (
            200, "release_with_assets.json", {}),
        f"{API}/repos/trooperthorn/ha_int_demo/attestations/{digest}": (
            200, "attestation_ok.json", {}),
        f"{API}/repos/trooperthorn/ha_int_empty/attestations/{digest}": (
            200, "attestation_empty.json", {}),
    }


class ClientTest(unittest.TestCase):
    def setUp(self):
        self.fetch = FakeFetch(routes())
        self.client = github.Client(self.fetch, "trooperthorn")

    def test_list_public_repos_follows_link_and_filters(self):
        names = [r["name"] for r in self.client.list_public_repos()]
        self.assertEqual(names, ["ha_int_demo", "ha_int_demo_fork", "ha_int_scratch"])
        self.assertEqual(len(self.fetch.calls), 2)
        self.assertTrue(self.fetch.calls[1].endswith("&page=2"))

    def test_list_public_repos_error_status_raises(self):
        client = github.Client(FakeFetch({}), "trooperthorn")
        with self.assertRaises(github.GitHubError):
            client.list_public_repos()

    def test_repo_original_and_fork_with_parent(self):
        original = self.client.repo("ha_int_demo")
        self.assertFalse(original["fork"])
        fork = self.client.repo("ha_int_demo_fork")
        self.assertTrue(fork["fork"])
        self.assertEqual(fork["parent"]["full_name"], "upstreamdev/demo_fork")

    def test_repo_missing_raises(self):
        with self.assertRaises(github.GitHubError):
            self.client.repo("nope")

    def test_latest_release_present_and_404(self):
        release = self.client.latest_release("ha_int_demo")
        self.assertEqual(release["tag_name"], "v1.0.0")
        self.assertIsNone(self.client.latest_release("ha_int_demo_fork"))

    def test_attested_true_false_and_empty(self):
        digest = "sha256:" + "1" * 64
        self.assertTrue(self.client.attested("ha_int_demo", digest))
        self.assertFalse(self.client.attested("ha_int_demo_fork", digest))
        self.assertFalse(self.client.attested("ha_int_empty", digest))

    def test_attested_server_error_raises(self):
        fetch = FakeFetch({f"{API}/repos/trooperthorn/x/attestations/sha256:aa": (500, {}, {})})
        with self.assertRaises(github.GitHubError):
            github.Client(fetch, "trooperthorn").attested("x", "sha256:aa")


class TokenTest(unittest.TestCase):
    def test_environment_token_wins(self):
        def runner(*args, **kwargs):
            raise AssertionError("gh must not run when GITHUB_TOKEN is set")

        self.assertEqual(github.get_token({"GITHUB_TOKEN": TOKEN}, runner), TOKEN)

    def test_gh_fallback(self):
        calls = []

        def runner(args, **kwargs):
            calls.append(args)
            return subprocess.CompletedProcess(args, 0, stdout=TOKEN + "\n")

        self.assertEqual(github.get_token({}, runner), TOKEN)
        self.assertEqual(calls, [["gh", "auth", "token"]])

    def test_failure_message_has_no_token(self):
        def runner(args, **kwargs):
            raise subprocess.CalledProcessError(1, args, stderr=TOKEN)

        with self.assertRaises(github.GitHubError) as caught:
            github.get_token({}, runner)
        self.assertNotIn(TOKEN, str(caught.exception))
        self.assertNotIn(TOKEN, repr(caught.exception))


class DefaultFetchTest(unittest.TestCase):
    def test_sends_header_and_timeout(self):
        response = mock.MagicMock()
        response.__enter__.return_value = response
        response.status = 200
        response.read.return_value = b'{"ok": true}'
        response.headers = {"Link": "x"}
        with mock.patch("sitelib.github.urllib.request.urlopen", return_value=response) as opened:
            status, body, headers = github.make_fetch(TOKEN)(API + "/rate_limit")
        request = opened.call_args.args[0]
        self.assertEqual(request.get_header("Authorization"), f"Bearer {TOKEN}")
        self.assertEqual(opened.call_args.kwargs["timeout"], 30)
        self.assertEqual((status, body, headers), (200, {"ok": True}, {"Link": "x"}))

    def test_http_error_returns_status(self):
        error = urllib.error.HTTPError(API + "/x", 404, "Not Found", {}, None)
        error.read = lambda: b'{"message": "Not Found"}'
        with mock.patch("sitelib.github.urllib.request.urlopen", side_effect=error):
            status, body, _ = github.make_fetch(TOKEN)(API + "/x")
        self.assertEqual((status, body), (404, {"message": "Not Found"}))

    def test_network_error_message_has_no_token_or_url(self):
        failure = urllib.error.URLError(f"cannot reach {TOKEN}")
        with mock.patch("sitelib.github.urllib.request.urlopen", side_effect=failure):
            with self.assertRaises(github.GitHubError) as caught:
                github.make_fetch(TOKEN)(API + "/x")
        self.assertNotIn(TOKEN, str(caught.exception))
        self.assertIsNone(caught.exception.__cause__)

    def test_refuses_other_hosts(self):
        with mock.patch("sitelib.github.urllib.request.urlopen") as opened:
            with self.assertRaises(github.GitHubError):
                github.make_fetch(TOKEN)("https://example.invalid/steal")
        opened.assert_not_called()


if __name__ == "__main__":
    unittest.main()
