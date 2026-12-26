"""Offline inventory and Grype report checks; no registry calls or container pulls."""
import json
from pathlib import Path
import sys
import unittest
from io import StringIO
from contextlib import redirect_stdout
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts/release"))
from image_scan import inventory, main, pins, summary  # noqa: E402
from releases import APPS  # noqa: E402


def ref(image, version="1.2.3", digest="a"):
    return f"ghcr.io/chalmers-choir/{image}:{version}@sha256:" + digest * 64


def compose(*refs):
    return "services:\n" + "".join(f"  service{i}:\n    image: {image}\n" for i, image in enumerate(refs))


class Scan(unittest.TestCase):
    def test_inventory_deduplicates_pins_and_includes_staging_prereleases(self):
        def reader(env, name):
            refs = [ref(i) for i in APPS[name].images]
            if env == "staging" and name == "utantill":
                refs = [ref(name, "2.0.0-alpha.1", "b")]
            return compose(*refs, refs[0])  # migrate and api can share the same image
        actual = inventory(reader)
        self.assertEqual(len(actual), sum(len(a.images) for a in APPS.values()) + 1)
        self.assertEqual(len({target["artifact"] for target in actual}), len(actual))
        stable = next(x for x in actual if x["image"] == ref("csk-hub-api"))
        self.assertEqual(stable["locations"], "production/csk-hub, staging/csk-hub")
        stage = next(x for x in actual if x["image"] == ref("utantill", "2.0.0-alpha.1", "b"))
        self.assertEqual(stage["locations"], "staging/utantill")

    def test_real_release_overlays(self):
        actual = inventory(lambda env, app: (ROOT / env / app / "compose.yml").read_text())
        self.assertGreaterEqual(len(actual), sum(len(a.images) for a in APPS.values()))
        self.assertTrue(all("ghcr.io/chalmers-choir/" in x["image"] for x in actual))

    def test_fail_closed_for_incomplete_unpinned_or_inconsistent_release(self):
        app = APPS["csk-hub"]
        api, web = map(ref, app.images)
        for refs in (
            (api,),
            (api.rsplit("@", 1)[0], web),
            (api, web.replace("chalmers-choir", "example")),
            (api, web, ref("csk-hub-api", digest="b")),
            (api, ref("csk-hub-web", version="1.2.4")),
        ):
            with self.subTest(refs=refs), self.assertRaises(ValueError):
                pins(app, compose(*refs))

    def test_report_counts_all_severities_and_rejects_invalid_result(self):
        report = {"matches": [{"vulnerability": {"severity": s}} for s in ("High", "critical", "Medium")]}
        self.assertEqual(summary(report), {"High": 1, "Critical": 1, "Medium": 1})
        self.assertFalse(summary({"matches": []}))
        for invalid in ({}, {"matches": None}, {"matches": [{}]}, {"matches": [{"vulnerability": {"severity": "?"}}]}):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                summary(invalid)


    def test_report_command_exit_status_and_summary(self):
        for matches, failed in (([], False), ([{"vulnerability": {"severity": "High"}}], True)):
            with patch("sys.argv", ["image_scan.py", "report", "report.json", "image", "production/app"]), \
                    patch("pathlib.Path.read_text", return_value=json.dumps({"matches": matches})), \
                    redirect_stdout(StringIO()) as output:
                self.assertEqual(main(), int(failed))
                self.assertIn("| High |", output.getvalue())


if __name__ == "__main__":
    unittest.main()
