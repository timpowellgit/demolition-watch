import tempfile
import unittest
from io import BytesIO
from pathlib import Path
from unittest.mock import patch

from scripts import check_public_release as release


class DeploymentTest(unittest.TestCase):
    def test_waits_for_permits_and_search_even_when_status_matches(self):
        status = b'{"preview":false,"properties":1,"generated_at":"today"}'
        with (
            tempfile.TemporaryDirectory() as folder,
            patch.object(release.time, "sleep") as sleep,
            patch.object(
                release.urllib.request,
                "urlopen",
                side_effect=[
                    BytesIO(status),
                    BytesIO(b"old"),
                    BytesIO(status),
                    BytesIO(b"{}"),
                    BytesIO(b"[]"),
                    BytesIO(b"{}"),
                    BytesIO(b"[]"),
                    BytesIO(b"[]"),
                ],
            ) as fetch,
        ):
            path = Path(folder)
            for name, data in (
                ("status", status),
                ("salvage", b"{}"),
                ("search", b"[]"),
                ("map", b"{}"),
                ("decisions", b"[]"),
                ("meetings", b"[]"),
            ):
                (path / (name + ".json")).write_bytes(data)
            release.verify(path)
            sleep.assert_called_once()
            self.assertTrue(fetch.call_args.args[0].full_url.endswith("/meetings.json"))
