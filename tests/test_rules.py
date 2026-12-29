import unittest

from browser_kit.rules import evaluate_checks, required_failures


def rule(**kw):
    base = {"name": "Rule", "kind": "text", "pattern": "hello"}
    base.update(kw)
    return base


class RulesTest(unittest.TestCase):
    def test_text_pass_and_fail(self):
        results = evaluate_checks([rule()], "Say Hello World", {})
        self.assertTrue(results[0]["passed"])
        results = evaluate_checks([rule()], "Say goodbye", {})
        self.assertFalse(results[0]["passed"])
        self.assertIn("does not contain", results[0]["detail"])

    def test_text_case_sensitive(self):
        checks = [rule(pattern="Hello", ignore_case=False)]
        self.assertTrue(evaluate_checks(checks, "Hello", {})[0]["passed"])
        self.assertFalse(evaluate_checks(checks, "hello", {})[0]["passed"])

    def test_selector_exists_and_missing(self):
        checks = [{"name": "Rule", "kind": "selector", "selector": ".maker"}]
        found = evaluate_checks(checks, "", {".maker": "Example GmbH"})
        self.assertTrue(found[0]["passed"])
        missing = evaluate_checks(checks, "", {".maker": None})
        self.assertFalse(missing[0]["passed"])
        self.assertIn("selector not found", missing[0]["detail"])
        absent = evaluate_checks(checks, "", {})
        self.assertFalse(absent[0]["passed"])

    def test_selector_with_pattern(self):
        checks = [rule(kind="selector", selector=".maker", pattern="GmbH")]
        self.assertTrue(evaluate_checks(checks, "", {".maker": "Example GmbH"})[0]["passed"])
        self.assertFalse(evaluate_checks(checks, "", {".maker": "Example Ltd"})[0]["passed"])

    def test_regex_pass_and_fail(self):
        checks = [rule(kind="regex", pattern=r"[\w.+-]+@[\w-]+\.[a-z]{2,}")]
        results = evaluate_checks(checks, "Mail us: support@example.test", {})
        self.assertTrue(results[0]["passed"])
        self.assertIn("support@example.test", results[0]["detail"])
        results = evaluate_checks(checks, "No mail here", {})
        self.assertFalse(results[0]["passed"])

    def test_regex_case_sensitive(self):
        checks = [rule(kind="regex", pattern="GPSR", ignore_case=False)]
        self.assertTrue(evaluate_checks(checks, "GPSR text", {})[0]["passed"])
        self.assertFalse(evaluate_checks(checks, "gpsr text", {})[0]["passed"])

    def test_optional_failure_is_not_a_required_failure(self):
        checks = [
            rule(name="Required", required=True),
            rule(name="Optional", pattern="missing", required=False),
        ]
        results = evaluate_checks(checks, "hello", {})
        self.assertEqual(len(results), 2)
        self.assertEqual(results[1]["required"], False)
        self.assertFalse(results[1]["passed"])
        failures = required_failures(results)
        self.assertEqual([item["name"] for item in failures], [])

    def test_required_failure_is_reported(self):
        checks = [rule(name="Required", required=True), rule(name="Opt", pattern="x", required=False)]
        results = evaluate_checks(checks, "nothing", {})
        failures = required_failures(results)
        self.assertEqual([item["name"] for item in failures], ["Required"])


if __name__ == "__main__":
    unittest.main()
