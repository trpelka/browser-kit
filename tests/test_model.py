import unittest
from pathlib import Path

from browser_kit.__main__ import template
from browser_kit.model import (
    KINDS,
    TaskError,
    load_task,
    resolve_headers,
    selector_list,
    validate_task,
)

ROOT = Path(__file__).resolve().parents[1]


def good_task():
    return {
        "name": "demo-task",
        "kind": "capture",
        "pages": [{"id": "home", "url": "https://example.test/"}],
    }


class ModelTest(unittest.TestCase):
    def test_example_tasks_are_valid(self):
        files = sorted((ROOT / "tasks").glob("*.example.json"))
        self.assertEqual(len(files), 4)
        for path in files:
            task = load_task(path)
            self.assertEqual(validate_task(task), [], path.name)
            self.assertTrue(task["name"].endswith("-example"))

    def test_templates_are_valid(self):
        for kind in KINDS:
            task = template(kind, "demo-task")
            self.assertEqual(validate_task(task), [], kind)

    def test_template_with_bad_name_is_invalid(self):
        self.assertTrue(validate_task(template("capture", "Bad Name")))

    def test_base_task_is_valid(self):
        self.assertEqual(validate_task(good_task()), [])

    def test_bad_kind(self):
        task = good_task()
        task["kind"] = "scrape"
        self.assertTrue(validate_task(task))

    def test_bad_urls(self):
        for url in ("ftp://example.test", "example.test", "", None, "javascript:alert(1)"):
            task = good_task()
            task["pages"][0]["url"] = url
            self.assertTrue(validate_task(task), url)

    def test_bad_pages(self):
        task = good_task()
        task["pages"] = []
        self.assertTrue(validate_task(task))
        task["pages"] = "home"
        self.assertTrue(validate_task(task))

    def test_duplicate_and_bad_ids(self):
        task = good_task()
        task["pages"].append({"id": "home", "url": "https://example.test/two"})
        self.assertTrue(any("duplicate" in e for e in validate_task(task)))
        task = good_task()
        task["pages"][0]["id"] = "../escape"
        self.assertTrue(any("id must use" in e for e in validate_task(task)))

    def test_bad_viewport_timeout_retries(self):
        for key, value in (
            ("viewport", {"width": 10, "height": 900}),
            ("viewport", "big"),
            ("timeout_ms", 10),
            ("retries", 9),
            ("retries", True),
        ):
            task = good_task()
            task[key] = value
            self.assertTrue(validate_task(task), (key, value))

    def test_header_env_names(self):
        task = good_task()
        task["headers_from_env"] = {"X-Api-Key": "SITE_KEY"}
        self.assertEqual(validate_task(task), [])
        task["headers_from_env"] = {"Bad Header": "SITE_KEY"}
        self.assertTrue(validate_task(task))
        task["headers_from_env"] = {"X-Api-Key": "not a name"}
        self.assertTrue(validate_task(task))
        task["headers_from_env"] = ["X-Api-Key"]
        self.assertTrue(validate_task(task))

    def test_resolve_headers(self):
        task = good_task()
        task["headers_from_env"] = {"X-Api-Key": "SITE_KEY"}
        self.assertEqual(resolve_headers(task, {"SITE_KEY": "abc"}), {"X-Api-Key": "abc"})
        with self.assertRaises(TaskError) as ctx:
            resolve_headers(task, {})
        self.assertIn("SITE_KEY", str(ctx.exception))
        self.assertNotIn("abc", str(ctx.exception))

    def test_check_kind_requires_checks(self):
        task = good_task()
        task["kind"] = "check"
        self.assertTrue(validate_task(task))

    def test_check_rules(self):
        def make(rule):
            task = template("check", "demo-task")
            task["pages"][0]["checks"] = [rule]
            return task

        base = {"name": "Rule", "kind": "text", "pattern": "hello"}
        self.assertEqual(validate_task(make(base)), [])
        bad_cases = [
            {"name": "", "kind": "text", "pattern": "x"},
            {"name": "R", "kind": "xpath", "pattern": "x"},
            {"name": "R", "kind": "selector"},
            {"name": "R", "kind": "text", "pattern": ""},
            {"name": "R", "kind": "regex", "pattern": "("},
            {"name": "R", "kind": "text", "pattern": "x", "required": "yes"},
            {"name": "R", "kind": "text", "pattern": "x", "ignore_case": 1},
        ]
        for rule in bad_cases:
            self.assertTrue(validate_task(make(rule)), rule)

    def test_selector_list(self):
        page = {
            "checks": [
                {"name": "a", "kind": "selector", "selector": ".one"},
                {"name": "b", "kind": "text", "pattern": ".two"},
                {"name": "c", "kind": "selector", "selector": "#three"},
            ]
        }
        self.assertEqual(selector_list(page), [".one", "#three"])

    def test_locale_kind_validation(self):
        task = template("locale_qa", "demo-task")
        self.assertEqual(validate_task(task), [])
        task["pages"][0].pop("locale")
        self.assertTrue(any("locale is required" in e for e in validate_task(task)))
        task = template("locale_qa", "demo-task")
        task["glossary"] = {"de": {"must_include": ["x"]}}
        self.assertTrue(any("unknown key" in e for e in validate_task(task)))
        task = template("locale_qa", "demo-task")
        task["untranslated_min_length"] = 3
        self.assertTrue(validate_task(task))
        task = template("locale_qa", "demo-task")
        task["glossary"] = {"de": {"must_contain": [""]}}
        self.assertTrue(validate_task(task))

    def test_load_task_errors(self):
        with self.assertRaises(TaskError):
            load_task(ROOT / "does-not-exist.json")
        with tempfile_path("{not json") as path:
            with self.assertRaises(TaskError):
                load_task(path)

    def test_load_task_non_object(self):
        with tempfile_path("[]") as path:
            with self.assertRaises(TaskError) as ctx:
                load_task(path)
            self.assertIn("JSON object", str(ctx.exception))


class tempfile_path:
    def __init__(self, content):
        self.content = content
        self.dir = None

    def __enter__(self):
        import tempfile

        self.dir = tempfile.TemporaryDirectory()
        path = Path(self.dir.name) / "task.json"
        path.write_text(self.content, encoding="utf-8")
        return path

    def __exit__(self, *exc):
        self.dir.cleanup()
        return False


if __name__ == "__main__":
    unittest.main()
