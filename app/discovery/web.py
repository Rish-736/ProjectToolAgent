"""Reads public registries and documentation pages. Nothing about the user or project is sent
except the public name of the technology being looked up."""

import hashlib
import json
import logging
import time
from dataclasses import dataclass
from typing import Any

import httpx2

from app import config
from app.models.discovery import Check

log = logging.getLogger(__name__)
_CACHE_SECONDS = 24 * 3600
_MAX_BYTES = 20 * 1024 * 1024


@dataclass
class Reply:
    result: Check
    data: Any = None
    detail: str = ""


class Web:
    """Successful replies are kept for a day, since GitHub allows only 60 anonymous requests an hour."""

    def __init__(self, transport: httpx2.BaseTransport | None = None) -> None:
        self._client = httpx2.Client(
            timeout=20, follow_redirects=True, transport=transport, headers={"User-Agent": "ProjectToolAgent"}
        )
        self._folder = config.OUTPUT_DIR / ".cache"

    def close(self) -> None:
        self._client.close()

    def json(self, url: str, accept: str = "application/json") -> Reply:
        path = self._folder / f"{hashlib.sha256(f"{accept} {url}".encode()).hexdigest()[:32]}.json"
        try:
            if time.time() - path.stat().st_mtime < _CACHE_SECONDS:
                return Reply(Check.CONFIRMED, json.loads(path.read_text(encoding="utf-8")))
        except (OSError, ValueError):
            pass
        reply = self._get(url, read=True, accept=accept)
        if reply.result == Check.CONFIRMED:
            self._folder.mkdir(parents=True, exist_ok=True)
            path.write_text(json.dumps(reply.data), encoding="utf-8")
        return reply

    def page(self, url: str) -> Reply:
        """Check that a page exists, without reading it."""
        return self._get(url, read=False)

    def _get(self, url: str, read: bool, accept: str = "*/*") -> Reply:
        try:
            with self._client.stream("GET", url, headers={"Accept": accept}) as response:
                status = response.status_code
                if status in (404, 410):
                    return Reply(Check.FAILED, detail="Not found")
                if status == 429 or (status == 403 and response.headers.get("x-ratelimit-remaining") == "0"):
                    return Reply(Check.UNKNOWN, detail="The site is limiting requests. Try again in an hour")
                if status >= 400:
                    # Many sites answer 403 to programs although the page works in a browser.
                    return Reply(Check.UNKNOWN, detail=f"The site answered with code {status}")
                if not read:
                    return Reply(Check.CONFIRMED)
                body = bytearray()
                for chunk in response.iter_bytes():
                    body += chunk
                    if len(body) > _MAX_BYTES:
                        return Reply(Check.UNKNOWN, detail="The answer was too large")
                return Reply(Check.CONFIRMED, json.loads(bytes(body)))
        except (httpx2.HTTPError, ValueError) as exc:
            log.info("Could not read %s: %s", url, type(exc).__name__)
            return Reply(Check.UNKNOWN, detail="The site did not answer properly")
