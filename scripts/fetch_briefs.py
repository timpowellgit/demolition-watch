"""Fetch the public document index, pinned independently of the live City feeds."""
import hashlib
import subprocess
from pathlib import Path

from demolition_watch import config
from demolition_watch.web import briefs


def fetch(directory: Path) -> None:
    directory.mkdir(parents=True, exist_ok=True)
    name = f"{briefs.EDITION}.json"
    target = directory / name
    if target.exists() and hashlib.sha256(target.read_bytes()).hexdigest() == briefs.SHA256:
        return
    url = f"https://github.com/timpowellgit/demolition-watch/releases/download/{briefs.EDITION}/{name}?rev={briefs.SHA256[:8]}"
    raw = subprocess.check_output(["curl", "-fsSL", "--proto", "=https", "--retry", "3", "--max-time", "90", url])
    if hashlib.sha256(raw).hexdigest() != briefs.SHA256:
        raise ValueError("Unexpected public document index. Refusing to export.")
    target.write_bytes(raw)


if __name__ == "__main__":
    fetch(config.DATA_DIR)
    briefs.load(required=True)
