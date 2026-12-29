import unittest

from browser_kit.diffing import diff_lines
from browser_kit.locale import find_untranslated, glossary_findings, text_blocks


class LocaleTest(unittest.TestCase):
    def test_text_blocks(self):
        self.assertEqual(
            text_blocks("  Home \n\n About  \n  \nContact\n"),
            ["Home", "About", "Contact"],
        )

    def test_find_untranslated(self):
        reference = [
            "Home",
            "Safety instructions for the silicone spatula are in the box.",
            "Contact us by email for more information about this product.",
        ]
        target = [
            "Startseite",
            "Safety instructions for the silicone spatula are in the box.",
            "Kontakt",
            "Contact us by email for more information about this product.",
            "Home",
        ]
        found = find_untranslated(reference, target, 25)
        self.assertEqual(
            found,
            [
                "Safety instructions for the silicone spatula are in the box.",
                "Contact us by email for more information about this product.",
            ],
        )

    def test_find_untranslated_honours_min_length(self):
        reference = ["Home", "A long line of English text that is long enough."]
        target = ["Home", "A long line of English text that is long enough."]
        self.assertEqual(find_untranslated(reference, target, 10), [target[1]])
        self.assertEqual(find_untranslated(reference, target, 200), [])
        self.assertEqual(find_untranslated(reference, ["Nur Deutsch"], 25), [])

    def test_find_untranslated_no_duplicates(self):
        reference = ["A long English sentence for the product page."]
        target = ["A long English sentence for the product page."] * 3
        self.assertEqual(len(find_untranslated(reference, target, 25)), 1)

    def test_glossary_findings(self):
        rules = {
            "must_contain": ["Sicherheitshinweise"],
            "must_not_contain": ["Coming soon"],
        }
        findings = glossary_findings(
            "Die Sicherheitshinweise liegen bei.", rules
        )
        by_term = {item["term"]: item["passed"] for item in findings}
        self.assertTrue(by_term["Sicherheitshinweise"])
        self.assertTrue(by_term["Coming soon"])

        findings = glossary_findings("Coming soon", rules)
        by_term = {item["term"]: item["passed"] for item in findings}
        self.assertFalse(by_term["Sicherheitshinweise"])
        self.assertFalse(by_term["Coming soon"])

    def test_glossary_case_insensitive(self):
        findings = glossary_findings("SICHERHEITSHINWEISE", {"must_contain": ["Sicherheitshinweise"]})
        self.assertTrue(findings[0]["passed"])

    def test_glossary_empty_rules(self):
        self.assertEqual(glossary_findings("text", {}), [])


class DiffTest(unittest.TestCase):
    def test_no_change(self):
        self.assertEqual(diff_lines("a\nb\nc\n", "a\nb\nc\n"), {"added": [], "removed": []})

    def test_added_and_removed(self):
        result = diff_lines("a\nb\nc\n", "a\nc\nd\n")
        self.assertEqual(result["added"], ["d"])
        self.assertEqual(result["removed"], ["b"])

    def test_whitespace_and_empty_lines_ignored(self):
        old = "a\n\n  b  \n"
        new = " a \nb\n"
        self.assertEqual(diff_lines(old, new), {"added": [], "removed": []})

    def test_first_change_from_empty(self):
        result = diff_lines("", "new line\n")
        self.assertEqual(result["added"], ["new line"])
        self.assertEqual(result["removed"], [])


if __name__ == "__main__":
    unittest.main()
