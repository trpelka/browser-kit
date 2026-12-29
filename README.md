# browser-kit [![tests](https://github.com/trpelka/browser-kit/actions/workflows/tests.yml/badge.svg)](https://github.com/trpelka/browser-kit/actions/workflows/tests.yml)


Reliable, config-driven browser tasks for:

- **capture** — save a page as evidence: full-page screenshot, HTML, visible
  text and a JSON record with time, final URL, HTTP status and errors.
- **check** — check a page for required fields (text, regex, CSS selector) and
  get a pass/fail table.
- **locale_qa** — compare pages in several languages and flag lines that are
  still in the reference language. Check glossary terms too.
- **diff** — run again later and see which lines of a page changed.

You change a JSON file to adjust the tool. You do not change code.

## Install

Python 3.10+ and Playwright with Chromium.

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/python -m playwright install chromium
```

Use `.venv/bin/python -m browser_kit ...` below, or activate the venv and use
`python -m browser_kit ...`. You can also run `pip install -e .` to get the
`browser-kit` command.

## Quick start

```bash
# Make a task file from a template
.venv/bin/python -m browser_kit new capture my-capture > tasks/my-capture.json
.venv/bin/python -m browser_kit new check my-check > tasks/my-check.json
.venv/bin/python -m browser_kit new locale_qa my-locale-qa > tasks/my-locale-qa.json
.venv/bin/python -m browser_kit new diff my-diff > tasks/my-diff.json

# Edit the JSON file, then run it
.venv/bin/python -m browser_kit run tasks/my-capture.json --out out

# Tests
.venv/bin/python -m unittest discover -s tests -v
```

There are ready examples in `tasks/`:
`capture.example.json`, `check.example.json`, `locale-qa.example.json`,
`diff.example.json`. Change the URLs and selectors for your pages.

Output goes to `out/<task-name>/`:

```
out/<task-name>/
  report.md          summary for people
  report.json        the same data, for scripts
  screenshots/<id>.png
  html/<id>.html
  text/<id>.txt
  snapshots/<id>.txt  (diff tasks: last run)
```

## Exit codes

| Code | Meaning |
| --- | --- |
| `0` | Run completed and `ok` is true (all pages captured, all required checks passed, no failed glossary rules) |
| `1` | Run completed but `ok` is false (page error, HTTP 4xx/5xx, a required check failed, a glossary rule failed) |
| `2` | Bad task file, missing environment variable, or Playwright/Chromium problem |

## Task file

Common fields:

| Field | Meaning |
| --- | --- |
| `name` | Task name: lowercase letters, digits, hyphens. Becomes the output folder name |
| `kind` | `capture`, `check`, `locale_qa` or `diff` |
| `viewport` | `{"width": 1280, "height": 900}` (default) |
| `timeout_ms` | Timeout for navigation and waits, 1000–120000 (default 20000) |
| `retries` | Retries per page on error, 0–3 (default 1) |
| `headers_from_env` | Optional map: header name → environment variable name. Use this for tokens or keys |
| `pages` | List of pages; each has `id`, `url` (http/https), and optional `wait_for` (CSS selector), `wait_ms` (0–10000), `notes` |

### capture

Saves the screenshot, HTML, text and a report entry for each page. Use `wait_for`
to wait until a part of the page exists, and `wait_ms` for extra time after
load. HTTP 4xx/5xx marks the page as an error.

### check

Each page needs a non-empty `checks` list:

```json
{"name": "EU responsible person", "kind": "text", "pattern": "responsible person", "ignore_case": true, "required": true}
{"name": "Manufacturer name", "kind": "selector", "selector": ".manufacturer", "required": true}
{"name": "Contact email", "kind": "regex", "pattern": "[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\\.[A-Za-z]{2,}", "required": true}
```

- `text`: the visible page text must contain `pattern`.
- `regex`: a regular expression must match the visible page text.
- `selector`: the CSS selector must exist. Add `pattern` to also require words
  inside that element.
- `required`: default `true`. A failed optional check is shown as
  `missing (optional)` and does not fail the run.
- `ignore_case`: default `true` for `text`, `regex` and selector `pattern`.

### locale_qa

```json
{
  "reference_locale": "en",
  "untranslated_min_length": 25,
  "glossary": {"de": {"must_contain": ["Sicherheitshinweise"], "must_not_contain": ["Coming soon"]}},
  "pages": [
    {"id": "home-en", "locale": "en", "url": "https://example.com/"},
    {"id": "home-de", "locale": "de", "url": "https://example.com/de/"}
  ]
}
```

- Each page needs `locale`.
- Lines in a target page that are identical to a line in the reference page
  and at least `untranslated_min_length` characters long are listed as
  possible untranslated text. This is a hint for review, not proof.
- `must_contain` missing or `must_not_contain` present fails the run.
- An `html lang` value that does not match the page `locale` gives a WARN.
  It does not fail the run.
- A missing reference page fails the run.

### diff

Each page's text is saved in `snapshots/<id>.txt`. On the next run, the tool
lists added and removed non-empty lines and updates the snapshot. The first run
saves the snapshot and says so. A failed page does not overwrite its snapshot.

## Reliability features

- Clear timeout and wait rules; one retry by default on page errors.
- Every run writes `report.md` and `report.json`, also when a page fails.
- Each page record has UTC capture time, requested and final URL, HTTP status,
  title, `html lang`, console errors and failed requests.
- Files are written only under `out/<name>/`. Names and page IDs are limited to
  lowercase letters, digits and hyphens, so a task cannot write elsewhere.
- Header values are read from environment variables and are never written to
  reports. Only header names are recorded.
- Chromium runs headless. `--no-sandbox` is added only when the user is root
  (for example in a container).
- Input is checked before the browser starts. Bad tasks exit with code 2 and a
  clear message.

## Limits and safe use

- This is not a large-scale scraper. It opens a small list of pages for
  evidence, checks, locale QA or change monitoring.
- It does not solve CAPTCHAs, create accounts or get past paywalls. Do not use
  it for mass applications, spam or pages whose terms forbid automation.
- Login-protected pages: add a token with `headers_from_env`, or adjust the
  tool later for your cookie flow. Never put secrets in task files.
- Locale QA compares visible text. Canvas text, images and meta tags are not
  checked. Connect a glossary term list to your own style guide.
- The tool does not judge whether a quote or check result is true. Read the
  report and check important pages yourself.

## License

MIT
