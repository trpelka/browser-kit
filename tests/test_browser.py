import contextlib
import functools
import http.server
import io
import json
import os
import tempfile
import threading
import unittest
from pathlib import Path

from browser_kit.__main__ import main

try:
    import playwright  # noqa: F401

    HAVE_PLAYWRIGHT = True
except ImportError:
    HAVE_PLAYWRIGHT = False

FIXTURES = {
    "en.html": """<!doctype html>
<html lang="en"><head><meta charset="utf-8"><title>Example Shop</title></head>
<body>
<h1>Example Shop</h1>
<div class="manufacturer">Example GmbH</div>
<p>Contact: support@example.test</p>
<p>EU responsible person: Example Rep GmbH, Berlin</p>
<p>Download the manual for this product in your language before use.</p>
<p>Safety instructions for the silicone spatula are in the box.</p>
</body></html>""",
    "de.html": """<!doctype html>
<html lang="de"><head><meta charset="utf-8"><title>Beispiel Laden</title></head>
<body>
<h1>Beispiel Laden</h1>
<div class="manufacturer">Example GmbH</div>
<p>Kontakt: support@example.test</p>
<p>Sicherheitshinweise fuer den Silikonspatel liegen bei.</p>
<p>Download the manual for this product in your language before use.</p>
</body></html>""",
    "product-ok.html": """<!doctype html>
<html lang="en"><head><meta charset="utf-8"><title>Product</title></head>
<body>
<h1>Silicone spatula</h1>
<div class="manufacturer">Example GmbH</div>
<p>Contact: support@example.test</p>
<p>EU responsible person: Example Rep GmbH, Berlin</p>
<p>Safety warnings: keep away from children.</p>
</body></html>""",
    "product-bad.html": """<!doctype html>
<html lang="en"><head><meta charset="utf-8"><title>Product</title></head>
<body>
<h1>Silicone spatula</h1>
<p>Contact us through the form.</p>
</body></html>""",
    "monitor.html": """<!doctype html>
<html lang="en"><head><meta charset="utf-8"><title>Monitor</title></head>
<body>
<h1>List of members</h1>
<p>Alpha Ltd</p>
<p>Beta Ltd</p>
</body></html>""",
}


class QuietHandler(http.server.SimpleHTTPRequestHandler):
    def log_message(self, format, *args):
        pass


def run_cli(argv):
    out = io.StringIO()
    err = io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = main(argv)
    return code, out.getvalue(), err.getvalue()


class BaseBrowserTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if not HAVE_PLAYWRIGHT:
            raise unittest.SkipTest("playwright is not installed")
        from playwright.sync_api import sync_playwright

        try:
            with sync_playwright() as pw:
                browser = pw.chromium.launch(headless=True)
                browser.close()
        except Exception as exc:
            raise unittest.SkipTest(f"chromium is not ready: {exc}")

        cls.tmp = tempfile.TemporaryDirectory()
        cls.site = Path(cls.tmp.name) / "site"
        cls.site.mkdir()
        for name, body in FIXTURES.items():
            (cls.site / name).write_text(body, encoding="utf-8")
        handler = functools.partial(QuietHandler, directory=str(cls.site))
        cls.server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()
        cls.base = f"http://127.0.0.1:{cls.server.server_port}"

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()
        cls.tmp.cleanup()

    def setUp(self):
        self.out_tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.out_tmp.cleanup)
        self.out = Path(self.out_tmp.name) / "out"

    def run_task(self, task):
        path = Path(self.out_tmp.name) / f"{task['name']}.json"
        path.write_text(json.dumps(task), encoding="utf-8")
        return run_cli(["run", str(path), "--out", str(self.out)])

    def read_report(self, name):
        path = self.out / name / "report.json"
        return json.loads(path.read_text(encoding="utf-8"))


class CaptureTest(BaseBrowserTest):
    def test_capture_saves_evidence(self):
        task = {
            "name": "cap",
            "kind": "capture",
            "retries": 0,
            "pages": [
                {"id": "en", "url": self.base + "/en.html", "wait_for": "body"},
                {"id": "de", "url": self.base + "/de.html", "wait_ms": 50},
            ],
        }
        code, stdout, stderr = self.run_task(task)
        self.assertEqual(code, 0, stdout + stderr)
        report = self.read_report("cap")
        self.assertTrue(report["ok"])
        self.assertEqual(report["kind"], "capture")
        self.assertEqual(len(report["pages"]), 2)

        page = report["pages"][0]
        self.assertTrue(page["ok"])
        self.assertEqual(page["status"], 200)
        self.assertEqual(page["title"], "Example Shop")
        self.assertEqual(page["lang"], "en")
        self.assertTrue(page["captured_at"].endswith("Z"))
        self.assertEqual(page["final_url"], self.base + "/en.html")
        self.assertEqual(page["console_errors"], [])
        self.assertEqual(page["failed_requests"], [])
        self.assertNotIn("_text", page)

        base = self.out / "cap"
        screenshot = base / page["screenshot"]
        self.assertTrue(screenshot.exists())
        self.assertGreater(screenshot.stat().st_size, 1000)
        self.assertIn("Example GmbH", (base / page["text"]).read_text(encoding="utf-8"))
        self.assertIn("Example GmbH", (base / page["html"]).read_text(encoding="utf-8"))
        self.assertTrue((base / "report.md").exists())
        self.assertIn("capture: cap", (base / "report.md").read_text(encoding="utf-8"))

    def test_http_error_marks_page_not_ok(self):
        task = {
            "name": "cap404",
            "kind": "capture",
            "retries": 0,
            "pages": [{"id": "missing", "url": self.base + "/missing.html"}],
        }
        code, _, _ = self.run_task(task)
        self.assertEqual(code, 1)
        report = self.read_report("cap404")
        self.assertFalse(report["ok"])
        page = report["pages"][0]
        self.assertFalse(page["ok"])
        self.assertEqual(page["status"], 404)
        self.assertIn("404", page["error"])

    def test_headers_from_env_are_used_but_not_stored(self):
        old = os.environ.get("BK_TEST_HEADER")
        os.environ["BK_TEST_HEADER"] = "secret-value-123"
        try:
            task = {
                "name": "capheader",
                "kind": "capture",
                "retries": 0,
                "headers_from_env": {"X-Test": "BK_TEST_HEADER"},
                "pages": [{"id": "en", "url": self.base + "/en.html"}],
            }
            code, _, _ = self.run_task(task)
            self.assertEqual(code, 0)
            report_text = (self.out / "capheader" / "report.json").read_text(encoding="utf-8")
            self.assertNotIn("secret-value-123", report_text)
            report = json.loads(report_text)
            self.assertEqual(report["headers"], ["X-Test"])
        finally:
            if old is None:
                os.environ.pop("BK_TEST_HEADER", None)
            else:
                os.environ["BK_TEST_HEADER"] = old

    def test_missing_header_env_is_a_config_error(self):
        os.environ.pop("BK_MISSING_HEADER", None)
        task = {
            "name": "capmissing",
            "kind": "capture",
            "headers_from_env": {"X-Test": "BK_MISSING_HEADER"},
            "pages": [{"id": "en", "url": self.base + "/en.html"}],
        }
        code, _, stderr = self.run_task(task)
        self.assertEqual(code, 2)
        self.assertIn("BK_MISSING_HEADER", stderr)
        self.assertFalse((self.out / "capmissing").exists())


class CheckTest(BaseBrowserTest):
    def checks(self, optional=False):
        checks = [
            {"name": "Manufacturer", "kind": "selector", "selector": ".manufacturer"},
            {
                "name": "Email",
                "kind": "regex",
                "pattern": r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}",
            },
            {"name": "Responsible person", "kind": "text", "pattern": "responsible person"},
            {"name": "Safety warnings", "kind": "text", "pattern": "safety warnings", "required": False},
        ]
        if optional:
            checks.append(
                {"name": "Extra field", "kind": "text", "pattern": "not-there-xyz", "required": False}
            )
        return checks

    def test_all_required_checks_pass(self):
        task = {
            "name": "chk-ok",
            "kind": "check",
            "retries": 0,
            "pages": [
                {
                    "id": "product",
                    "url": self.base + "/product-ok.html",
                    "checks": self.checks(optional=True),
                }
            ],
        }
        code, _, _ = self.run_task(task)
        self.assertEqual(code, 0)
        report = self.read_report("chk-ok")
        self.assertTrue(report["ok"])
        checks = report["pages"][0]["checks"]
        self.assertEqual(len(checks), 5)
        self.assertTrue(all(check["passed"] for check in checks[:4]))
        self.assertFalse(checks[4]["passed"])
        self.assertFalse(checks[4]["required"])
        md = (self.out / "chk-ok" / "report.md").read_text(encoding="utf-8")
        self.assertIn("Required checks passed: 3 of 3.", md)
        self.assertIn("missing (optional)", md)

    def test_missing_required_check_fails(self):
        task = {
            "name": "chk-bad",
            "kind": "check",
            "retries": 0,
            "pages": [
                {
                    "id": "product",
                    "url": self.base + "/product-bad.html",
                    "checks": self.checks(),
                }
            ],
        }
        code, stdout, _ = self.run_task(task)
        self.assertEqual(code, 1)
        report = self.read_report("chk-bad")
        self.assertFalse(report["ok"])
        checks = report["pages"][0]["checks"]
        by_name = {check["name"]: check for check in checks}
        self.assertFalse(by_name["Manufacturer"]["passed"])
        self.assertFalse(by_name["Email"]["passed"])
        self.assertFalse(by_name["Responsible person"]["passed"])
        md = (self.out / "chk-bad" / "report.md").read_text(encoding="utf-8")
        self.assertIn("FAIL", md)
        self.assertIn("Required checks passed: 0 of 3.", md)


class LocaleTest(BaseBrowserTest):
    def task(self, glossary):
        return {
            "name": "loc",
            "kind": "locale_qa",
            "retries": 0,
            "reference_locale": "en",
            "untranslated_min_length": 25,
            "glossary": glossary,
            "pages": [
                {"id": "home-en", "locale": "en", "url": self.base + "/en.html"},
                {"id": "home-de", "locale": "de", "url": self.base + "/de.html"},
            ],
        }

    def test_locale_qa_finds_untranslated_line(self):
        code, _, _ = self.run_task(
            self.task({"de": {"must_contain": ["Sicherheitshinweise"], "must_not_contain": ["Coming soon"]}})
        )
        self.assertEqual(code, 0)
        report = self.read_report("loc")
        self.assertTrue(report["ok"])
        findings = report["findings"]
        self.assertEqual(len(findings), 2)
        self.assertTrue(all(item["passed"] for item in findings))
        pages = {page["id"]: page for page in report["pages"]}
        self.assertEqual(pages["home-en"]["untranslated"], [])
        self.assertIn(
            "Download the manual for this product in your language before use.",
            pages["home-de"]["untranslated"],
        )
        self.assertNotIn("Kontakt: support@example.test", pages["home-de"]["untranslated"])
        md = (self.out / "loc" / "report.md").read_text(encoding="utf-8")
        self.assertIn("Possible untranslated text", md)
        self.assertIn("Download the manual", md)

    def test_glossary_failure_fails_the_run(self):
        code, _, _ = self.run_task(self.task({"de": {"must_contain": ["Impressum"]}}))
        self.assertEqual(code, 1)
        report = self.read_report("loc")
        self.assertFalse(report["ok"])
        failed = [item for item in report["findings"] if not item["passed"]]
        self.assertEqual(len(failed), 1)
        self.assertEqual(failed[0]["term"], "Impressum")
        self.assertEqual(failed[0]["severity"], "fail")

    def test_language_mismatch_is_a_warning_only(self):
        task = self.task({})
        task["pages"][1]["locale"] = "fr"
        code, _, _ = self.run_task(task)
        self.assertEqual(code, 0)
        report = self.read_report("loc")
        self.assertTrue(report["ok"])
        findings = report["findings"]
        self.assertEqual(len(findings), 1)
        self.assertEqual(findings[0]["rule"], "lang")
        self.assertEqual(findings[0]["severity"], "warn")

    def test_missing_reference_page_fails(self):
        task = self.task({})
        task["pages"] = task["pages"][1:]
        code, _, _ = self.run_task(task)
        self.assertEqual(code, 1)
        report = self.read_report("loc")
        self.assertFalse(report["ok"])
        self.assertTrue(any(item["rule"] == "reference" for item in report["findings"]))


class DiffTest(BaseBrowserTest):
    def test_first_run_then_change(self):
        task = {
            "name": "diffmon",
            "kind": "diff",
            "retries": 0,
            "pages": [{"id": "members", "url": self.base + "/monitor.html"}],
        }
        code, _, _ = self.run_task(task)
        self.assertEqual(code, 0)
        report = self.read_report("diffmon")
        self.assertTrue(report["ok"])
        self.assertTrue(report["pages"][0]["diff"]["first_run"])

        (self.site / "monitor.html").write_text(
            FIXTURES["monitor.html"].replace("<p>Beta Ltd</p>", "<p>Gamma Ltd</p>"),
            encoding="utf-8",
        )
        try:
            code, _, _ = self.run_task(task)
            self.assertEqual(code, 0)
            report = self.read_report("diffmon")
            diff = report["pages"][0]["diff"]
            self.assertFalse(diff["first_run"])
            self.assertEqual(diff["added"], ["Gamma Ltd"])
            self.assertEqual(diff["removed"], ["Beta Ltd"])
            md = (self.out / "diffmon" / "report.md").read_text(encoding="utf-8")
            self.assertIn("+ Gamma Ltd", md)
            self.assertIn("- Beta Ltd", md)

            code, _, _ = self.run_task(task)
            report = self.read_report("diffmon")
            self.assertEqual(report["pages"][0]["diff"]["added"], [])
            self.assertEqual(report["pages"][0]["diff"]["removed"], [])
        finally:
            (self.site / "monitor.html").write_text(FIXTURES["monitor.html"], encoding="utf-8")


class CliTest(BaseBrowserTest):
    def test_new_template_command(self):
        code, stdout, _ = run_cli(["new", "check", "my-check"])
        self.assertEqual(code, 0)
        task = json.loads(stdout)
        self.assertEqual(task["kind"], "check")
        self.assertEqual(task["name"], "my-check")

    def test_invalid_task_file_exits_two(self):
        path = Path(self.out_tmp.name) / "bad.json"
        path.write_text("{broken", encoding="utf-8")
        code, _, stderr = run_cli(["run", str(path), "--out", str(self.out)])
        self.assertEqual(code, 2)
        self.assertIn("not valid JSON", stderr)

    def test_invalid_task_rules_exit_two(self):
        task = {
            "name": "bad",
            "kind": "capture",
            "pages": [{"id": "home", "url": "ftp://example.test"}],
        }
        code, _, stderr = self.run_task(task)
        self.assertEqual(code, 2)
        self.assertIn("url must start", stderr)


if __name__ == "__main__":
    unittest.main()
