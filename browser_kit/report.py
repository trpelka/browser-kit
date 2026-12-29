import json


def _cell(value):
    text = "" if value is None else str(value)
    return text.replace("|", "\\|").replace("\n", " ").strip()


def _errors_section(lines, pages):
    errors = [page for page in pages if not page["ok"]]
    if errors:
        lines.extend(["", "## Errors", ""])
        lines.extend(f'- **{page["id"]}**: {page["error"]}' for page in errors)


def _render_capture(lines, result):
    lines.extend([
        "",
        "## Pages",
        "",
        "| ID | HTTP | Title | Final URL | Screenshot | Console errors | Failed requests |",
        "| --- | --- | --- | --- | --- | --- | --- |",
    ])
    for page in result["pages"]:
        cells = [
            page["id"],
            page["status"] if page["status"] is not None else "-",
            page["title"],
            page["final_url"] or page["url"],
            page["screenshot"] if page["ok"] else "",
            len(page["console_errors"]),
            len(page["failed_requests"]),
        ]
        lines.append("| " + " | ".join(_cell(cell) for cell in cells) + " |")
    _errors_section(lines, result["pages"])
    lines.extend([
        "",
        "Files are saved under this folder: `screenshots/`, `html/`, `text/`.",
        "Each page entry in `report.json` has the capture time, final URL, HTTP "
        "status, console errors and failed requests.",
    ])


def _render_check(lines, result):
    for page in result["pages"]:
        lines.extend(["", f'## {page["id"]} - {page["url"]}', ""])
        if not page["ok"]:
            lines.append(f'- ERROR: {page["error"]}')
            continue
        checks = page.get("checks", [])
        lines.extend([
            "| Check | Required | Result | Detail |",
            "| --- | --- | --- | --- |",
        ])
        for check in checks:
            if check["passed"]:
                outcome = "PASS"
            elif check["required"]:
                outcome = "FAIL"
            else:
                outcome = "missing (optional)"
            cells = [
                check["name"],
                "yes" if check["required"] else "no",
                outcome,
                check["detail"],
            ]
            lines.append("| " + " | ".join(_cell(cell) for cell in cells) + " |")
        required = [c for c in checks if c["required"]]
        passed = [c for c in required if c["passed"]]
        lines.extend(["", f"Required checks passed: {len(passed)} of {len(required)}."])


def _render_locale(lines, result):
    lines.extend(["", "## Glossary and language findings", ""])
    findings = result.get("findings") or []
    if findings:
        lines.extend([
            "| Page | Locale | Rule | Term | Result |",
            "| --- | --- | --- | --- | --- |",
        ])
        for item in findings:
            if item["passed"]:
                outcome = "PASS"
            elif item.get("severity") == "warn":
                outcome = "WARN"
            else:
                outcome = "FAIL"
            cells = [
                item["page"] or "-",
                item.get("locale", ""),
                item["rule"],
                item["term"],
                outcome,
            ]
            lines.append("| " + " | ".join(_cell(cell) for cell in cells) + " |")
    else:
        lines.append("No glossary findings.")

    lines.extend(["", "## Possible untranslated text", ""])
    found_any = False
    for page in result["pages"]:
        if not page["ok"]:
            continue
        lines_out = page.get("untranslated") or []
        if not lines_out:
            continue
        found_any = True
        lines.append(
            f'- **{page["id"]}** ({page.get("locale", "")}): '
            f"{len(lines_out)} line(s) identical to the reference language"
        )
        lines.extend(f'  - "{_cell(line)}"' for line in lines_out)
    if not found_any:
        lines.append("None found.")
    lines.extend([
        "",
        "Identical lines are a hint for review, not proof. Short lines, names and "
        "numbers are often the same in every language.",
    ])
    _errors_section(lines, result["pages"])


def _render_diff(lines, result):
    for page in result["pages"]:
        lines.extend(["", f'## {page["id"]} - {page["url"]}', ""])
        if not page["ok"]:
            lines.append(f'- ERROR: {page["error"]}')
            continue
        diff = page.get("diff") or {}
        if diff.get("first_run"):
            lines.append("First run: snapshot saved. No previous snapshot to compare.")
            continue
        added = diff.get("added") or []
        removed = diff.get("removed") or []
        if not added and not removed:
            lines.append("No change since the last run.")
            continue
        blocks = []
        for line in removed[:200]:
            blocks.append("- " + line)
        for line in added[:200]:
            blocks.append("+ " + line)
        lines.append(f"Added: {len(added)} line(s). Removed: {len(removed)} line(s).")
        lines.append("")
        lines.append("```diff")
        lines.extend(blocks)
        lines.append("```")
        if len(added) > 200 or len(removed) > 200:
            lines.append("")
            lines.append("The list is cut at 200 lines each. See `report.json` for all lines.")


def render_markdown(result):
    ok_text = "OK" if result["ok"] else "NOT OK"
    lines = [
        f'# {result["kind"]}: {result["name"]}',
        "",
        f"- Result: {ok_text}",
        f'- Started (UTC): {result["started_at"]}',
        f'- Finished (UTC): {result["finished_at"]}',
        f'- Pages: {len(result["pages"])}',
    ]
    if result.get("headers"):
        lines.append("- Headers from env (names only): " + ", ".join(result["headers"]))

    kind = result["kind"]
    if kind == "capture":
        _render_capture(lines, result)
    elif kind == "check":
        _render_check(lines, result)
    elif kind == "locale_qa":
        _render_locale(lines, result)
    elif kind == "diff":
        _render_diff(lines, result)
    else:
        _errors_section(lines, result["pages"])
    lines.append("")
    return "\n".join(lines)


def write_report(result, base):
    base = str(base)
    json_path = base + "/report.json"
    md_path = base + "/report.md"
    with open(json_path, "w", encoding="utf-8") as handle:
        json.dump(result, handle, indent=2, ensure_ascii=False)
        handle.write("\n")
    with open(md_path, "w", encoding="utf-8") as handle:
        handle.write(render_markdown(result))
    return json_path, md_path
