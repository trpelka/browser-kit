import re


def _contains(haystack, needle, ignore_case):
    if ignore_case:
        return needle.lower() in haystack.lower()
    return needle in haystack


def evaluate_checks(checks, text, selector_texts):
    """Evaluate page checks against the visible text and selector results.

    selector_texts maps a CSS selector to its text, or None when the selector
    does not exist on the page.
    """
    results = []
    for rule in checks:
        kind = rule["kind"]
        required = rule.get("required", True)
        ignore_case = rule.get("ignore_case", True)
        item = {
            "name": rule["name"],
            "kind": kind,
            "required": required,
            "passed": False,
            "detail": "",
        }
        if kind == "selector":
            selector = rule["selector"]
            if selector not in selector_texts or selector_texts[selector] is None:
                item["detail"] = f"selector not found: {selector}"
            elif rule.get("pattern"):
                inner = selector_texts[selector]
                ok = _contains(inner, rule["pattern"], ignore_case)
                item["passed"] = ok
                item["detail"] = (
                    f"selector found; text {'contains' if ok else 'does not contain'} "
                    f"{rule['pattern']!r}"
                )
            else:
                item["passed"] = True
                item["detail"] = "selector found"
        elif kind == "text":
            ok = _contains(text, rule["pattern"], ignore_case)
            item["passed"] = ok
            item["detail"] = (
                f"page text {'contains' if ok else 'does not contain'} {rule['pattern']!r}"
            )
        elif kind == "regex":
            flags = re.IGNORECASE if ignore_case else 0
            match = re.search(rule["pattern"], text, flags)
            item["passed"] = match is not None
            if match:
                item["detail"] = f"pattern matched: {match.group(0)[:80]!r}"
            else:
                item["detail"] = f"pattern not found: {rule['pattern']!r}"
        results.append(item)
    return results


def required_failures(results):
    return [item for item in results if item["required"] and not item["passed"]]
