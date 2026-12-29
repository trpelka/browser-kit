import argparse
import json
import sys
from pathlib import Path

from .model import (
    DEFAULT_MIN_UNTRANSLATED,
    DEFAULT_RETRIES,
    DEFAULT_TIMEOUT_MS,
    DEFAULT_VIEWPORT,
    KINDS,
    TaskError,
    load_task,
    validate_task,
)
from .runner import run_task


def template(kind, name):
    task = {
        "name": name,
        "kind": kind,
        "viewport": dict(DEFAULT_VIEWPORT),
        "timeout_ms": DEFAULT_TIMEOUT_MS,
        "retries": DEFAULT_RETRIES,
    }
    if kind == "capture":
        task["pages"] = [
            {
                "id": "home",
                "url": "https://example.com/",
                "wait_for": "body",
                "wait_ms": 0,
                "notes": "Replace with the page you want to keep as evidence.",
            }
        ]
    elif kind == "check":
        task["pages"] = [
            {
                "id": "product",
                "url": "https://example.com/product",
                "wait_for": "body",
                "checks": [
                    {
                        "name": "Manufacturer name",
                        "kind": "selector",
                        "selector": ".manufacturer",
                        "required": True,
                    },
                    {
                        "name": "Contact email",
                        "kind": "regex",
                        "pattern": "[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\\.[A-Za-z]{2,}",
                        "ignore_case": True,
                        "required": True,
                    },
                    {
                        "name": "EU responsible person",
                        "kind": "text",
                        "pattern": "responsible person",
                        "ignore_case": True,
                        "required": True,
                    },
                    {
                        "name": "Safety warnings",
                        "kind": "text",
                        "pattern": "warning",
                        "ignore_case": True,
                        "required": False,
                    },
                ],
            }
        ]
    elif kind == "locale_qa":
        task["reference_locale"] = "en"
        task["untranslated_min_length"] = DEFAULT_MIN_UNTRANSLATED
        task["glossary"] = {
            "de": {
                "must_contain": ["Sicherheitshinweise"],
                "must_not_contain": ["Coming soon"],
            }
        }
        task["pages"] = [
            {"id": "home-en", "locale": "en", "url": "https://example.com/"},
            {"id": "home-de", "locale": "de", "url": "https://example.com/de/"},
        ]
    elif kind == "diff":
        task["pages"] = [
            {
                "id": "home",
                "url": "https://example.com/",
                "wait_for": "body",
                "notes": "Run again later. The tool compares the text and keeps a snapshot.",
            }
        ]
    return task


def main(argv=None):
    parser = argparse.ArgumentParser(
        prog="browser-kit",
        description=(
            "Reliable, config-driven page capture, page checks, locale QA and "
            "change diffs."
        ),
    )
    sub = parser.add_subparsers(dest="command", required=True)

    run_cmd = sub.add_parser("run", help="run a task JSON file")
    run_cmd.add_argument("task", help="path to the task JSON file")
    run_cmd.add_argument("--out", default="out", help="output folder")

    new_cmd = sub.add_parser("new", help="print a task template")
    new_cmd.add_argument("kind", choices=KINDS, help="task kind")
    new_cmd.add_argument("name", help="task name (lowercase letters, digits, hyphens)")

    args = parser.parse_args(argv)
    if args.command == "new":
        print(json.dumps(template(args.kind, args.name), indent=2, ensure_ascii=False))
        return 0

    try:
        task = load_task(args.task)
    except TaskError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 2

    errors = validate_task(task)
    if errors:
        print("Task file has errors:", file=sys.stderr)
        for error in errors:
            print(f"- {error}", file=sys.stderr)
        return 2

    try:
        result = run_task(task, args.out)
    except TaskError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 2
    except ModuleNotFoundError as exc:
        if exc.name == "playwright" or (exc.name or "").startswith("playwright."):
            print(
                "Error: Playwright is not installed. Run: "
                "pip install -r requirements.txt && python -m playwright install chromium",
                file=sys.stderr,
            )
            return 2
        raise

    base = Path(args.out) / task["name"]
    print(f'Result: {"OK" if result["ok"] else "NOT OK"}')
    print(f"Wrote {base / 'report.md'}")
    print(f"Wrote {base / 'report.json'}")
    for page in result["pages"]:
        if not page["ok"]:
            print(f'- {page["id"]}: {page["error"]}')
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
