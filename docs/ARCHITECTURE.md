# Architecture

This repository builds https://trooperthorn.github.io, a portfolio of Sean T.
Martinez's Home Assistant integrations, apps, dashboard cards and fork
improvements, and the security engineering behind them. It is read by two
audiences: a hiring manager who gives the first screen about a minute, and a
security engineer who will click every claim. The design rule that follows from
the second audience is simple: **no number or security claim on the site is
typed by hand.** Numbers come from the public repositories through a collector,
and each security claim links to the code and the test that back it, at a
pinned commit.

## Principles

1. **Python standard library only.** `tomllib`, `json`, `ast`, `re`, `hashlib`,
   `html`, `string`, `subprocess`, `urllib`, `tempfile`, `pathlib`. No
   `requirements.txt`, no third-party packages, Python 3.14.
2. **The collector is the only network stage.** `tools/collect.py` talks to
   GitHub. `check.py` and `build.py` are offline and read only `content/`,
   `data/`, `templates/` and `static/`.
3. **Facts come from public GitHub, never from local clones.** Sean's machine has
   clones with unpushed branches and uncommitted work. The collector clones the
   public default branch into a temporary folder outside every repository.
4. **Deterministic output.** The same inputs produce byte-identical `dist/`.
   Sorted keys, sorted lists, no timestamps other than `collected_at` from
   `facts.json`, LF line endings everywhere (`newline="\n"`), UTF-8.
5. **No JavaScript on the site.** Static HTML and CSS only, so the Content
   Security Policy can be `default-src 'none'`.
6. **Honest labels.** Every security claim has one status from the vocabulary
   below. Untested is never Enforced.
7. **House style for every committed file and every rendered page:** complete
   sentences; explain why; no em dash characters (U+2014) or their HTML
   entities; no attribution footers, generator notices or AI model names in site
   content or output; sanitized examples (no private IP addresses, internal host
   names or credentials).
8. **Tests never touch the network.** Git behaviour is tested against temporary
   repositories created by the test; GitHub API behaviour is tested through an
   injected fetch function and JSON fixtures in `tests/fixtures/`.

## Repository layout

```
content/
  site.toml              person, contact, AI disclosure mode, copy, expertise, career
  excluded.toml          public repos deliberately not shown, with a reason
  projects/<slug>.toml   one file per shown project
data/
  facts.json             written by collect.py, committed
  images/<repo>/<file>   reviewed screenshots copied by collect.py
templates/               string.Template HTML skeletons
static/
  site.css  print.css  favicon.svg   (favicon-192.png and apple-touch-icon.png are generated at build)
  og-card.png  IMAGES.LOCK   (the share card and its sha256 lock; source is docs/og-card.svg)
  fonts/                 self-hosted WOFF2, OFL.txt, LOCK (sha256 per file);
                         OFL.txt is skipped by the post-build text rules
tools/
  collect.py  check.py  build.py  drift.py
  authors.toml           commit-author classification patterns
  sitelib/               shared modules (schema, tokens, markup, etc.)
tests/
  __init__.py            puts tools/ on sys.path
  fixtures/              fixture content, facts, API JSON, dist trees
  test_*.py
dist/                    build output, never committed (.gitignore)
.github/workflows/       ci.yml  deploy.yml  refresh.yml
.github/dependabot.yml   weekly updates for the action pins and the lint pin
.github/ruff-requirements.txt  ruff for CI lint, pinned by version and hash
```

Scripts are run as `python tools/<name>.py`; Python puts `tools/` on `sys.path`,
so they import shared code with `import sitelib.<module>`. Tests import the same
way because `tests/__init__.py` inserts the `tools/` folder into `sys.path`.

Test command (works from any folder):

```
python -m unittest discover -s C:/Users/sean.LAB/repos/trooperthorn.github.io/tests -t C:/Users/sean.LAB/repos/trooperthorn.github.io
```

Lint: `ruff check C:/Users/sean.LAB/repos/trooperthorn.github.io` (configured in
`pyproject.toml`, which exists only for tool configuration).

## Content schema

TOML. Unknown keys are an error. Paths are repository-relative with forward
slashes. Repository names are bare names under the `trooperthorn` owner, for
example `ha_Int_soc`, matching GitHub's case exactly.

### `content/site.toml`

```toml
[person]
name = "Sean T. Martinez"
handle = "trooperthorn"
role = "Senior Solutions Architect"
site_url = "https://trooperthorn.github.io"
site_repo = "trooperthorn.github.io"
field = "identity and PKI"     # optional; the career line field (default: technology)
focus = ["PKI", "Zero Trust"]  # optional; `knowsAbout` metadata, not shown as text

[contact]
linkedin = "__SET_ME__"        # deploy sentinel until Sean supplies it
email = "__SET_ME__"
github = "https://github.com/trooperthorn/"  # optional; trailing slash required (markup.link_allowed)

[ai]
disclosure = "process"         # process | summary | off

[copy]
home_title = "..."             # optional; home <title>, og:title (default: name, role)
home_description = "..."       # optional; home meta description (default: built-in line)
claims_intro = "..."           # optional; lead paragraph of the home claims section (none when absent)
pitch = "..."                  # first-screen paragraph
leadership = "..."             # optional; one plain sentence on the cover, marked self-reported
statement = "..."              # optional; one plain sentence under the role on the cover
risk_intro = "..."             # optional; lead paragraph of the home risk decisions section
work_intro = "..."             # optional; lead paragraph of the home work section
how_i_build = "..."            # AI and process paragraph
about = ["paragraph", "..."]
method = [                     # method.html spec list, one { term, text } table per entry
  { term = "...", text = "..." },   # term: plain (esc() only); text: prose (tokens, inline markup)
]

[headings]                     # statement headings, all six required
work = "..."                   # keys: work, claims, how, everything, about, contact

[verification]                 # optional; search console tokens (meta tag method)
google = "..."                 # optional; letters, digits, dash, underscore only
bing = "..."                   # optional; same character set

[security]                     # optional; unknown keys are SCHEMA problems
private_reporting = true       # optional bool, default false; set it only after GitHub private
                               # vulnerability reporting is enabled on the site repository.
                               # true: build writes .well-known/security.txt and security.html
                               # gets the #disclosure section; false or absent: neither

[expertise]                    # optional; unknown keys are SCHEMA problems
domains = ["..."]              # optional strlists; each is also prose, so the
frameworks = ["..."]           # BARE-NUMBER and EM-DASH rules scan them
sectors = ["..."]
talks = ["..."]                # topics only: no venues, dates or counts

[[career]]                     # self-reported; the only place number words and
role = "..."                   # bare numbers are allowed outside tokens
org = "..."
from = 2003
to = 2010                      # optional; omitted means present
note = "..."                   # optional
```

### `content/projects/<slug>.toml`

The file stem is the slug (lower-case letters, digits, dashes).

| Key | Type | Required | Meaning |
|---|---|---|---|
| `repo` | string | yes | Repository name under `trooperthorn`. |
| `title` | string | yes | Display name; the page's `h1`. |
| `page_title` | plain | no | The project page's `<title>` and `og:title` (the owner's name is still added once); falls back to `title`. No em dash. |
| `description` | plain | no | The project page's meta description and `og:description`, escaped as text; falls back to `summary`. At most 160 characters (`DESCRIPTION-LENGTH`). |
| `kind` | enum | yes | `integration`, `app`, `card`, `analysis`, `docs`. |
| `origin` | enum | yes | `original`, `fork` (GitHub fork with a parent), `rework` (derived from code without a GitHub parent, for example a copy of a core integration). |
| `upstream_ref` | string | for `rework` | Prose naming what it was derived from, for example "Home Assistant core `cast` at 2026.9.2". |
| `tier` | enum | yes | `featured`, `table`, `footnote`. |
| `order` | int | yes | Sort order within its tier. |
| `group` | enum | for `table` | `integrations`, `apps`, `cards`, `forks`, `analysis`. |
| `summary` | string | yes | One sentence: what it does. |
| `problem` | string | featured | Two or three plain sentences for a hiring manager. |
| `why` | string | featured | One sentence: why it matters (index row). |
| `discipline` | string | no | The security discipline the project shows, as a short plain label on the index and `/projects/`. |
| `built` | list of string | featured | "What I built": mechanisms, not adjectives. |
| `known_limits` | list of string | featured | Required and non-empty for featured projects. |
| `transports` | list of table | no | `{kind, to, label?, aux?}`; see Trust-boundary diagram. |
| `docs` | list of table | no | `{label, path, record?}` links for "Read the code"; `record = true` also lists the document under Governance records on the index. |
| `decisions` | list of table | no | `{label, path, anchor?}` links into decision records. |
| `promote` | table | no | `{when_paths = [...], replaces = "<slug>"}`: becomes featured, taking the named project's slot, once every path exists at the pinned SHA. |
| `probe` | list of table | no | Derived counts; see below. |
| `claim` | list of table | no | Security claims; see below. |
| `image` | list of table | no | `{path, alt, sha256, reviewed}` reviewed screenshots. |
| `headings` | table | for `featured` and promoted | Statement headings for the section `<h2>`s; see below. |

`[headings]` (project) takes the string keys `problem`, `built`, `claims`,
`limits`, `decisions` and `evidence`; `[headings]` in `site.toml` takes `work`,
`claims`, `how`, `everything`, `about` and `contact`, plus the optional `approach` (the
risk decisions), `private` (the private list on `/projects/`) and `writing` (the governance
records on the index; with no key that list is omitted). Unknown keys and non-string
values are `SCHEMA` problems, and so are a link and an em dash in a heading. A
`featured` or promoted (`promote`) project must have `problem`, `built`, `claims`,
`limits` and `evidence`, plus `decisions` when it lists decisions, and `site.toml` must
have all six; a missing required heading is a `SCHEMA` problem. A heading is a
sentence-case statement of the point of its section, at most about 70 characters (the home
page statements approved in D10 run to about 105; the real-content test caps them at 110),
with no digits (counts and versions belong in the section body), no question mark and
no marketing words; the `claims` heading must be true of the claim statuses on that page. It is
prose: it may hold `code`, is rendered through the prose markup, and is checked by the
bare-number and em dash rules like any prose field. A section uses its content heading
when present, otherwise its current label (a safety net that schema-valid content never
reaches).
Section ids and `<h2>` ids do not change. The fixed headings (security and method
pages, and the project Screenshots, Credit and Read the code sections) are
sentence-case statements written in `render_policy.py` and `render_project.py`; the
Evidence default is overridden by the required `evidence` heading.

Transport kinds: `serial`, `ble`, `lan_tcp`, `lan_udp`, `cloud_https`,
`internal`. `to` is the far end (for example "Elk-M1 panel"). `aux = true` marks
an edge that the manifest's `iot_class` would not imply, such as HA SOC calling
the NVD API or Phyn controlling its valve over the LAN while its manifest says
`cloud_push`. The diagram tags such a transport "optional".

Probe: `{id, path, method, arg}` where `method` is one of

- `ast_decorated`: number of functions in `path` decorated with a decorator whose
  name (or call name) is `arg`.
- `ast_call_count`: number of calls to a function named `arg` in `path`.
- `regex_count`: number of matches of the regular expression `arg` in `path`.
- `literal_count`: number of occurrences of the literal string `arg` in `path`.

Claim: `{id, control, status, text, brief?, code?, test?, scope?, verify?, rank?}`

- `control`: `access`, `audit`, `secrets`, `input`, `transport`, `supply_chain`.
- `status`: see the vocabulary below.
- `code`: `{path, anchor}`; `anchor` is a literal string that must occur exactly
  once in the file at the pinned SHA. For Python files the linked line range is
  the enclosing function or class (from `ast` `end_lineno`); otherwise it is the
  matching line.
- `test`: `{path, name}`; `name` is a Python test function (`def name(` or
  `async def name(`) or a TypeScript test title (`it("name"` or `test("name"`,
  either quote style).
- `scope`: required for `advisory` and `intent`; states the limit of the claim.
- `verify`: required for `unverified`; states how it would be verified.
- `brief`: optional shorter wording of `text` for the index, which shows ranked claims only;
  the register and the project page always show `text`. It must not claim more than `text`.
- `rank`: optional 1 to 5; ranked `enforced` claims appear on the index. Only
  `enforced` claims may carry a rank, and each rank is used by at most one claim
  across all projects. A rank on any other status, or a rank shared by two claims,
  is a `SCHEMA` problem; the duplicate message names every file that uses the rank.

### Status vocabulary

| Status | Meaning |
|---|---|
| `enforced` | A code path refuses or performs the action, and a named test asserts it. Both resolve at the pinned SHA. |
| `best_effort` | Enforced where the platform allows; not guaranteed. |
| `cosmetic` | Changes only what a UI renders; an API caller can bypass it. |
| `advisory` | Produces findings for a person; never blocks. |
| `intent` | Documented design or analysis that no code enforces. |
| `unverified` | Implemented or claimed, but untested or not exercised in the target environment. |

Rendering (`static/site.css`): `.status` is a bordered inline tag (`inline-flex`, Plex Mono
at weight 400, 0.75rem, uppercase, 0.06em tracking, 1px `currentColor` border, no
background). The shape drawn by `.status::before` and the colour tokens are unchanged.
`.row .meta .num` uses `--ink` at weight 600. Links that wrap code (`a:has(> code)`) and
links in `dl.evidence dd` use `text-underline-offset: 0.32em` so underscores stay legible.

Loading is `content.load_content(root)`, which returns
`({"site", "projects", "excluded"}, problems)` and never raises on bad content:
each violation is a `SCHEMA` problem (`<RULE> <file>: <message>`) naming the
file relative to the root. A file stem that is not a slug, a missing file and
unparseable TOML are also `SCHEMA` problems. Tier rules (`featured` needs
`problem`, `why`, `built`, `known_limits`; `table` needs `group`; `rework` needs
`upstream_ref`) always run alongside the key and type checks, so one mistake can
yield more than one problem (a misspelled `why` is an unknown key and a missing
`why`). Path fields (`docs`, `decisions`, claim `code` and `test`, `promote.when_paths`,
`image`) must be relative with forward slashes, no `..` segment and no drive
letter. `content.prose_fields(site, projects)` yields `(file, field_path, text)`
for every prose field, including the `[expertise]` lists; `[[career]]` and
`[verification]` are not prose.

`[verification]` is an optional top-level table (not under `[copy]`, so token digits
never reach the `BARE-NUMBER` scan) with the optional keys `google` and `bing`. Each is
a string matching `[A-Za-z0-9_-]+`; an unknown key or any other character is a `SCHEMA`
problem. `content/site.toml` has no such table yet. To add a token: in Google Search
Console add the URL-prefix property for `person.site_url`, choose the HTML tag
verification method, copy only the `content` value of the
`google-site-verification` meta into `google`; for Bing Webmaster Tools copy the
`content` value of the `msvalidate.01` meta into `bing` (or import the verified Google
property). Use the meta tag method only: a verification HTML file in `dist` would fail
`HTML-BASICS`. Then rebuild and deploy; the tags appear on `index.html` only.

`[[leadership]]` is an optional list of `{area, text}` rows, both plain text. They are
self-reported career facts, so they render in Experience, under the self-reported note;
`copy.leadership` repeats them as one sentence on the cover, with the self-reported mark. Write only what Sean
has confirmed; as of the first version that is program or budget ownership, executive or
board briefing, and leading audits or incidents, and not leading people.

`[[risk]]` is an optional list of risk decisions: `{risk, decision, treatment, remains,
project, claim?}`. `decision` is `avoid`, `reduce`, `transfer` or `accept`; the other text
fields are prose. The evidence cell links the named claim in the security register with its
status, or the project's known limits when no claim is named. `RISK-LINK` checks both.

`[[private]]` is an optional list of private repositories that Sean describes:
`{slug, title, description, summary, purpose, features}`. Each gets
`/projects/<slug>.html`, an entry in the sitemap, and a mention on the home page and
`/projects/`. The page says that nothing on it can be checked. A private entry has no
repository name, link, claim, status or count (its fields are plain text, so `SCHEMA` refuses a
link or a token), and `facts.json` never holds it. Its slug
must not be a project's slug.

### `content/excluded.toml`

```toml
[[repo]]
name = "ha_int_BTSensors"
reason = "scaffold"
```

Reasons: `scaffold`, `not-ready`, `untested`, `unverified`, `sanitize`,
`auth-bypass`, `trivial-fork`, `library-fork`, `reference-clone`, `non-ha`,
`self`, `upstream-mirror`, `docs-only`, `not-reviewed`. Only public repositories may appear
here; the name of a private repository never appears in the site repository (a `[[private]]`
entry gives a title and a description, not the repository name).

On the method page the Excluded repositories table shows, for each entry, a plain
sentence from `REASON_TEXT` in `render_policy.py` followed by the reason code in
`<code>`. `REASON_TEXT` has exactly one sentence per reason in `content.EXCLUDE_REASONS`
(a test enforces equal key sets); each sentence has no digits and no em dash and must
be true of every repository that carries the reason. Adding a reason means adding its
sentence. `non-ha` states only that the repository is not a Home Assistant integration, app or
card; it does not claim a rule that all non-Home Assistant work is hidden. `trivial-fork` covers forks whose own changes are small or
have no tests.

## Tokens and prose markup

Prose fields (`summary`, `problem`, `why`, `built`, `known_limits`, `upstream_ref`, claim
`text`, `scope`, `verify`, and every `[copy]` string) may contain:

- `{n:<repo>.<dotted.path>}`: a number from `facts.json` under
  `repos.<repo>`, for example `{n:ha_Int_soc.tests.functions}` or
  `{n:ha_Int_soc.probes.ws_owner}`.
- `{n:agg.<name>}`: a number from `facts.json` under `aggregates`.
- `*emphasis*`, `` `code` ``, and `[label](url)` where the URL host is on the
  allowlist in `sitelib/markup.py` (github.com under `/trooperthorn/`,
  www.linkedin.com, developers.home-assistant.io, www.home-assistant.io,
  nvd.nist.gov, cwe.mitre.org, csrc.nist.gov).

Everything else is text and is HTML-escaped. All input is escaped first and the
inline forms are added afterwards, so no `<` from content can reach the output.
A link whose URL is not allowlisted renders as its plain label and yields a
`LINK` problem; a token that does not resolve is left as escaped text and yields
a `TOKEN` problem. The functions are `markup.render_prose(text, resolver, file)`
returning `(html, problems)`, and `tokens.find_tokens`, `tokens.resolve_token`
and `tokens.make_resolver(facts)`. Numbers render with thousands
separators inside `<span class="num">`.

**Bare-number rule.** In prose, an integer of 10 or more must be inside a token,
unless it is a year (1990 to 2099), part of an ISO date, part of a version
(`2026.12`), a CWE or NIST identifier (`CWE-295`, `800-53`), inside a code span,
or immediately followed by an allowlisted unit (`baud`, `bit`, `bits`, `byte`,
`bytes`, `KB`, `KiB`, `MB`, `MiB`, `GB`, `ms`, `s`, `seconds`, `minute`,
`minutes`, `hour`, `hours`, `day`, `days`, `digits`, `px`, `%`) or preceded by
an allowlisted prefix (`port`, `uid`, `HTTP`, `v`). Integers below 10 are
allowed. `[[career]]` entries are exempt; the self-reported note that opens Experience covers them.

## `data/facts.json`

Written only by `collect.py`. Sorted keys, two-space indent, LF, trailing
newline. Schema version 1:

```json
{
  "schema": 1,
  "owner": "trooperthorn",
  "collected_at": "2026-12-06T18:00:00Z",
  "public_repos": ["..."],
  "repos": {
    "ha_Int_soc": {
      "sha": "<40 hex>",
      "default_branch": "main",
      "html_url": "https://github.com/trooperthorn/ha_Int_soc",
      "created_at": "...", "pushed_at": "...",
      "first_commit_date": "2026-08-21",
      "fork": null,
      "manifest": {"domain": "ha_soc", "version": "...", "iot_class": "...",
                   "quality_scale": null, "requirements": [], "dependencies": []},
      "app_configs": [{"path": "ha_soc_probe/config.yaml", "flags": {"host_network": true}}],
      "tests": {"method": "python-ast", "files": 103, "functions": 1389,
                "fork_added_functions": null},
      "quality": null,
      "coverage_gate": null,
      "workflows": ["release.yml", "security.yml"],
      "controls": {"actions_sha_pinned": true, "dependabot": true, "codeql": true,
                   "bandit": true, "grype_gate": true, "sbom": true,
                   "attestation": true, "security_md": true},
      "release": {"tag": "...", "published_at": "...", "immutable": true,
                  "assets": [{"name": "SHA256SUMS", "digest": "sha256:..."}],
                  "has_sbom": true, "has_sha256sums": true, "attested": true},
      "license_holders": ["..."],
      "commits": {"total": 0, "owner": 0, "agent_authored": 0,
                  "agent_coauthored": 0, "bot": 0, "upstream": 0, "other": 0},
      "probes": {"ws_owner": 46},
      "anchors": {"ws-gating.code": {"path": "...", "start": 212, "end": 251,
                  "url": "https://github.com/trooperthorn/ha_Int_soc/blob/<sha>/...#L212-L251"}},
      "headings": {"docs/decisions/001-serial.md": ["context", "why-serial"]},
      "paths": {"docs/security.md": true},
      "hygiene": [{"rule": "rfc1918", "path": "docs/x.md"}],
      "images": {"Screenshots/main-ui.png": "<sha256>"}
    }
  },
  "aggregates": {"shown_repos": 0, "codeql": 0, "dependabot": 0, "bandit": 0,
                 "grype_gate": 0, "attestation": 0, "sbom": 0, "security_md": 0,
                 "actions_sha_pinned": 0, "with_workflows": 0,
                 "featured_test_functions": 0, "public_repos": 0}
}
```

Field rules:

- `fork` for GitHub forks: `{"parent": "owner/name", "parent_branch": "...",
  "merge_base": "<sha>", "ahead": n, "behind": n, "shortstat": {"files": n,
  "insertions": n, "deletions": n}, "diff_complete": true}`. Computed locally by
  fetching the parent branch into the temporary clone, so there is no API file
  cap. `null` for originals and reworks.
- `manifest` is the first `custom_components/*/manifest.json`, or `null`.
- `app_configs`: every `*/config.yaml` that has a top-level `slug:` key, with the
  boolean or list flags `host_network`, `privileged`, `full_access`,
  `docker_api`, `hassio_role`, `apparmor`, `ingress`, `homeassistant_config`
  read by line parsing (no YAML library).
  Only top-level keys count, so a nested key of the same name is ignored; list flags
  are read from inline or block lists, and `homeassistant_config` is also read from
  a top-level `map:` entry (`homeassistant_config:rw` gives `"rw"`).
- `tests.method`: `python-ast` counts `def test_*` and `async def test_*`
  functions in every `.py` file named `test_*.py` or `*_test.py` anywhere in the
  tree, plus every `.py` file under a folder whose name starts with `tests`; a file
  matching both rules is counted once. `js-regex` counts `it(` and `test(` calls in
  files named `*.test.*` or `*.spec.*` with a `ts`, `tsx`, `js`, `mjs`, `cjs` or `jsx`
  extension, and in files with one of those extensions under a folder named `test`,
  `tests` or `__tests__`. The walk never descends into `node_modules`, `dist`,
  `build`, `coverage`, `vendor`, `__pycache__`, `venv`, symlinked folders, or any
  folder whose name starts with `.` (this hidden-folder rule applies to test
  discovery only; `analyze.hygiene` still scans dot-folders other than `.git`). Both methods are summed when both exist and the
  method is `python-ast+js-regex`. The value `js-regex` replaces the earlier
  `ts-regex`; `SCHEMA` stays 1, so a `facts.json` collected before that change may
  still hold `ts-regex` until it is collected again. Only module-level and class-level
  functions count, and `files` counts files that contain at least one test.
  `count_tests` returns `{method, files, functions, skipped}`: files that fail to
  parse are skipped and counted in `skipped`, and `method` is `null` when nothing
  was found. `fork_added_functions` is the
  count at HEAD minus the count at the merge base, for forks.
- `quality`: counts of `done`, `exempt`, `todo` from `quality_scale.yaml`
  (scalar `rule: done` form and mapping `rule:\n  status: done` form, tracked by
  indentation). `null` when the file does not exist.
- `coverage_gate`: the integer from `fail_under` in `pyproject.toml` or
  `.coveragerc`, or `--cov-fail-under=N` in any workflow, only if a workflow
  actually runs pytest with `--cov`; otherwise `null`.
- `controls`: from `.github/dependabot.yml`, `SECURITY.md`, and the `uses:`
  lines of workflow files. `actions_sha_pinned` is true when every `uses:`
  reference to a remote action ends in a 40-hex SHA, false when any does not,
  `null` when there are no workflows. `codeql` means a `codeql-action/analyze`
  step. `grype_gate` means `anchore/scan-action` or `grype` with a fail-on
  severity. `sbom` and `attestation` come from release workflow steps
  (`anchore/sbom-action` or `spdx`). `attestation` counts only a `uses:` line whose action is
  `actions/attest-build-provenance@` or `actions/attest@`, or a `gh attestation verify`
  command; `actions/attest-sbom` and the bare word "attest" do not count.
  `analyze.workflows(root)` lists the sorted `.yml` and `.yaml` file names, and
  `analyze.controls(root)` returns the eight booleans (comments are stripped before
  matching; local `./` and `docker://` references are excluded from the pin check).
  `grype_gate` is `anchore/scan-action` without `fail-build: false`, or a `grype`
  command with `--fail-on`. `bandit` is the word `bandit` in a workflow.
- `probes`: `analyze.probes(root, probe_list)` returns `({id: count}, problems)`. A
  missing file, invalid path, unparseable Python, bad regular expression or unknown
  method yields a `PROBE` problem and no value for that id.
- `anchors`: `analyze.anchors(root, repo, sha, claims)` returns
  `({"<id>.code" | "<id>.test": {path, start, end, url}}, problems)`; every failure
  (invalid path, missing file, literal not exactly once, test not found) is an
  `ANCHOR` problem. A Python test resolves to its `def` through `end_lineno`; when a
  Python name matches more than once, the first match is used. A JavaScript or
  TypeScript test (`.js`, `.mjs`, `.cjs`, `.jsx`, `.ts`, `.tsx`) resolves to the single
  line of its `it(...)` or `test(...)` call (optional modifier such as `.only`), whose
  title is the exact name in single quotes, double quotes or a backtick template without
  `${ }`; matches inside `//` or `*` comment lines are ignored, and a title that occurs
  more than once is an `ANCHOR` problem naming the count. Any other test file suffix is
  rejected with a message listing the allowed suffixes. A non-Python code literal
  resolves to its single line (`#L<n>` instead of `#L<n>-L<m>`).
  The URL is `https://github.com/trooperthorn/<repo>/blob/<sha>/<path>`.
  `analyze.paths_exist(root, paths)` returns `{path: bool}` using the same path
  validation as content (`content.path_error`) and never follows a path out of the root.
- `license_holders`: `analyze.license_holders(root)` returns the unique names, in order,
  from `Copyright (c) YEAR[-YEAR] NAME` lines of `LICENSE` (else `LICENSE.md`), then of
  `NOTICE` (else `NOTICE.md`). A holder that belongs to the licence text itself (the
  GPL's own "Free Software Foundation" line) is dropped. Credits written as prose in a
  NOTICE are not parsed; the project's `upstream_ref` or `problem` carries them.
- `commits`: classified by `tools/authors.toml` name patterns. For forks,
  commits reachable from the merge base are `upstream`. `agent_coauthored`
  counts owner commits whose message has a `Co-authored-by:` trailer matching an
  agent pattern. Only counts are written; names and emails never are.
  `gitfacts.authorship(dir, authors_toml_path, merge_base=None)` returns
  `{total, owner, agent_authored, agent_coauthored, bot, upstream, other}`; the
  classes are exclusive and tried in the order upstream, owner, agent, bot, other.
  Patterns are `fnmatch` globs with `[` taken literally, so `*[bot]` means a name
  ending in `[bot]`.
- `headings`: for every `decisions` entry that has an `anchor`, the sorted anchors of the
  linked file's Markdown ATX headings at the pinned SHA, keyed by path.
  `analyze.headings(root, paths)` reads each file (invalid, missing and non-text paths
  are left out) and `analyze.heading_slugs(text)` computes GitHub's slugs: lowercase,
  remove every character that is not a letter, digit, space, hyphen or underscore,
  then turn spaces into hyphens (so `## D-1 – Probe` gives `d-1--probe`). A repeated
  slug gets `-1`, `-2`, ... in document order. Headings inside fenced code blocks
  (``` or ~~~) are ignored. The key is `{}` when no decision has an anchor.
- `paths`: existence at the pinned SHA of every path the content references
  (`docs`, `decisions`, claim paths, `promote.when_paths`, images), plus `hacs.json` for
  every `integration` and `card` project (read by the trust-boundary diagram).
- `hygiene`: findings from scanning text files at the pinned SHA, by rule and
  path only, never the matched text. Rules: `rfc1918`, `cgnat`, `link_local`,
  `ula`, `internal_host` (`.local`, `.lan`, `.internal`, `.home.arpa`, except
  `homeassistant.local`), `vendor_binary` (`.exe`, `.msi`, `.dll`).
  `analyze.hygiene(root)` scans every file except under `.git`, skipping files over
  2 MB, files containing a NUL byte and files that are not UTF-8, and returns the
  sorted unique `[{rule, path}]`.
- `aggregates`: over shown repos (tier featured, table or footnote).
  `featured_test_functions` sums `tests.functions` for featured originals and
  reworks and `fork_added_functions` for featured forks.

## Tools

### `tools/collect.py`

`python tools/collect.py [--out data/facts.json] [--hygiene] [--only <repo>...]`

1. Token from the `GITHUB_TOKEN` environment variable, else `gh auth token`
   through `subprocess`. Never printed or logged.
2. List public, non-archived repositories of `trooperthorn` with
   `GET /users/trooperthorn/repos?type=owner&per_page=100` (paginated). Private
   repositories are filtered out, never asserted on.
3. For each shown repository (from `content/projects/*.toml`): repository
   metadata, latest release (`GET .../releases/latest`, 404 means none), asset
   digests, attestations by digest (`GET .../attestations/sha256:<hex>`, 404
   means none).
4. Blobless clone (`git clone --filter=blob:none --no-checkout`) into
   `tempfile.mkdtemp()`, checkout the default-branch SHA, run the local analysis
   (`sitelib/analyze.py`) and git analysis (`sitelib/gitfacts.py`), copy listed
   images into `data/images/<repo>/`. Temporary folders are removed.
5. Write `data/facts.json`.

`sitelib/gitfacts.py` runs every git call through `run_git(args, cwd)` (argument
list, `check=True`, `GIT_TERMINAL_PROMPT=0`). `clone(url, dest, full=False)` is
blobless unless `full`; `head_sha`, `first_commit_date` (earliest root commit,
author date); `fork_facts(dir, parent_url, parent_branch)` adds a `parent`
remote, fetches the parent branch and returns `merge_base`, `ahead`, `behind`,
`shortstat`, `diff_complete` and `fork_added_functions` (`test_count_at` at HEAD
minus at the merge base, from `git archive` extracted to a temporary folder);
`remove_clone(path)` deletes a clone including read-only pack files.

`collect.main(argv, deps=None)` takes a `Deps` object holding the injectable
`fetch`, `clone`, `fork_facts` and `now` functions, so tests run offline against
a fake fetch and temporary git repositories. Options: `--root` (repository root,
default the folder above `tools/`), `--out` (default `<root>/data/facts.json`),
`--hygiene`, `--only`.

- Shown repositories are the distinct `repo` values of `content/projects/*.toml`
  (every tier). Content that fails to load stops the run before any request.
  A shown repository that is not in the public list is a failure.
- Forks are cloned in full (the fork comparison needs history); everything else
  is blobless. The parent URL is `https://github.com/<parent full_name>.git` and
  the parent branch is the parent's default branch from the repository metadata.
  `fork_added_functions` is moved from the fork block to
  `tests.fork_added_functions`.
- `release.attested` is true when GitHub holds an attestation for any asset
  digest, `SHA256SUMS` tried first. `release.immutable` is written only when the
  API reports it. Assets are sorted by name.
- Probe and anchor problems are printed to standard error as
  `warning <RULE> <file>: <message>` and do not fail the run; the facts file
  simply lacks that value and `check.py` reports the missing token or anchor.
- Images listed in content are read from the clone, hashed, and copied to
  `data/images/<repo>/<path>` (the repository's folder is replaced) only after
  every repository succeeded.
- Any per-repository failure (HTTP status, git error, missing parent) is printed
  as `failed <repo>: <reason>`, the exit code is 1, and neither `facts.json` nor
  the images are touched, so the previous file stays. The facts file is written
  to a `.tmp` file in the same folder and renamed.
- `--only <repo>...` collects just those shown repositories and merges them into
  the existing facts file (`public_repos`, `collected_at` and `aggregates` are
  recomputed; other repositories are kept as they are). Without an existing file
  it writes a file holding only those repositories.
- `--hygiene` collects as usual, prints one `<repo> <rule> <path>` line per
  finding to standard output, and writes nothing.
- `aggregates` are computed over shown repositories that have facts. A control
  counts only when its value is `true`.

The GitHub client in `sitelib/github.py` is `Client(fetch, owner)` where
`fetch(url) -> (status, parsed_json, headers)`. `list_public_repos()` follows the
`Link: rel="next"` header and drops private and archived repositories;
`repo(name)`; `latest_release(name)` (`None` on 404); `attested(name, digest)`
(true for HTTP 200 with a non-empty `attestations` list, false for 404). Any
other status raises `GitHubError`. `get_token()` returns `GITHUB_TOKEN` or the
output of `gh auth token`; `make_fetch(token)` builds the urllib fetch with a
`Bearer` header and a 30 second timeout, and refuses any URL outside
`https://api.github.com/`. The token appears only in that header: error messages
name the exception type and status, never the token, the URL or the underlying
exception text.

### `tools/check.py`

`python tools/check.py --pre | --post [--strict] [--root <repo root>]`

Exits non-zero on any failure and prints one line per failure:
`<RULE-ID> <file>: <message>`. Rule IDs are stable; `tests/` has one fixture
per rule that fails exactly that rule.

Implemented so far: `--pre` with every pre-build rule and `--post` with every
post-build rule in the tables below. `--strict` adds `FRESH` to `--pre` and
`SENTINEL` to `--post`. `check.main(argv, now=None)` and
`check.run_pre(root, strict, now)` take an injectable clock (a datetime, naive
values are read as UTC) so tests never depend on the real date. The rule functions
for tokens, numbers, authorship and claims live
in `sitelib/prerules.py` and take already loaded content: `check_tokens`,
`check_bare_numbers`, `check_authorship`, `check_claim_enforced`,
`check_claim_scope`, `check_known_limits`, plus `bare_numbers(text)`.
`check.run_pre(root)` returns every problem at once, in the order above.
A missing or unparseable `data/facts.json` is one `SCHEMA` problem and skips the
rules that need facts (`TOKEN`, `CLAIM-ENFORCED`). A claim is checked against
`facts.repos.<repo>.anchors["<id>.code"]` and `["<id>.test"]`. A featured
project with no `known_limits` key reports `KNOWN-LIMITS` as well as the
`SCHEMA` problem for the missing key. The bare-number allowlist treats a number
followed by a unit (optional space or dash) or preceded by a prefix as allowed,
case-insensitively, and treats any dotted number as a version or decimal. A prefix
only counts as a whole word (`port 8123`, not `support 450`). A number glued to a
preceding letter, digit, underscore or dot (`SHA256`, `x117`) is not matched, a
number inside a link URL is ignored, and NIST identifiers are `800-` plus two or
three digits (`800-53`, `800-171`) and control ids such as `SC-28` or `AC-17`.
`TOKEN` also reports any `{n:` that is not a well-formed token. `CLAIM-ENFORCED`
also fails when the anchor's path differs from the claim's `code.path` or
`test.path`. 
`sitelib/estate.py` holds the rules that compare content with facts (`check_complete`,
`check_link`, `check_diagram`, `check_image_hash`) and `sitelib/assets.py` holds the
rules over static files and time (`check_font_hash`, `check_static_image_hash`,
`check_contrast`, `check_fresh`, plus `png_size`, `contrast_ratio`, `luminance` and `parse_color`). Details that the table does
not carry:

- `COMPLETE` also fails when a shown repository is not in `public_repos`, because a
  private repository is never named in the site repository.
- `LINK` checks two things. Every `docs`, `decisions`, claim `code` and `test`, and
  `image` path must be `true` in `facts.repos.<repo>.paths` (an absent entry fails;
  `promote.when_paths` is exempt because it may not exist yet) and must have no
  `hygiene` finding at or under it. Every `[label](url)` in prose must be on the
  markup allowlist and must not target an excluded repository; a `blob` or `tree`
  link fails when `paths` marks its path `false` or `hygiene` lists it. Paths in
  prose links that `paths` does not mention are not judged, because the collector
  only records paths that content references. Projects whose repository is absent
  from `facts.json` skip the path checks. Repository names compare case-insensitively.
  A `decisions` entry with an `anchor` also fails, as one problem naming the project
  file, path and anchor, when the anchor is not in
  `facts.repos.<repo>.headings.<path>` (a missing list counts as absent). It is not
  reported a second time when the path itself already fails. `build.py` links such an
  entry as `<path>#<anchor>` at the pinned SHA.
- `DIAGRAM` runs for projects of kind `integration` whose facts have a manifest. A
  `cloud_https` edge with `aux = true` satisfies the presence checks (a `cloud_*`
  class, `serialx` or `pyserial` in requirements, `bluetooth_adapters` in
  dependencies) but is exempt only from the `local_*` prohibition. Requirement names
  are read before any version specifier, case-insensitively.
- `IMAGE-HASH` fails when `facts.repos.<repo>.images` has no entry for the image or
  the hash differs (case-insensitive).
- `FONT-HASH` also fails for malformed `LOCK` lines and for `LOCK` entries whose
  file is absent. `LOCK` lines are `<64 hex>`, two spaces, `<file name>`.
- `OG-IMAGE` (`assets.check_static_image_hash`) reads `static/IMAGES.LOCK`, which has
  the same line format as `static/fonts/LOCK` (`<64 hex>`, two spaces, `<file name>`,
  names relative to `static/`). Every `*.png` directly in `static/` must be listed with
  a matching sha256, have an IHDR of 1200x630 (read with `struct`) and be at most 5 MB.
  A lock entry whose file is missing, a PNG with no entry and a malformed lock line all
  fail. No PNG and no lock entries passes. It is separate from `IMAGE-HASH`, which
  compares project screenshots with `facts.json`.
- `CONTRAST` reads `static/site.css` with comments removed. Light values come from
  `:root` blocks outside the dark media query; dark values are the light values
  overridden by `:root` inside `@media (prefers-color-scheme: dark)`. Colours must be
  `#rgb` or `#rrggbb`. Text pairs are `--ink`, `--muted`, `--link` and every
  `--status-*` against `--bg` at 4.5:1; `--boundary` and `--rule-strong` against
  `--bg` at 3:1. A missing file, token or dark block is a `CONTRAST` problem.
- `FRESH` fails when `collected_at` is more than 21 days before now, or is not an
  ISO timestamp. It runs only with `--strict` and only when facts load.
`tests/fixtures/check_pre/base/` is a passing content and facts tree; each test
copies it and applies one mutation.

Pre-build rules:

| ID | Rule |
|---|---|
| `SCHEMA` | Content matches the schema; unknown keys, wrong types and bad enums fail. |
| `TOKEN` | Every `{n:...}` token resolves to a number in `facts.json`. |
| `BARE-NUMBER` | The bare-number rule above. |
| `CLAIM-ENFORCED` | An `enforced` claim has `code` and `test`, and both anchors resolved in `facts.json`. |
| `CLAIM-SCOPE` | `advisory` and `intent` claims have `scope`; `unverified` claims have `verify`. |
| `RISK-LINK` | Each `[[risk]]` row names a shown project and, when it names a claim, one of that project's claims; a row without a claim names a featured project, whose page holds its known limits. |
| `KNOWN-LIMITS` | Featured projects have non-empty `known_limits`. |
| `DESCRIPTION-LENGTH` | No effective meta description is over 160 characters: `copy.home_description` when set, the `/projects/` description the renderer builds (`render.projects_index_description`), each `[[private]]` description, and each featured project's `description`, or its `summary` when it has none (measured on the source text, before tokens resolve). |
| `COMPLETE` | Every repository in `facts.public_repos` is either shown or in `excluded.toml`; nothing is both; nothing in `excluded.toml` is absent from `public_repos`, except an entry with reason `self` whose name equals `person.site_repo` (the site's own repository before its first publish). |
| `LINK` | No link targets an excluded repository, a path missing at the pinned SHA, a path with a hygiene finding, or a decision anchor that is not a heading; markup links use allowlisted hosts. |
| `DIAGRAM` | For integrations with a manifest: a `cloud_*` iot_class needs a `cloud_https` transport; a `local_*` iot_class has no `cloud_https` transport unless `aux = true`; `serialx` or `pyserial` in requirements needs a `serial` transport; `bluetooth_adapters` in dependencies needs a `ble` transport. |
| `IMAGE-HASH` | Each `[[image]]` sha256 equals the hash in `facts.json`. |
| `FONT-HASH` | Every file in `static/fonts/` other than `OFL.txt` and `LOCK` is listed in `LOCK` with a matching sha256. |
| `OG-IMAGE` | Every PNG in `static/` is listed in `static/IMAGES.LOCK` with a matching sha256, is 1200x630 and is at most 5 MB; lock entries without a file fail. |
| `CONTRAST` | Text token pairs in `static/site.css` reach 4.5:1 and graphic tokens 3:1, in light and dark, on the page ground and, when `--cover-*` tokens exist, on the cover ground. |
| `AUTHORSHIP` | Prose does not contain sole-authorship wording: "hand-written", "handwritten", "every line", "single-handedly", "I review every", "entirely by me". |
| `FRESH` | With `--strict` only: `collected_at` is no older than 21 days. |

Post-build rules (over `dist/`):

| ID | Rule |
|---|---|
| `EMDASH` | No U+2014, `&mdash;` or `&#8212;` in any file. |
| `ATTRIBUTION` | No AI model or vendor names, generator meta tags or attribution trailers in output. |
| `PRIVATE-ADDR` | No RFC1918, CGNAT, link-local, ULA or loopback addresses; no internal host names. |
| `SENTINEL` | With `--strict` only: no `__SET_ME__` anywhere in `dist/` or `content/`. |
| `SITEMAP` | Every `dist/` `.html` file except `404.html` is a `<loc>` in `sitemap.xml` exactly once (`index.html` is `/`, `X/index.html` is `/X/`, no extra locs), and `robots.txt` has a `Sitemap:` line naming `sitemap.xml`. |
| `SECURITY-TXT` | When `dist/.well-known/security.txt` exists: ASCII only; at least one `Contact: https://` line; exactly one `Expires` that parses as RFC 3339, is later than `dist/facts.json` `collected_at` and at most 365 days after it; every `Canonical` equals the origin of the first `<loc>` in `sitemap.xml` plus `/.well-known/security.txt`; and each `Policy` URL resolves to a `dist/` file that contains its fragment id. When any `dist/` page has `id="disclosure"` the file must exist. |
| `CSP` | Every HTML file's `<head>` starts with the CSP meta tag (exact value below) followed by the referrer meta tag. |
| `NO-SCRIPT` | No `<script`, `style=` attributes, `on*=` attributes, or `src`/`href` to another origin for scripts, styles, fonts or images. |
| `INTERNAL-LINK` | Every root-absolute or relative link in `dist/` resolves to a file in `dist/`. |
| `HTML-BASICS` | `<html lang="en">`, exactly one `<h1>`, a `<title>`, a meta description. |

`check.run_post(root, strict)` returns every post-build problem at once. Text rules
live in `sitelib/postrules.py` (`check_emdash`, `check_attribution`,
`check_private_addr`, `check_sentinel`, `check_sitemap`, `check_security_txt`) and HTML rules in `sitelib/htmlrules.py`
(`check_csp`, `check_no_script`, `check_internal_links`, `check_basics`), which
parse each page with `html.parser`. Details that the table does not carry:

- Rules scan every file under `dist/` that decodes as UTF-8 without a NUL byte;
  fonts and images are skipped. `PRIVATE-ADDR` and `SENTINEL` also scan `content/`.
  Problems name the file relative to `--root` (`dist/index.html`) and the line.
- A missing `dist/` is one `HTML-BASICS` problem (`dist: directory is missing`).
- `ENCODING` reports `.html`, `.htm`, `.css`, `.svg`, `.txt` and `.xml` files that are
  not readable UTF-8, so no rule skips them silently. `EMDASH` also matches the hexadecimal entity `&#x2014;`.
- `PRIVATE-ADDR` covers 10/8, 172.16/12, 192.168/16, 100.64/10, 169.254/16, 127/8,
  IPv6 `fc00::/7`, `fe80::/10` and `::1`, the host suffixes `.lan`, `.local`,
  `.internal`, `.home`, `.corp`, `.intranet`, `.localdomain`, `.home.arpa`, and the
  name `localhost`.
- `CSP` requires, in `<head>`, `<meta charset>` first, the exact Content-Security-Policy
  meta second and `<meta name="referrer" content="no-referrer">` third.
- `NO-SCRIPT` reports each `<script>` element, `style` attribute, `on*` attribute,
  `src` that is cross-origin (`http:`, `https:`, `//`, any scheme) and `href` that is
  cross-origin on a `<link>` with a resource `rel` (stylesheet, preload, icon and
  similar) or on `<image>`, `<use>` and `<script>`. Ordinary `<a href>` links to
  other sites are allowed.
- `INTERNAL-LINK` checks `href` and `src` (not `<base>`), ignoring empty values,
  fragment-only links and anything with a scheme or `//`. Query and fragment are
  dropped; a path ending in `/` or naming a directory needs `index.html`; relative
  paths resolve against the page's folder; a path that climbs out of `dist/` fails.
- `HTML-BASICS` reports each missing item separately: `lang="en"`, exactly one
  `<h1>`, a non-empty `<title>`, a non-empty meta description.
- `tests/fixtures/check_post/good/` is a passing `dist/` and `content/` tree; each
  test copies it and applies one mutation. A test also scans `tools/**/*.py` and
  `tests/*.py` for a literal em dash, its named entity and model names.

Gate source files build their search patterns from escapes (for example
`"\u2014"`, model names assembled from parts) so that `check.py` and its tests do
not trip the repository-wide rules on themselves. `tests/fixtures/` and
`static/fonts/OFL.txt` are exempt from content rules; the post-build text rules
(and the ENCODING check) skip exactly `static/fonts/OFL.txt` relative to each scanned folder (`dist/`, and `content/`, where no such file exists).

### `tools/build.py`

`python tools/build.py [--out dist]`

Offline. Reads content, facts, templates and static files and writes `dist/`:
`index.html`, `security.html`, `method.html`, `404.html`, `projects/index.html` (the full
project table, served as `/projects/`),
`projects/<slug>.html` for featured projects and `[[private]]` entries, `robots.txt`, `sitemap.xml`, `.well-known/security.txt`
(only with `[security] private_reporting = true`), `static/` (CSS, favicon, fonts),
`images/` (reviewed images only, see Output below), `facts.json`, `.nojekyll`, and
`SHA256SUMS` (sha256 of every other file, sorted by path, excluding itself).
All internal links are root-absolute (`/static/site.css`). Every value is
HTML-escaped; prose passes through `sitelib/markup.py`. The diagram panel uses classes
only (no `style` attributes) so the CSP holds.

Implemented: `python tools/build.py [--out dist] [--root <repo root>]`; a relative
`--out` is resolved against the root. `build.build(root, out)` returns every problem
at once and `main` prints them as `<RULE> <file>: <message>` and exits 1. Details that
the summary does not carry:

- Modules: `sitelib/render.py` (context, helpers, page frame, index and 404),
  `sitelib/render_project.py` (project pages and the claim list item shared with the
  register), `sitelib/render_policy.py` (`security.html` and `method.html`) and
  `sitelib/promote.py`. `templates/base.html` is a `string.Template` with the head
  order from the Pages section, the skip link, header nav, `<main>` and footer.
- Claim ledger rows: `render_project.claim_item(ctx, slug, project, claim, scope=False)`
  emits `<li class="claim" id="claim-<slug>-<id>">`, then `<p class="claim-text">`
  (status mark and word, then the text), an optional `<p class="note">` (scope or how it
  would be verified), and `<dl class="evidence">` with `<dt>Code</dt><dd>` and
  `<dt>Test</dt><dd>`, the `dl` (and the scope line, when present) wrapped in one
  `<div class="evidence-rail">`. Each `dd` is a link to the pinned anchor, the path in
  `<code>` followed by " (not resolved)", or the plain word "none" (`class="none"`,
  muted sans) when the claim has no such evidence (never a status class). Displayed
  paths carry `<wbr>` after each `/`. The security register passes `scope=True`, which
  inserts `<p class="evidence-scope">` (project title, linked when it has a page, then
  "at" and the pinned 7-character sha) at the top of the rail, before the `dl`. CSS:
  below 40rem the row is a plain stack; from 40rem the status hangs in a 9.5rem left
  column; from 64rem the row is a grid of the claim text and notes (column 1, auto rows,
  so notes stack) and an 18rem evidence rail (column 2, one grid item spanning the
  rows). `ul.claims` uses the full section width (prose stays at 68ch) with one strong
  rule at top and bottom, and the home top-claims list shares this. The project
  `<header>` wraps the breadcrumb, `h1` and summary in `<div class="head-text">`, so
  from 64rem the scope `dl` rail sits at the top beside one column with no gaps.
  `li.claim:target` is outlined.
- Sections. `render.section(ident, heading, inner, kicker, wide)` emits `div.section-head`
  (the kicker and the H2) and `div.section-body`. From 64rem the head is a sticky column of
  4 of 12 and the body takes the other 8; `wide=True` keeps the head above a full-width body
  (risk table, register, controls matrix, diagram, project claims, project tables). A kicker
  is `<p class="kicker">` (escaped with `esc()`), never a heading, so the outline is
  unchanged; it is mono, 0.75rem, uppercase and muted. `render.toc_html(sections)` builds
  `<nav class="toc" aria-label="On this page">` from the rendered sections that carry an id,
  labelled with each section's kicker, or its H2 when it has none, so it can only link what
  exists. It sits after the intro on `method.html` and `security.html` and after the header
  on project pages; the home page and the projects index have none, and print hides it.
- Content or facts that fail to load, a missing template, a prose problem (`TOKEN`,
  `LINK`) or a `PROMOTE` problem fails the build and leaves no `dist/`. A pre-existing
  output folder is deleted and replaced only when it is a folder that is empty or holds
  both a `.nojekyll` marker and a `SHA256SUMS` file. It is refused, with one `BUILD`
  problem per reason, when it is not a folder, is non-empty without both markers,
  contains `.git`, or is the repository root or a folder above it.
- Promotion (`promote.apply_promotions(projects, facts)`, input not modified): a
  non-featured project whose `promote.when_paths` are all `true` in
  `facts.repos.<repo>.paths` becomes featured with the `order` of `promote.replaces`,
  and that project drops to `table` (keeping its `group`, or the group implied by its
  kind and origin). Any missing or `false` path leaves everything unchanged. A promotion
  whose target is absent or not featured, or whose project lacks `problem`, `why`,
  `built` or `known_limits`, is skipped and reported as a `PROMOTE` problem.
- Pages: featured projects get `projects/<slug>.html`; table and footnote projects appear
  only in `projects/index.html` (`render.projects_index_page`, path `/projects/`; an h1 "All shown
  projects" section, then the `#everything` section; the home page has no `#everything` and ends
  `#work` with links to it and to `/security.html#diagram`). A project slug `index` is a `SCHEMA` problem because it would
  overwrite that page. The everything-else table is one table per group with `data-label`
  attributes on cells and the CSS classes `stack index-table`: `stack` stacks rows as definition-like
  blocks under 40rem, and `index-table` (emitted by `group_table`, so it follows the tables to
  any page) gives the Details column a fixed 11rem width with `overflow-wrap: break-word` from
  40.0625rem up. The diagram's text table uses `stack` alone and is untouched. Project page
  headers (`main > header.project-head`) carry top padding (more at 64rem; 0 0 4pt in print) and a
  mono uppercase crumb whose link is an inline-block with block padding for tap size. The controls matrix cells hold an `aria-hidden` symbol plus a
  `visually-hidden` word. The threat-model index lists `docs` entries whose label contains
  "threat model". With `ai.disclosure = "off"` the How I build section, the authorship
  totals and the per-project authorship line are omitted.
- Output: text files from `static/` are copied with CRLF normalised to LF; only images
  that content marks `reviewed = true` on a featured project are copied, from
  `data/images/<repo>/<path>` to `images/<repo>/<path>`, and a path that resolves
  outside `data/images/` or is not a file is skipped, so nothing else under
  `data/images/` is published; `facts.json` is a copy of `data/facts.json`; `SHA256SUMS` uses the
  `sha256sum -c` format, sorted by path, and does not list itself.
- The trust-boundary diagram (`sitelib/diagram.py`, see below) is embedded by
  `render.diagram_html(ctx, scope)` on `security.html` only, with scope `all`. The index
  links to it. `Context` has no diagram field.
- `static/site.css` defines the custom properties the `CONTRAST` rule reads and styles the
  page shell; later visual slices style the remaining components.
- Footer layout: from 40rem `.site-footer` is a wrapping flex row (`justify-content:
  space-between`, `gap: 0.5rem 2rem`) and its links are `inline-block` with
  `padding-block: 0.5rem`; these rules extend the shell rules below.
- Page shell: `.site-header` and `.site-footer` have `max-width: 68rem` and
  `margin-inline: max(2rem, (100% - 68rem) / 2)` (1.5rem under 64rem, 1rem under 40rem), so
  their rules line up with the section rules of `main` at every width. `body` has a 6px
  `--cover-bg` top border. `base.html` renders `<span class="brand-role">` with `person.role`
  (escaped) inside the brand link; it is hidden under 40rem and in print. Under 40rem the
  brand is tighter, `nav ul` uses `justify-content: flex-start` and the current page
  (any `aria-current`) is marked with a 2px `--ink` bottom border. Nav links keep
  `min-height: 2.75rem`. The only `box-shadow` is the spread that carries
  the cover ground to the window edges.
- Identity markup: on the cover the LinkedIn button carries `rel="me"` and
  `itemprop="sameAs"`, and GitHub is a `<link itemprop="sameAs">` with no visible text. The
  contact section (`contact_links`) shows email, LinkedIn and the optional
  `[contact].github` with `rel="me"` and no `sameAs`, which would attach to the ProfilePage.
  SCHEMA accepts `contact.github` only as `https://github.com/<handle>/` (one path segment,
  trailing slash). There is no `<link rel="me">` in the head (the head order has no slot
  for it). `base.html` is `<main id="main"$main_attrs>`; `index_page` passes
  `itemscope itemtype="https://schema.org/ProfilePage"` and no other page passes anything.
  In `hero_html` the section is the Person (`itemprop="mainEntity"`), with `itemprop` name on
  the h1, jobTitle on `p.role` and description on `p.pitch`, plus `meta alternateName` (the
  handle), `link url` (the site URL) and one `meta knowsAbout` per `person.focus` term. It is
  microdata, not JSON-LD, because `NO-SCRIPT` flags every script element.
- Cover: `hero_html` puts Sean's own words in `div.cover-said` and what a reader can check in
  `div.cover-shown`, with `p.cover-line` between them: the red dashed trust-boundary line,
  horizontal on narrow screens and vertical from 64rem. `register_map_html` draws the
  checkable side, one row per control family with an "N of M enforced" count and one
  `i.tick` per claim in the status shapes, then a key that counts each status. It is counted
  from the loaded claims at build time, a visually hidden sentence gives screen readers the
  same numbers, and the security page repeats it above the register. The cover and the home
  header sit on a dark ground in both themes: `.hero` maps the `--cover-*` tokens onto the
  plain names, so components inside it need no second set of rules.
- Featured rows (`article.row`) show the discipline, title, `p.why`, `p.summary` and
  `ul.meta`. The first three (`render.LEAD_PROJECTS`) are shown in full; `also_html` lists the
  other featured projects and the private ones by name and discipline.
  Group tables keep the stack behaviour, with a 15rem
  project column from 40.0625rem up (clear of the 40rem stacking query) and a condensed
  Details column.

### `tools/drift.py`

`python tools/drift.py <old facts.json> <new facts.json> [--root <repo root>]`
prints a Markdown report to stdout. The table lists, for every use of a
`{n:...}` token in prose whose resolved value differs between the two facts
files, the token, old value, new value, and the content file and field it
renders in (`missing` when a token no longer resolves). Rows are sorted by
token, file, field. Sections follow, only when non-empty: repositories whose
`sha` changed (7-character short shas; a repository present in only one facts
file shows `missing` on the other side), and repositories added to or removed
from `public_repos` (facts hold only public repositories, so private names
cannot appear). When no token value changed the table is replaced by the line
`No rendered numbers changed.`. Output is deterministic and ASCII-dash only.
Exit 0 on success; exit 1 with a message on stderr if a facts file or the
content cannot be read. The refresh workflow uses the output as the pull
request body.

## Pages

Every page `<head>` begins with:

```html
<meta charset="utf-8">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'self'; img-src 'self'; font-src 'self'; base-uri 'none'; form-action 'none'">
<meta name="referrer" content="no-referrer">
```

(`charset` must come first per the HTML specification; the CSP rule checks the
CSP and referrer tags are the first two after it.) Then `<meta name="color-scheme"
content="light dark">` (paired with `color-scheme: light dark` in the light `:root`
block of `site.css`, and `color-scheme: light` in the single `:root` block of
`print.css`), viewport, title (every page except the home page ends with
` | ` and the owner's name, added once in `render.page`; the home page uses
`copy.home_title` when set, a project page uses its `page_title` when set; `og:title`
repeats it), meta description (the home page uses `copy.home_description` when set, a
project page its `description` when set, else its `summary`), the indexing tag, Open Graph `og:title`, `og:description`, `og:url`,
`og:type`, `og:site_name` (the person's name), `og:locale` (`en_US`), then the share
card block from `render.social_html` (the `$social` placeholder): when `static/og-card.png`
exists in the build, `og:image` (absolute, `person.site_url` plus `/static/og-card.png`),
`og:image:width` and `og:image:height` (read from the PNG IHDR with `struct` in
`build.make_context` and kept in `Context.share_size`, never typed), `og:image:alt`,
`twitter:card` `summary_large_image` and `twitter:image:alt`; when the PNG is absent only
`twitter:card` `summary` is written, so the preview is text only. The alt text is the
optional `[copy]` key `share_alt`, falling back to `<name>, <role>`; it has no digits.
Then, on `index.html` only and only for the keys set in `[verification]`,
`<meta name="google-site-verification">` and `<meta name="msvalidate.01">` (the
`$verification` placeholder, from `render.verification_html`, which sits after
`$social`; values pass through `esc()`). Then the stylesheets,
a same-origin `<link rel="preload" as="font" type="font/woff2" crossorigin>` for
`/static/fonts/IBMPlexSansVar-Roman-Latin1.woff2` (the body font; `crossorigin` is
required for font preloads, and `font-src 'self'` covers it), then the icons: the SVG favicon,
the 192 px PNG icon (`sizes` comes from `icons.FAVICON_SIZES`, not typed) and the
`apple-touch-icon`. `tools/sitelib/icons.py` draws the `favicon.svg` rectangles with zlib,
struct and crc32 at an integer scale into `dist/static/favicon-192.png` (12x) and
`dist/static/apple-touch-icon.png` (180 px, the 11x mark, 176 px, centred on a 2 px brand-blue margin);
`build.copy_assets` calls it and the bytes are deterministic. The indexing tag is `<link rel="canonical">` on every page but the 404; its
href equals `og:url` and the sitemap `<loc>` (`render.page` builds both from
`person.site_url` plus the page path). The 404 is rendered with `indexable=False`: it
carries `<meta name="robots" content="noindex">` instead, has no canonical and no
`og:url`, and lists the featured project links so a lost reader can continue.

- **Header nav and shell**: the nav order is Experience (`/#about`), Risk (`/#approach`, only with `[[risk]]`), Work
  (`/#work`), Evidence (`/security.html`) and Contact (`/#contact`). `render.nav_html(path)`
  marks the link whose href equals the path with `aria-current="page"`. Pages that are not in
  the nav mark their section with `aria-current="true"` (`nav_parent`): Work for everything
  under `/projects/`, Evidence for `/method.html`. The index and the 404 mark none. The header and footer share the
  68rem content column (see Page shell); `main` is a 72rem centred container with inline
  padding of 2rem (1.5rem under 64rem, 1rem under 40rem), a header bar at least 3.5rem
  tall with a `--rule-strong` bottom border, nav links with 44px touch targets that are
  underlined only on hover, focus or when current, and a footer with a top border and
  muted underlined links.

- **index.html**, in order: the cover (H1 name, role, statement, pitch, the leadership and
  career sentences marked self-reported, an email button, a LinkedIn button, a link to the evidence and the
  print note; then the register map, under a line that says whose systems it covers); Experience (`#about`: the
  self-reported note, leadership rows, career record, expertise list, one paragraph); Risk
  decisions (`#approach`, only with `[[risk]]`); Selected work (`#work`); Security claims
  (`#claims`: five ranked enforced claims, each link reading "Evidence for <project title>:
  <control area title>" so no two evidence links share a text); Governance records
  (`#writing`, only with `headings.writing` and at least one `record = true` document);
  Governance (`#how`: the AI disclosure, word for word); Contact (the links as one inline
  `<p class="actions">`); footer (`<p class="colophon">` with the name and role, then
  `<ul class="meta">`: "Facts collected <date> from public default branches", Method, "Verify
  this site" (`/method.html#verify`), facts.json, SHA256SUMS, Attestations (the site repo's
  `/attestations` page, through `link()`) and Site source).
  The career sentence is computed by `render.career_line`: the career entry with the
  earliest `from`, and the year of `facts.json` `collected_at` minus that year floored to
  a multiple of ten and spelled from a words table (ten to ninety), gives "More than
  {words} years in {field}, beginning in {org} {role} in {from}." Under ten years, or
  without `collected_at`, it reads "Working in {field} since {from}, beginning in {org}
  {role}." `{field}` is the optional `person.field` (scanned like other prose; default
  "technology"). The mark after it links to `/#self-reported`, the note
  (`p.note#self-reported`) that opens Experience and covers everything in that section.
  `render.expertise_html` writes `<dl class="expertise spec">` with dt labels Domains,
  Frameworks, Sectors (items joined with semicolons) and Talks ("I have given talks and
  presentations on {list}."). Rows with no items are omitted, and the whole list is omitted
  without `[expertise]`. `career_html` renders the career as `<ol class="record">`: each `li`
  holds the years in mono (`{from} to present` or `{from} to {to}`, numbers from content),
  the role in `strong`, the org and the note; print.css keeps each entry together with
  `break-inside: avoid`. No page count is stated anywhere.
  The supply-chain fact line opens the Controls section of `security.html` and reads "{pinned} of {shown} shown repositories pin every
  GitHub Action they use to a commit SHA, and {attest} have a workflow step that attests
  or verifies build provenance." The numbers are the `actions_sha_pinned`, `shown_repos`
  and `attestation` aggregates, each a count of shown repositories with facts whose
  control is true (repositories without workflows are not counted as pinned; the
  `attestation` pattern counts build-provenance attest steps and `gh attestation verify`
  steps, hence "attests or verifies"). The line is omitted unless all three aggregates are integers.
  `copy.claims_intro`, when set, is the lead paragraph of the home claims section.
- **projects/<slug>.html**: header (title, origin, status, repo link, release,
  pinned short SHA, collection date, fork ahead/behind and diffstat or the
  `upstream_ref`), The problem, What I built, Security claims, Known limits,
  Evidence (tests and counting method, quality scale or "not declared",
  coverage gate, controls, release assets, `gh attestation verify` command when
  attested, commit authorship), Decisions, reviewed images, Credit (license
  holders other than Sean), Read the code.
  The header scope list is `<dl class="scope">`: Repository, Release and Pinned
  commit values are wrapped in `<code>`, and the `upstream_ref` ("Derived from",
  `<dd class="derived">`) passes through `ctx.prose`, so backticks become `<code>`.
  From 64rem the head is a 12-column grid (title and summary in columns 1 to 8, the
  scope list as a cover-sheet rail in columns 9 to 12); below 40rem each `dt` stacks
  above its `dd`. Evidence is `<dl class="spec">` (`dt` 10rem) with release assets as
  `<ul class="assets">`. Prose sections keep a 68ch column with muted disc markers,
  and reviewed screenshots are full-width figures with a muted caption.
- **security.html**: H1 and intro, status definitions (`dl.legend`: 4 columns of
  10rem, 1fr, 10rem, 1fr from 64rem, 2 columns from 40rem, stacked below, strong rules
  top and bottom only), the claims register, opened by the register map and
  grouped by control family (each `h3#register-<family>` has a strong top rule; rows carry the evidence
  scope line), the threat-model index (`ul.threats`, project name in weight 600 then the
  linked document title), the controls matrix, then the diagram and its text table
  (`#diagram`). Each matrix `td` has one of
  `ctl-yes`, `ctl-no`, `ctl-na`; CSS hides the glyph span and draws the mark with
  borders only (check, cross, dash), and the visually hidden Yes, No or Not applicable
  text stays. The matrix is `table-layout: fixed` (name column 7rem, control columns
  1.5rem below 64rem so it fits 328px; from 64rem the name column is 12rem and the control
  columns share the rest), has a sticky header and a strong rule every fifth row. Every
  cell is `vertical-align: middle` and each mark is drawn centred on its cell
  (absolutely positioned at 50% and 50%), so marks line up in a row. Below 64rem
  (`max-width: 63.999rem`, the main layout breakpoint) the control column headers
  stay vertical because the longest single word (`SECURITY.md`) does not fit a control
  column between 48rem and 64rem; from 64rem the headers are horizontal, wrap only at
  spaces (`overflow-wrap: normal`, `word-break: normal`, `hyphens: manual`).
  The diagram section has a visible `h2` (`#diagram-h`) and is `aria-labelledby` it.
  Fixed headings that describe content fall back to a neutral label when the section
  is empty: "Repository controls", "Threat models" and "Claims register".
  Each matrix row-header repository link ends in a visually hidden " repository on
  GitHub" so link text names its destination. `#diagram .diagram-table` uses
  `content-visibility: auto` with `contain-intrinsic-size: auto 80rem` in `site.css`;
  `print.css` sets it back to `visible` so the whole binder prints. No section that holds link
  targets uses it, because a fragment link would land on the placeholder height.
- **method.html**: a `<dl class="spec">` under the H1 (one `<dt>`/`<dd>` per
  `copy.method` entry: the term through `esc()`, the text through `ctx.prose`; the
  `dl.spec` rules are shared with the project Evidence list), how facts are collected and counted, authorship totals,
  the selection rule, how to verify the site. The recipe is built in
  `render_policy.verify_html` from `person` in site.toml: `curl -fsSO` the
  `SHA256SUMS` file, `gh attestation verify SHA256SUMS --repo <handle>/<site_repo>`
  pinned with `--signer-workflow <repo>/.github/workflows/deploy.yml`,
  `--source-ref refs/heads/main` and `--deny-self-hosted-runners`, then a
  check that refuses any listed path that starts with `/`, contains a backslash or a
  colon, or has a `..` component, then a loop, run in a subshell so that `|| exit 1`
  cannot close an interactive zsh, that fetches every file `SHA256SUMS` lists (`awk`
  and `curl --create-dirs`),
  and only then `sha256sum -c SHA256SUMS`. Every step is chained with `&&`, so a failed
  attestation stops the recipe before anything is fetched or written. Two sentences say to run it in an empty
  folder with a signed-in `gh` CLI and that a pass proves the bytes came from
  deploy.yml on main on GitHub-hosted runners, not that the prose is true.
  Ends with a `#site-posture` section (`render_policy.posture_html`, h2 "The build enforces the
  page policy, and GitHub Pages limits what a static site can send"). Its prose is fixed in code and
  has no digits. The CSP and referrer policy are rendered inside `<code>` from
  `htmlrules.CSP_VALUE` and `htmlrules.REFERRER_VALUE`, so they cannot drift from the `CSP` gate.
  It explains why `default-src 'none'` needs `base-uri` and `form-action` set explicitly, then three
  lists: what every build checks (`NO-SCRIPT`, `CSP`, `FONT-HASH`, `OG-IMAGE`, `INTERNAL-LINK`, and
  the byte-identical second build, which only `ci.yml` runs), what every workflow follows (the rules
  `tests/test_workflows.py` enforces) and what GitHub Pages does not let the site do (no header
  CSP, so `frame-ancestors`, `report-uri` and `sandbox` are unavailable; no HSTS header, plain http
  gets a permanent redirect; no `X-Content-Type-Options` or `Permissions-Policy`;
  `Access-Control-Allow-Origin: *` on every response). It never mentions HSTS preload. The old
  `frame-ancestors` sentence in the verify section was absorbed into it; `frame-ancestors` appears
  once on the page. The tests are in `tests/test_build.py` (`test_site_posture_*`).
- **404.html**: root-absolute links only (Pages serves it at any depth).
- **robots.txt and sitemap.xml**: `build.write_discovery(ctx, out)` runs after `write_pages`.
  `robots.txt` is `User-agent: *`, `Allow: /` and `Sitemap: <site_url>/sitemap.xml`. `sitemap.xml`
  is a `urlset` with one `<loc>` each for `/`, `/security.html`, `/method.html`, `/projects/` and every
  featured `/projects/<slug>.html`, then every `[[private]]` page, in that order. Every URL is built from `person.site_url`
  (escaped with `esc()`). There is no `<lastmod>` (it would have to come from `collected_at`,
  which says when facts were read, not when a page changed) and `404.html` is never listed.
  Both files are in `SHA256SUMS`, and the `SITEMAP` post rule checks them against `dist/`.
- **.well-known/security.txt and the security.html `#disclosure` section**: opt-in. Both exist
  only when `content/site.toml` has `[security] private_reporting = true`, which Sean sets after
  enabling GitHub private vulnerability reporting on the site repository. `build.write_security_txt`
  writes the file after `write_pages` (ASCII, LF, unsigned) with exactly these fields in this
  order: `Contact: https://github.com/<handle>/<site_repo>/security/advisories/new` (it must pass
  `markup.link_allowed`), `Expires:` (`collected_at` plus `render_policy.SECURITY_TXT_DAYS`, 180,
  as `YYYY-MM-DDTHH:MM:SSZ` in UTC), `Preferred-Languages: en`, `Canonical: <site_url>/.well-known/security.txt`
  and `Policy: <site_url>/security.html#disclosure`. There is no email Contact, no Encryption line
  and no response time. If the contact URL is not allowed or `collected_at` does not parse, the
  build fails with a `BUILD` problem. `render_policy.disclosure_html` adds the section
  (`id="disclosure"`, wording fixed in code) with a link "Report a vulnerability privately" to the
  Contact URL and a link "security.txt" to `/.well-known/security.txt`. The file is in
  `SHA256SUMS` (the path is `.well-known/security.txt`, which the verify recipe's unsafe-path check
  accepts), the deploy workflow uploads hidden files, and the `SECURITY-TXT` post rule checks the
  result. `SECURITY.md` at the repository root tells reporters to use the Security tab and points
  to the `#disclosure` section; it makes no response-time promise.

## Trust-boundary diagram

An HTML panel generated by `sitelib/diagram.py` from the `transports` of the shown
projects in scope (`featured` or `all`; `security.html` uses `all`). It
replaced the earlier SVG drawing (wide and narrow variants, edge routing, line key and a
print-only table copy), which no longer exists.

- The panel is rendered with `top=3` under the security page's own H2, in the wide section
  `#diagram`.
- Layout, in DOM order (so the stacked phone layout reads top to bottom): `div.pd`
  holding `div.pd-zone.pd-devices` (Serial, Bluetooth LE), `div.pd-host`,
  `div.pd-zone.pd-lan` (LAN TCP, LAN UDP), `div.pd-boundary` (`role="separator"`,
  label "Trust boundary"), `div.pd-zone.pd-cloud` (HTTPS to vendor clouds). The panel
  emits no `section` elements and no `aria-labelledby`, so it adds no region landmarks. The
  boundary lies between the LAN and the vendor cloud. A section with no transports is
  omitted, and so is a zone with no sections.
- One connection block per kind, `div.pd-conn.pd-conn-<kind>`: a heading with a
  `span.pd-line.pd-line-<kind>` sample (`aria-hidden`), the title (Serial (RS-232,
  USB-serial); Bluetooth LE; LAN, TCP; LAN, UDP; HTTPS to vendor clouds) and a count
  "N × serial|BLE|TCP|UDP|HTTPS" equal to the number of transports listed. Every count
  chip is `span.pd-count` holding an `aria-hidden` visual ("N × word", or the bare combo
  number) and a `span.visually-hidden` with the spoken text (", N connections", ", N
  projects"). `span.pd-opt` and `span.pd-tag` are preceded by a visually-hidden ", ". Below it
  `ul.pd-ends` has one `li` per far end (most transports first, then name, case
  insensitive) holding the far end and `ul.pd-users`, one `li` per transport: the project
  title, linked to `/projects/<slug>.html` when the project has a page (tier `featured`,
  which includes promoted projects), and `span.pd-opt` "optional" for an `aux` transport.
- The host panel has a heading, `ul.pd-delivery` (one `li` per `hacs` or `attested`
  edge, such as "HACS: code, unsigned, into Home Assistant Core"), the subheading
  "Projects, grouped by the connections they make", and `div.pd-combos`: one
  `div.pd-combo` per distinct combination of outside kinds a project declares, kinds in the
  fixed order serial, ble, lan_tcp, lan_udp, cloud_https. `internal`
  does not count. Combos are ordered by number
  of kinds descending, then kind order; the empty combination is last, titled "No outside
  connection declared". Each shows, in a `p.pd-h-combo` (not a heading), a line sample per kind, the kinds
  joined by " + ", a project count, and `ul.pd-names` with the project names in case-insensitive order (a
  `span.pd-tag` "app" or "card" for those kinds). A `details.pd-inside` "Inside the host
  (N connections)" lists internal non-self edges as far end plus projects.
- Self edges (source and far end the same node) appear only in the text table.
- Zone and section headings are real elements; ids are `pd-<scope>-<zone>-h` and
  `pd-<scope>-<kind>-h`, so they are unique on a page. Heading levels continue the page
  outline: zones and the host take level `top` (3 on `security.html`, under an h2), connection
  headings and the host subheading `top + 1`. Combo titles are paragraphs, not headings.
  Styling uses the classes `pd-h-zone`, `pd-h-host`, `pd-h-conn`,
  `pd-h-combo` and `pd-sub`, never the tag.
- User lists flow inline; the U+00B7 separator follows every item but the last
  (`li:not(:last-child)::after`), so a wrapped line never starts with a dot. Project names
  in the host panel stand one to a line.
- Code-delivery edges: "HACS: code, unsigned" from a GitHub node into Core; for apps whose
  release is attested, "App image: attested" into the app container.

Implemented in `sitelib/diagram.py`:

- `model(projects, facts, scope)` with scope `featured` or `all` returns
  `{scope, zones, nodes, edges}`. Zones are always the four above. Nodes: Home Assistant
  Core always; "App container" for an `app` project; "Browser (dashboard cards)" in the
  LAN when a `card` project is in scope; one node per distinct far end (`to`) per zone;
  GitHub (Vendor cloud zone) only as the source of a code-delivery edge. `integration`,
  `analysis` and `docs` projects leave from Core. Every declared transport is exactly one
  edge (`kind`, `label` or the far end, `projects`, `aux`). The model feeds the panel
  and the text table.
- Code-delivery edges (kinds `hacs` and `attested`): `hacs` when an `integration` or `card`
  in scope has `facts.repos.<repo>.paths["hacs.json"]` true; `attested` when an `app` in
  scope has `release.attested` true. The collector adds `hacs.json` to the checked `paths`
  of every `integration` and `card` project.
- `panel_html(model, projects, scope, top=3)` returns the panel above.
- Invariant: every transport is one model edge and one text-table row; every non-self,
  non-delivery transport is exactly one `ul.pd-users` `li` (under its far end and section,
  or in `pd-inside` for `internal`); every delivery edge is one `pd-delivery` `li`; every
  in-scope project is in exactly one `pd-combo`; each section count equals its `li` count.
- `text_table(model)` returns the `<details class="diagram-table">` element holding a
  `table.stack`: every cell, the row header included (`From`), has a `data-label`, and
  empty Note cells are hidden when stacked (`td:empty`). It keeps every connection's label,
  such as ports.
- `diagram_html(model, projects, scope, top=3)` wraps the panel and then the `<details>` table in
  `<figure class="diagram-figure">` with the figcaption "Each connection is listed once
  under its type; the text version gives every connection with its detail." In print the
  text table and `pd-inside` are shown open, so no connection or port label is lost on
  paper; there is no print-only copy.
- The markup uses classes only (no `style` attributes, scripts or handlers).
- Styling (`static/site.css`): `.diagram-figure` is a container (`container-type:
  inline-size`) and the layout queries it, not the viewport. Panels are 1px `--rule-strong`
  boxes, the host 2px `--ink`; zone headings are small, muted, weight 600; a section
  heading holds the line sample, the title and a right-aligned muted count; far ends are
  weight 600 ink; user lists are muted and inline; `pd-opt` and `pd-tag` are small bordered labels. Line samples are CSS
  borders on `.pd-line-<kind>`: serial 4px solid `--muted`, ble 2px dotted `--muted`,
  lan_tcp 2px solid `--muted`, lan_udp 2px dashed `--muted`, cloud_https 5px double
  `--ink`, hacs 2px dashed `--ink`, attested 2px solid `--ink`.
- Below 56rem of figure width everything stacks in DOM order and the boundary is a
  horizontal 2px dashed `--boundary` rule with its label right-aligned. In an
  `@container (min-width: 56rem)` rule `.pd` is a grid of five tracks
  (`minmax(0,1fr) minmax(0,1.6fr) minmax(0,1.2fr) 1.25rem minmax(0,1.2fr)`, stretched to one height),
  each part placed in its own column so an omitted zone leaves its track empty. One
  connector per side panel is drawn by a pseudo-element across the gap toward the host
  (devices and LAN 2px `--muted`; the cloud connector crosses the boundary to the LAN as
  5px double `--ink`), and the boundary is a vertical 2px dashed `--boundary` line with
  its label set vertically and offset 3.5rem from the top so the cloud connector (2.5rem down)
  does not strike through it. Project name lists (`pd-users`, `pd-names`) use a 0.5rem row gap and
  inline-block links with block padding for tap spacing.
- Forced colours: line samples, connectors and the boundary set `forced-color-adjust:
  none` and `CanvasText` borders. The diagram uses the full
  main width.

## Visual system

- Ground pure white, dark theme near-black; near-black ink; one muted ink;
  hairline rules; one deep link colour; a navy cover ground on the home page and as a band
  across the top of every other page; the trust-boundary red as the single sharp accent. Red is reserved for the trust boundary and no status uses it.
  Status colours each pair with a word and a shape so colour is never the only
  signal. Each shape is a border-only `::before` on `.status` (no backgrounds, so it
  prints and survives forced colours, where it takes `CanvasText`): enforced a filled
  square, best_effort a half-filled square, cosmetic a hollow square, advisory a
  filled triangle, intent a hollow diamond, unverified a hollow circle. The glyph
  span inside `.status` is hidden when CSS applies and is the no-CSS fallback
  (`STATUS_INFO` in `render.py`): ■ ◧ □ ▲ ◇ ○ in that order. The security legend
  `<dt>` elements carry the same `status status-<key>` classes. Theme follows
  `prefers-color-scheme`. `--rule` (row separators) and `--surface` (code blocks) are
  intentionally not gated by CONTRAST; `--rule-strong` draws structural lines. The root
  font size steps from 100% to 106.25% at `min-width: 64rem`. `tests/test_css.py` pins
  every token and checks contrast on both `--bg` and `--surface`.
- Type: IBM Plex Sans (`@ibm/plex-sans-variable` 1.0.0, one variable roman file,
  `IBMPlexSansVar-Roman-Latin1.woff2`, weights 100 to 700, widths 85% to 100%) and
  IBM Plex Mono (`@ibm/plex-mono` 2.5.0, `IBMPlexMono-Regular-Latin1.woff2`, weight
  400 only). Both are IBM's unmodified Latin1 split files, never subset, converted
  or edited, and are listed with their sha256 in `static/fonts/LOCK`.
  `static/fonts/OFL.txt` is IBM's `LICENSE.txt` with line endings normalised to LF.
  There is no italic and `html { font-synthesis: none; }` stops the browser from
  faking one, or a bold. `@font-face` rules at the top of `static/site.css` use
  no `local()` sources for Plex itself. Two metric-matched fallback faces, "Plex
  Sans Fallback" (local Arial, `size-adjust` 100.83%, ascent 101.66%, descent
  27.27%) and "Plex Mono Fallback" (local Courier New, `size-adjust` 100%, ascent
  102.5%, descent 27.5%), both with `line-gap-override: 0%`, keep layout shift
  small while the files load. `--sans` and `--mono` in `:root` carry the stacks:
  `"IBM Plex Sans", "Plex Sans Fallback", system-ui, "Segoe UI", Roboto, sans-serif`
  and `"IBM Plex Mono", "Plex Mono Fallback", ui-monospace, "Cascadia Mono", Menlo,
  Consolas, monospace`. Body uses `--sans`; `code` and `pre` use `--mono`.
- Scale: the cover name is 4rem (3.25rem from 40rem, 2.5rem below), H1 2.5rem, H2 1.625rem,
  H3 1.25rem; sections have 4rem of padding from 64rem and 2.5rem below.
- Layout: 72rem maximum width, 12-column grid, prose at most 68ch with an
  evidence rail beside it on wide screens; ruled rows, no cards, shadows, icons
  or gradients; H2s are sentence-case statements. Works at 360px wide with no
  horizontal scroll; long code, SHAs and repository names wrap
  (`overflow-wrap: anywhere`); tables either fit or stack as definition lists.
- Accessibility: skip link, visible `:focus-visible`, one H1 per page, `lang`,
  reduced motion respected (there is no motion).
- Print stylesheet (`static/print.css`, `media="print"`): a `:root` block repeats the
  light tokens of `site.css` (a test in `tests/test_css.py` keeps them equal) with every
  `--status-*` set to `#000`, so a dark-mode reader prints black on white; `@page` sets
  margins `15mm 16mm 16mm` and no size. Body is 9.5pt/1.38 Plex Sans, code 8.5pt Plex
  Mono, links black and not underlined.
  - The index prints as a resume: `.cover-said`, Experience, Risk decisions and Work stay. The
    header, the checkable side of the cover, `#claims`, `#writing`, `#how`, `#contact`,
    kickers, the work introduction, project summaries and `.print-hide` are hidden, and no link address is appended
    after the cover. Risk decisions start the second page. The `--cover-*` tokens take the light values, so it prints dark on white.
    The projects page prints normally.
  - `main a[href^="http"]` prints its address after the text in 8pt mono; root-relative
    links inside `main section` and `main article` print
    `https://trooperthorn.github.io` plus the path; `mailto:` links, the brand, the
    breadcrumb and the register map print nothing extra.
  - Project and security pages print as an evidence binder: one column, rails inline,
    claims `break-inside: avoid`, and each Code and Test permalink in full at 7pt mono.
    The panel prints as it is, and its two `<details>` (the text table and "Inside the
    host") print open (`::details-content` made visible), so the binder carries every
    connection with its ports.

- Share card: `static/og-card.png` (1200x630) is rendered from `docs/og-card.svg`
  (not published; its two font `url()` values point at `../static/fonts/`) and pinned in
  `static/IMAGES.LOCK`, whose names are relative to `static/`. To re-render after editing
  the SVG, run
  `chrome --headless=new --disable-gpu --hide-scrollbars --force-device-scale-factor=1 --window-size=1200,630 --screenshot=<png> file:///<docs/og-card.svg>`,
  copy the PNG over `static/og-card.png`, and regenerate the lock from inside `static/`
  (`cd static && sha256sum og-card.png > IMAGES.LOCK`). `check.py --pre` fails until the
  lock matches.

## Workflows

All actions pinned to full commit SHAs with a version comment; top-level
`permissions: {}`; each job requests only what it needs; every checkout sets
`persist-credentials: false`; workflow expressions reach shell scripts only
through `env`, never inside a `run:` script. `tests/test_workflows.py` enforces
these rules line by line, so a change that breaks one fails the unit tests.

- `ci.yml` (pull request, push to main; `contents: read`): on Python 3.14,
  unittest, ruff (installed with `--require-hashes` from
  `.github/ruff-requirements.txt`), `check --pre`, build, `check --post`, build
  again into `$RUNNER_TEMP`, and `diff -r` of the two builds.
- `deploy.yml` (push to main, manual; concurrency group `pages`, never
  cancelled): the build job (`contents: read`, `id-token: write`,
  `attestations: write`) runs unittest, `check --pre --strict`, build,
  `check --post --strict`, attests `dist/SHA256SUMS`, and uploads `dist/` as the
  Pages artifact with hidden files (`.nojekyll` is listed in `SHA256SUMS`). The
  deploy job (`pages: write`, `id-token: write`) deploys it. The strict FRESH
  rule means a deploy fails when facts are more than 21 days old.
- The repository's primary is a Forgejo server; GitHub is its mirror and deploys from
  the mirrored push. `ci.yml` and `refresh.yml` also exist in `.forgejo/workflows/`.
  The refresh runs only there, as the `release-bot` user with a read-only GitHub
  token (`GH_READ_TOKEN`); the GitHub copy below is disabled.
- `refresh.yml` (Mondays 06:00 UTC, manual; `contents: write`,
  `pull-requests: write`): copies the current facts, runs `collect.py` with the
  job token, then the same gates as deploy, including `--strict`, because a pull
  request opened with the job token does not trigger `ci.yml`. When `facts.json`
  changed it pushes `refresh/<run id>` and opens a pull request whose body is the
  `drift.py` report (also written to the job summary). It never deploys and
  never merges; Sean merges. A newly public repository that is neither shown
  nor excluded fails the completeness gate, so the run fails and no pull
  request opens until it is classified.
- `.github/dependabot.yml`: weekly updates for `github-actions` and for the
  `pip` lint pin.

## Security posture of the site itself

No JavaScript, cookies, analytics or third-party requests. CSP as above.
`referrer: no-referrer`. Fonts self-hosted with pinned hashes. Facts and
`SHA256SUMS` published with the site, and `SHA256SUMS` carries a build
provenance attestation that a reader can verify.
