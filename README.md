# trooperthorn.github.io

Source for https://trooperthorn.github.io, a portfolio of Home Assistant
integrations, apps, dashboard cards and fork improvements, and the security
engineering behind them.

The site makes one promise to its readers: no number and no security claim on it
is typed by hand. A collector reads the public repositories, records what it
finds in `data/facts.json`, and the build renders the pages from that file and
from the hand-written text in `content/`. A check gate refuses to build when a
claim lacks evidence, a number is typed into prose, a link points somewhere it
should not, or the output breaks the site's own security policy.

## How it works

| Step | Command | Network |
|---|---|---|
| Collect facts from public GitHub | `python tools/collect.py` | yes |
| Check content against facts | `python tools/check.py --pre` | no |
| Build the site into `dist/` | `python tools/build.py` | no |
| Check the built output | `python tools/check.py --post` | no |
| Preview | `python -m http.server -d dist 8000` | no |

Everything is Python standard library, version 3.11 or later. There is nothing
to install.

Tests:

```
python -m unittest discover -s tests -t .
```

The design, schemas and every gate rule are documented in
[docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).

## Licence

Code in `tools/` and `tests/` is under the MIT licence in `LICENSE`. The text in
`content/` describes Sean T. Martinez's own work and is not licensed for reuse.
Fonts in `static/fonts/` are under the SIL Open Font License; see
`static/fonts/OFL.txt`.
