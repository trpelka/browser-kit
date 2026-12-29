import json
import os
import re
from urllib.parse import urlparse

KINDS = ("capture", "check", "locale_qa", "diff")
CHECK_KINDS = ("selector", "text", "regex")

SLUG_RE = re.compile(r"^[a-z0-9][a-z0-9-]{0,63}$")
HEADER_RE = re.compile(r"^[A-Za-z0-9-]+$")
ENV_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")

DEFAULT_VIEWPORT = {"width": 1280, "height": 900}
DEFAULT_TIMEOUT_MS = 20000
DEFAULT_RETRIES = 1
DEFAULT_MIN_UNTRANSLATED = 25


class TaskError(Exception):
    """The task file or the environment is not valid."""


def is_slug(value):
    return isinstance(value, str) and bool(SLUG_RE.match(value))


def _is_int(value, low=None, high=None):
    if not isinstance(value, int) or isinstance(value, bool):
        return False
    if low is not None and value < low:
        return False
    if high is not None and value > high:
        return False
    return True


def load_task(path):
    try:
        with open(path, encoding="utf-8-sig") as handle:
            data = json.load(handle)
    except OSError as exc:
        raise TaskError(f"cannot read {path}: {exc.strerror or exc}") from exc
    except json.JSONDecodeError as exc:
        raise TaskError(
            f"{path} is not valid JSON: line {exc.lineno}, column {exc.colno}: {exc.msg}"
        ) from exc
    if not isinstance(data, dict):
        raise TaskError(f"{path} must contain one JSON object")
    return data


def _validate_check(rule, where, errors):
    if not isinstance(rule, dict):
        errors.append(f"{where} must be an object")
        return
    name = rule.get("name")
    if not isinstance(name, str) or not name.strip():
        errors.append(f"{where}: missing name")
    kind = rule.get("kind")
    if kind not in CHECK_KINDS:
        errors.append(f"{where}: kind must be one of: {', '.join(CHECK_KINDS)}")
        return
    if kind == "selector":
        selector = rule.get("selector")
        if not isinstance(selector, str) or not selector.strip():
            errors.append(f"{where}: selector is required")
        if "pattern" in rule and not isinstance(rule["pattern"], str):
            errors.append(f"{where}: pattern must be a string")
    else:
        pattern = rule.get("pattern")
        if not isinstance(pattern, str) or not pattern:
            errors.append(f"{where}: pattern is required")
        elif kind == "regex":
            try:
                re.compile(pattern)
            except re.error as exc:
                errors.append(f"{where}: bad regex: {exc}")
    if "required" in rule and not isinstance(rule["required"], bool):
        errors.append(f"{where}: required must be true or false")
    if "ignore_case" in rule and not isinstance(rule["ignore_case"], bool):
        errors.append(f"{where}: ignore_case must be true or false")


def validate_task(task):
    """Return a list of error strings. An empty list means the task is valid."""
    errors = []
    if not isinstance(task, dict):
        return ["task must be a JSON object"]

    if not is_slug(task.get("name")):
        errors.append("name must use lowercase letters, digits and hyphens (max 64)")
    kind = task.get("kind")
    if kind not in KINDS:
        errors.append("kind must be one of: " + ", ".join(KINDS))
        return errors

    viewport = task.get("viewport", DEFAULT_VIEWPORT)
    if (
        not isinstance(viewport, dict)
        or not _is_int(viewport.get("width"), 320, 4000)
        or not _is_int(viewport.get("height"), 240, 4000)
    ):
        errors.append("viewport must have whole numbers width (320-4000) and height (240-4000)")

    if not _is_int(task.get("timeout_ms", DEFAULT_TIMEOUT_MS), 1000, 120000):
        errors.append("timeout_ms must be a whole number from 1000 to 120000")
    if not _is_int(task.get("retries", DEFAULT_RETRIES), 0, 3):
        errors.append("retries must be a whole number from 0 to 3")

    headers = task.get("headers_from_env", {})
    if not isinstance(headers, dict):
        errors.append("headers_from_env must be an object of header name to env var name")
    else:
        for header, env in headers.items():
            if not isinstance(header, str) or not HEADER_RE.match(header):
                errors.append(f"headers_from_env: bad header name {header!r}")
            if not isinstance(env, str) or not ENV_RE.match(env):
                errors.append(f"headers_from_env[{header}]: bad env var name {env!r}")

    pages = task.get("pages")
    if not isinstance(pages, list) or not pages:
        errors.append("pages must be a non-empty list")
        pages = []

    seen_ids = set()
    for index, page in enumerate(pages, 1):
        where = f"pages[{index}]"
        if not isinstance(page, dict):
            errors.append(f"{where} must be an object")
            continue
        pid = page.get("id")
        if not is_slug(pid):
            errors.append(f"{where}: id must use lowercase letters, digits and hyphens")
        elif pid in seen_ids:
            errors.append(f"{where}: duplicate id {pid!r}")
        else:
            seen_ids.add(pid)
        url = page.get("url")
        parsed = urlparse(url) if isinstance(url, str) else None
        if not parsed or parsed.scheme not in ("http", "https") or not parsed.netloc:
            errors.append(f"{where}: url must start with http:// or https://")
        if "wait_for" in page and (
            not isinstance(page["wait_for"], str) or not page["wait_for"].strip()
        ):
            errors.append(f"{where}: wait_for must be a CSS selector string")
        if "wait_ms" in page and not _is_int(page["wait_ms"], 0, 10000):
            errors.append(f"{where}: wait_ms must be a whole number from 0 to 10000")
        if kind == "locale_qa":
            if not isinstance(page.get("locale"), str) or not page["locale"].strip():
                errors.append(f"{where}: locale is required for locale_qa (for example en or de)")
        if kind == "check":
            checks = page.get("checks")
            if not isinstance(checks, list) or not checks:
                errors.append(f"{where}: checks must be a non-empty list for kind 'check'")
                continue
            for cindex, rule in enumerate(checks, 1):
                _validate_check(rule, f"{where}.checks[{cindex}]", errors)

    if kind == "locale_qa":
        ref = task.get("reference_locale", "en")
        if not isinstance(ref, str) or not ref.strip():
            errors.append("reference_locale must be a language code, for example en")
        if not _is_int(task.get("untranslated_min_length", DEFAULT_MIN_UNTRANSLATED), 8, 200):
            errors.append("untranslated_min_length must be a whole number from 8 to 200")
        glossary = task.get("glossary", {})
        if not isinstance(glossary, dict):
            errors.append("glossary must be an object of locale to rules")
        else:
            for locale, rules in glossary.items():
                if not isinstance(rules, dict):
                    errors.append(f"glossary[{locale}] must be an object")
                    continue
                for key, value in rules.items():
                    if key not in ("must_contain", "must_not_contain"):
                        errors.append(
                            f"glossary[{locale}]: unknown key {key!r} "
                            "(use must_contain or must_not_contain)"
                        )
                    elif not isinstance(value, list) or not all(
                        isinstance(term, str) and term.strip() for term in value
                    ):
                        errors.append(f"glossary[{locale}].{key} must be a list of non-empty strings")

    return errors


def resolve_headers(task, environ=None):
    """Read header values from the environment. Values are never stored."""
    environ = environ if environ is not None else os.environ
    headers = {}
    missing = []
    for header, env in (task.get("headers_from_env") or {}).items():
        value = environ.get(env)
        if value is None or value == "":
            missing.append(env)
        else:
            headers[header] = value
    if missing:
        raise TaskError(
            "missing environment variables for headers: " + ", ".join(sorted(missing))
        )
    return headers


def selector_list(page):
    return [
        rule["selector"]
        for rule in page.get("checks", [])
        if rule.get("kind") == "selector"
    ]
