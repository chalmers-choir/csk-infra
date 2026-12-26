"""Inventory and summarize scheduled vulnerability scans of pinned app images.

Inventory reads only the checked-in production and staging release overlays, never Portainer or
secrets. Keep the inventory in sync with the application's release registry (releases.APPS).
"""
import json
from collections import Counter
from pathlib import Path
import re
import shlex
import sys

from releases import APPS, IMAGE, VERSION

ROOT = Path(__file__).resolve().parents[2]
ENVIRONMENTS = ("production", "staging")
SEVERITIES = ("Critical", "High", "Medium", "Low", "Negligible", "Unknown")


def pins(app, compose):
    """Read release-overlay image lines. Reject missing, unpinned or inconsistent references."""
    by_image = {}
    for line in re.findall(r"^[ \t]+image:[ \t]*([^\n]*)$", compose, flags=re.MULTILINE):
        parts = shlex.split(line, comments=True)
        match = IMAGE.fullmatch(parts[0]) if len(parts) == 1 else None
        if not match:
            raise ValueError("Release overlay contains an unpinned or invalid image")
        image, tag = match.groups()
        if image not in app.images or not VERSION.fullmatch(tag):
            raise ValueError(f"Unexpected release image: {image}:{tag}")
        if image in by_image and by_image[image] != parts[0]:
            raise ValueError(f"Inconsistent pins for {image}")
        by_image[image] = parts[0]
    if set(by_image) != set(app.images):
        raise ValueError(f"Missing release image for {app.name}")
    if len({IMAGE.fullmatch(ref)[2] for ref in by_image.values()}) != 1:
        raise ValueError(f"Mixed release versions for {app.name}")
    return by_image.values()


def inventory(read_compose):
    """One scan per distinct repository/digest, with every environment using it."""
    targets = {}
    for environment in ENVIRONMENTS:
        for app in APPS.values():
            for ref in pins(app, read_compose(environment, app.name)):
                repository, digest = ref.rsplit("@", 1)
                name = repository.rsplit(":", 1)[0]
                key = (name, digest)
                if key not in targets:
                    targets[key] = {
                        "image": ref,
                        "artifact": f"{name.rsplit('/', 1)[1]}-{digest.removeprefix('sha256:')}",
                        "locations": [],
                    }
                targets[key]["locations"].append(f"{environment}/{app.name}")
    return [
        {**target, "locations": ", ".join(target["locations"])}
        for target in targets.values()
    ]


def summary(report):
    """Summarize actual Grype package matches. A missing or malformed report is not a clean scan."""
    if not isinstance(report, dict) or not isinstance(report.get("matches"), list):
        raise ValueError("Invalid Grype vulnerability report: missing matches")
    counts = Counter()
    for match in report["matches"]:
        vulnerability = match.get("vulnerability") if isinstance(match, dict) else None
        severity = vulnerability.get("severity") if isinstance(vulnerability, dict) else None
        if not isinstance(severity, str) or severity.title() not in SEVERITIES:
            raise ValueError("Invalid Grype vulnerability report: unexpected severity")
        counts[severity.title()] += 1
    return counts


def main():
    if len(sys.argv) == 2 and sys.argv[1] == "inventory":
        def reader(env, app):
            return (ROOT / env / app / "compose.yml").read_text()
        print(json.dumps(inventory(reader)))
        return 0
    if len(sys.argv) == 5 and sys.argv[1] == "report":
        report, image, locations = sys.argv[2:]
        counts = summary(json.loads(Path(report).read_text()))
        print(f"### Vulnerability scan: `{image}`\n\nPinned in: {locations}\n")
        print("| Severity | Package matches |\n| --- | ---: |")
        for severity in SEVERITIES:
            print(f"| {severity} | {counts[severity]} |")
        failed = counts["Critical"] + counts["High"] > 0
        print("\nHigh or critical findings need review." if failed else "\nNo high or critical findings.")
        print("See the JSON artifact for vulnerability IDs, affected packages and available fixes.")
        return int(failed)
    sys.exit("Use inventory or report REPORT IMAGE LOCATIONS")


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (OSError, ValueError) as error:
        sys.exit(f"Image scan failed: {error}")
