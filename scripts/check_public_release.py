"""Check the actual public build, allowing time for edge propagation."""

import json
import time
import urllib.request
from pathlib import Path


def verify(directory: Path) -> None:
    files = {
        name: (directory / name).read_bytes()
        for name in (
            "status.json",
            "salvage.json",
            "search.json",
            "map.json",
            "decisions.json",
            "meetings.json",
        )
    }
    expected = json.loads(files["status.json"])
    if expected.get("briefs"):
        for name in ("cases.json", "buildings.json", "case-map.json", "comparisons.json", "updates.json"):
            files[name] = (directory / name).read_bytes()
    if expected["preview"] or not expected["properties"]:
        raise SystemExit("Refusing a preview or empty release")
    deadline = time.monotonic() + 180
    while True:
        try:
            for name, content in files.items():
                request = urllib.request.Request(
                    "https://demolitionwatch.ca/public/" + name,
                    headers={
                        "User-Agent": "DemolitionWatchDeployment/1.0 (+https://github.com/timpowellgit/demolition-watch)",
                        "Cache-Control": "no-cache",
                    },
                )
                with urllib.request.urlopen(request, timeout=20) as response:
                    if response.read() != content:
                        break
            else:
                print(
                    "Verified live status, permits, search, map, decisions and meetings:",
                    expected["generated_at"],
                )
                return
        except OSError as error:
            print(f"Waiting for {name}: {type(error).__name__}")
        if time.monotonic() >= deadline:
            raise SystemExit(f"Public {name} still does not match this release")
        time.sleep(5)


if __name__ == "__main__":
    verify(Path("dist/public"))
