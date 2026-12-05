"""Polite HTTP helpers: identified user agent, timeouts, retries, rate limit."""

from __future__ import annotations

import json
import time
import urllib.error
import urllib.parse
import urllib.request

from demolition_watch import config

RETRY_STATUS = {404, 429, 500, 502, 503, 504}
MIN_INTERVAL_SECONDS = 1.0
REQUEST_TIMEOUT = 120
REQUEST_ATTEMPTS = 3
_last_request_at = 0.0


def _wait() -> None:
    global _last_request_at
    elapsed = time.monotonic() - _last_request_at
    if elapsed < MIN_INTERVAL_SECONDS:
        time.sleep(MIN_INTERVAL_SECONDS - elapsed)
    _last_request_at = time.monotonic()


def get_bytes(url: str, attempts: int = REQUEST_ATTEMPTS, timeout: int = REQUEST_TIMEOUT) -> bytes:
    """Fetch *url*, retrying transient failures. Never spoofs a browser.

    Reads in chunks against a wall-clock deadline: a server that trickles bytes
    can otherwise keep a socket timeout from ever firing, which is how a
    two-minute download became a thirty-minute hang in CI.
    """
    last_error: Exception | None = None
    for attempt in range(attempts):
        _wait()
        request = urllib.request.Request(url, headers={"User-Agent": config.user_agent()})
        try:
            deadline = time.monotonic() + timeout
            chunks: list[bytes] = []
            with urllib.request.urlopen(request, timeout=timeout) as response:
                while True:
                    chunk = response.read(65536)
                    if not chunk:
                        return b"".join(chunks)
                    chunks.append(chunk)
                    if time.monotonic() > deadline:
                        raise TimeoutError(f"download exceeded {timeout}s: {url}")
        except urllib.error.HTTPError as error:
            last_error = error
            if error.code not in RETRY_STATUS:
                raise
        except urllib.error.URLError as error:
            last_error = error
        time.sleep(2 * (attempt + 1))
    raise RuntimeError(f"failed to download {url}") from last_error


def get_json(url: str, attempts: int = REQUEST_ATTEMPTS, timeout: int = REQUEST_TIMEOUT) -> dict:
    return json.loads(get_bytes(url, attempts=attempts, timeout=timeout))


def ckan_url(path: str, params: dict | None = None) -> str:
    base = "https://ckan0.cf.opendata.inter.prod-toronto.ca/api/3/action"
    url = f"{base}/{path}"
    if params:
        url = f"{url}?{urllib.parse.urlencode(params)}"
    return url
