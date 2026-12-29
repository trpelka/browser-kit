import os
from datetime import datetime, timezone
from pathlib import Path

from .diffing import diff_lines
from .locale import find_untranslated, glossary_findings, text_blocks
from .model import TaskError, resolve_headers, selector_list
from .report import write_report
from .rules import evaluate_checks, required_failures

SUBDIRS = ("screenshots", "html", "text", "snapshots")


def _utc_now():
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _launch_args():
    args = ["--disable-dev-shm-usage"]
    if hasattr(os, "geteuid") and os.geteuid() == 0:
        args.append("--no-sandbox")
    return args


def _capture_page(browser, task, page_cfg, base, headers, viewport, timeout, retries):
    kind = task["kind"]
    pid = page_cfg["id"]
    result = {
        "id": pid,
        "url": page_cfg["url"],
        "final_url": "",
        "status": None,
        "ok": False,
        "error": "",
        "title": "",
        "lang": "",
        "captured_at": "",
        "screenshot": f"screenshots/{pid}.png",
        "html": f"html/{pid}.html",
        "text": f"text/{pid}.txt",
        "console_errors": [],
        "failed_requests": [],
        "_text": "",
        "_selectors": {},
    }
    if page_cfg.get("locale"):
        result["locale"] = page_cfg["locale"]
    if page_cfg.get("notes"):
        result["notes"] = page_cfg["notes"]

    last_error = ""
    for _attempt in range(retries + 1):
        context = None
        try:
            context = browser.new_context(
                viewport=viewport,
                extra_http_headers=headers or None,
            )
            page = context.new_page()
            console_errors = []
            failed_requests = []

            def on_console(msg, bucket=console_errors):
                if msg.type == "error":
                    bucket.append(msg.text[:300])

            def on_request_failed(req, bucket=failed_requests):
                if not req.url.startswith("data:"):
                    bucket.append(f"{req.method} {req.url[:200]}")

            page.on("console", on_console)
            page.on("requestfailed", on_request_failed)

            response = page.goto(
                page_cfg["url"], wait_until="domcontentloaded", timeout=timeout
            )
            status = response.status if response is not None else None
            result["status"] = status
            if status is not None and status >= 400:
                raise RuntimeError(f"HTTP {status} for {page_cfg['url']}")

            if page_cfg.get("wait_for"):
                page.wait_for_selector(
                    page_cfg["wait_for"], state="attached", timeout=timeout
                )
            try:
                page.wait_for_load_state("load", timeout=5000)
            except Exception:
                pass
            if page_cfg.get("wait_ms"):
                page.wait_for_timeout(page_cfg["wait_ms"])

            result["final_url"] = page.url
            result["title"] = page.title()
            try:
                result["lang"] = (
                    page.evaluate(
                        "() => (document.documentElement && document.documentElement.lang) || ''"
                    )
                    or ""
                )
            except Exception:
                result["lang"] = ""
            try:
                text = page.inner_text("body")
            except Exception:
                text = ""
            result["_text"] = text

            selector_texts = {}
            for selector in selector_list(page_cfg):
                try:
                    locator = page.locator(selector)
                    if locator.count() > 0:
                        selector_texts[selector] = locator.first.inner_text(timeout=2000)
                    else:
                        selector_texts[selector] = None
                except Exception:
                    selector_texts[selector] = None
            result["_selectors"] = selector_texts

            html = page.content()
            (base / result["html"]).write_text(html, encoding="utf-8")
            (base / result["text"]).write_text(text, encoding="utf-8")
            page.screenshot(path=str(base / result["screenshot"]), full_page=True)

            result["console_errors"] = console_errors[:20]
            result["failed_requests"] = failed_requests[:20]
            result["captured_at"] = _utc_now()
            result["ok"] = True
            result["error"] = ""
            break
        except Exception as exc:
            first_line = str(exc).splitlines()[0][:300] if str(exc) else ""
            last_error = f"{type(exc).__name__}: {first_line}".strip()
        finally:
            if context is not None:
                try:
                    context.close()
                except Exception:
                    pass

    if not result["ok"]:
        result["error"] = last_error
    if kind == "check" and result["ok"]:
        result["checks"] = evaluate_checks(
            page_cfg.get("checks", []), result["_text"], result["_selectors"]
        )
    return result


def _apply_locale(task, pages):
    """Add untranslated hints and glossary results. Return findings for the report."""
    reference_locale = task.get("reference_locale", "en")
    min_length = task.get("untranslated_min_length", 25)
    glossary = task.get("glossary", {})
    findings = []

    reference_pages = [
        page
        for page in pages
        if page["ok"]
        and str(page.get("locale", "")).lower() == reference_locale.lower()
    ]
    reference_blocks = []
    for page in reference_pages:
        reference_blocks.extend(text_blocks(page["_text"]))
    if not reference_pages:
        findings.append(
            {
                "page": "",
                "locale": reference_locale,
                "rule": "reference",
                "term": f"no page was captured for reference locale {reference_locale!r}",
                "passed": False,
                "severity": "fail",
            }
        )

    for page in pages:
        if not page["ok"]:
            continue
        locale = str(page.get("locale", ""))
        blocks = text_blocks(page["_text"])
        if reference_pages and locale.lower() != reference_locale.lower():
            page["untranslated"] = find_untranslated(reference_blocks, blocks, min_length)
        else:
            page["untranslated"] = []

        if page["lang"] and locale:
            html_lang = page["lang"].strip().lower().split("-")[0]
            page_locale = locale.strip().lower().split("-")[0]
            if html_lang != page_locale:
                findings.append(
                    {
                        "page": page["id"],
                        "locale": locale,
                        "rule": "lang",
                        "term": f"html lang={page['lang']!r} but page locale={locale!r}",
                        "passed": False,
                        "severity": "warn",
                    }
                )

        rules = glossary.get(locale) or {}
        for item in glossary_findings(page["_text"], rules):
            passed = item["passed"]
            findings.append(
                {
                    "page": page["id"],
                    "locale": locale,
                    "rule": item["rule"],
                    "term": item["term"],
                    "passed": passed,
                    "severity": "pass" if passed else "fail",
                }
            )
    return findings


def _apply_diff(pages, base):
    for page in pages:
        if not page["ok"]:
            page["diff"] = None
            continue
        snapshot = base / "snapshots" / f"{page['id']}.txt"
        new_text = page["_text"]
        if snapshot.exists():
            old_text = snapshot.read_text(encoding="utf-8")
            page["diff"] = {"first_run": False, **diff_lines(old_text, new_text)}
        else:
            page["diff"] = {"first_run": True, "added": [], "removed": []}
        snapshot.write_text(new_text, encoding="utf-8")


def _overall_ok(kind, pages, findings):
    if not all(page["ok"] for page in pages):
        return False
    if kind == "check":
        return all(not required_failures(page.get("checks", [])) for page in pages)
    if kind == "locale_qa":
        return all(item.get("severity") != "fail" for item in findings)
    return True


def run_task(task, out_root, environ=None):
    """Run one validated task. Write report.md and report.json. Return the result."""
    started = _utc_now()
    headers = resolve_headers(task, environ)
    base = Path(out_root) / task["name"]
    base.mkdir(parents=True, exist_ok=True)
    for sub in SUBDIRS:
        (base / sub).mkdir(exist_ok=True)

    from playwright.sync_api import sync_playwright

    kind = task["kind"]
    viewport = task.get("viewport", {"width": 1280, "height": 900})
    timeout = task.get("timeout_ms", 20000)
    retries = task.get("retries", 1)
    pages_out = []
    findings = []

    with sync_playwright() as pw:
        try:
            browser = pw.chromium.launch(headless=True, args=_launch_args())
        except Exception as exc:
            first_line = str(exc).splitlines()[0][:300] if str(exc) else ""
            raise TaskError(
                f"cannot start Chromium: {first_line}. "
                "Run: python -m playwright install chromium"
            ) from exc
        try:
            for page_cfg in task["pages"]:
                pages_out.append(
                    _capture_page(
                        browser, task, page_cfg, base, headers, viewport, timeout, retries
                    )
                )
        finally:
            browser.close()

    if kind == "locale_qa":
        findings = _apply_locale(task, pages_out)
    elif kind == "diff":
        _apply_diff(pages_out, base)

    ok = _overall_ok(kind, pages_out, findings)
    for page in pages_out:
        page.pop("_text", None)
        page.pop("_selectors", None)

    result = {
        "name": task["name"],
        "kind": kind,
        "ok": ok,
        "started_at": started,
        "finished_at": _utc_now(),
        "headers": sorted(headers),
        "pages": pages_out,
        "findings": findings,
    }
    write_report(result, base)
    return result
