import difflib


def diff_lines(old_text, new_text):
    """Compare two page texts line by line.

    Lines are stripped and empty lines are ignored, so layout changes do not
    count as content changes.
    """
    old = [line.strip() for line in old_text.splitlines() if line.strip()]
    new = [line.strip() for line in new_text.splitlines() if line.strip()]
    added = []
    removed = []
    for line in difflib.ndiff(old, new):
        if line.startswith("+ "):
            added.append(line[2:])
        elif line.startswith("- "):
            removed.append(line[2:])
    return {"added": added, "removed": removed}
