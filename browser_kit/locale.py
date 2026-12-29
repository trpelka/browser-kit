def text_blocks(text):
    """Split visible text into stripped, non-empty lines."""
    return [line.strip() for line in text.splitlines() if line.strip()]


def find_untranslated(reference_blocks, target_blocks, min_length):
    """Return target lines that are identical to a reference line.

    Only lines of at least min_length characters are compared. The result is
    a hint for review, not proof that the text is untranslated.
    """
    reference = {block for block in reference_blocks if len(block) >= min_length}
    found = []
    for block in target_blocks:
        if len(block) >= min_length and block in reference and block not in found:
            found.append(block)
    return found


def glossary_findings(text, rules):
    """Check must_contain and must_not_contain terms. Case is ignored."""
    lowered = text.lower()
    findings = []
    for term in rules.get("must_contain", []):
        findings.append(
            {
                "rule": "must_contain",
                "term": term,
                "passed": term.lower() in lowered,
            }
        )
    for term in rules.get("must_not_contain", []):
        findings.append(
            {
                "rule": "must_not_contain",
                "term": term,
                "passed": term.lower() not in lowered,
            }
        )
    return findings
