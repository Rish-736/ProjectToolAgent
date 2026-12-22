"""Keeps projects in Vercel Blob when the app runs as a public website.

A website on Vercel has no lasting disk. So each request gets its own empty folder, the project it
asks for is unpacked there, and changes are packed and saved before the answer is sent.
On the user's own computer this file does nothing.
"""

import io
import logging
import os
import re
import shutil
import tarfile
import tempfile
from datetime import UTC, datetime, timedelta
from pathlib import Path

from starlette.requests import Request
from starlette.responses import JSONResponse

from app import config, storage

log = logging.getLogger(__name__)
PREFIX = "projects/"
_PROJECT = re.compile(r"/projects/([0-9a-f]{16})(?:/|$)")


def _pack(folder: Path) -> bytes:
    """tar keeps the time of each change, which the app uses to notice an outdated tool search."""
    buffer = io.BytesIO()
    with tarfile.open(fileobj=buffer, mode="w:gz", format=tarfile.PAX_FORMAT) as archive:
        archive.add(folder, arcname=".")
    return buffer.getvalue()


def _unpack(data: bytes, folder: Path) -> None:
    folder.mkdir(parents=True)
    with tarfile.open(fileobj=io.BytesIO(data), mode="r:gz") as archive:
        archive.extractall(folder, filter="data")


def _name(project_id: str) -> str:
    return f"{PREFIX}{project_id}.tar.gz"


def _fresh_url(name: str) -> str:
    """cache=0 reads the newest copy. Without it, a change can stay invisible for a minute."""
    store = os.environ.get("BLOB_STORE_ID", "").strip() or os.environ.get("BLOB_READ_WRITE_TOKEN", "").split("_")[3]
    return f"https://{store.removeprefix('store_').lower()}.private.blob.vercel-storage.com/{name}?cache=0"


async def read(project_id: str) -> bytes | None:
    from vercel import blob

    try:
        return (await blob.get_blob(_fresh_url(_name(project_id)), access="private")).body
    except blob.BlobNotFoundError:
        return None


async def write(project_id: str, data: bytes) -> None:
    from vercel import blob

    await blob.put_blob(_name(project_id), data, access="private", content_type="application/gzip", allow_overwrite=True)


async def remove(project_id: str) -> None:
    from vercel import blob

    await blob.delete_blob(_name(project_id))


async def remove_old() -> int:
    """Delete projects that nobody has changed for KEEP_DAYS days."""
    from vercel import blob

    limit = datetime.now(UTC) - timedelta(days=config.KEEP_DAYS)
    old = [b.pathname async for b in blob.query_blobs(prefix=PREFIX) if b.uploaded_at < limit]
    for start in range(0, len(old), 100):
        await blob.delete_blob(old[start : start + 100])
    return len(old)


class HostedStorage:
    """Wraps the app. Does nothing unless the app runs as a public website."""

    def __init__(self, app) -> None:  # noqa: ANN001
        self.app = app

    async def __call__(self, scope, receive, send) -> None:  # noqa: ANN001
        if not config.HOSTED or scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        from vercel.headers import set_headers

        set_headers(dict(Request(scope).headers))  # the sign-in for the storage arrives in a header
        root = Path(tempfile.mkdtemp(prefix="pta-"))
        token = storage.request_root.set(root)
        try:
            await self._handle(root, scope, receive, send)
        except Exception:
            log.exception("The project storage did not work")
            problem = JSONResponse({"message": "The website could not reach its storage. Try again in a minute."}, 503)
            await problem(scope, receive, send)
        finally:
            storage.request_root.reset(token)
            shutil.rmtree(root, ignore_errors=True)

    async def _handle(self, root: Path, scope, receive, send) -> None:  # noqa: ANN001
        match = _PROJECT.match(scope["path"])
        known = match.group(1) if match else ""
        if known and (data := await read(known)) is not None:
            _unpack(data, root / known)
        existed = bool(known) and (root / known).exists()
        if scope["method"] in ("GET", "HEAD"):
            await self.app(scope, receive, send)
            return

        # Hold the answer back until the change is saved, so the next page always shows it.
        answer = []

        async def hold(message) -> None:  # noqa: ANN001
            answer.append(message)

        await self.app(scope, receive, hold)
        status = next((m["status"] for m in answer if m["type"] == "http.response.start"), 500)
        if status < 400:
            for folder in root.iterdir():
                await write(folder.name, _pack(folder))
            if existed and not (root / known).exists():
                await remove(known)
        for message in answer:
            await send(message)
