"""The public website: projects survive without a disk, and nothing private or dangerous is offered."""

import io
import os
import re
import subprocess
import sys
import tarfile
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

import pytest

from app import config, hosted
from app.execution.repository_inspector import FolderError, open_folder
from tests.test_web import upload


@pytest.fixture
def cloud(monkeypatch):
    """Stands in for Vercel Blob."""
    files: dict[str, bytes] = {}

    async def read(project_id):
        return files.get(project_id)

    async def write(project_id, data):
        files[project_id] = data

    async def remove(project_id):
        del files[project_id]

    monkeypatch.setattr(config, "HOSTED", True)
    for function in (read, write, remove):
        monkeypatch.setattr(hosted, function.__name__, function)
    return files


@pytest.fixture
def address(cloud, client, sample_files):
    response = upload(client, sample_files)
    assert response.status_code == 200, response.text
    return response.json()["redirect"]


def test_a_project_survives_without_a_disk(cloud, client, address):
    assert list(cloud) == [address.rsplit("/", 1)[1]]
    assert not config.OUTPUT_DIR.exists()
    page = client.get(address)
    assert page.status_code == 200 and page.headers["cache-control"] == "private, no-store"
    image = re.search(r'src="(/projects/[^"]+/pages/\d+)"', page.text)
    assert image and client.get(image.group(1)).content.startswith(b"\x89PNG")


def test_an_answer_is_saved(cloud, client, address):
    before = cloud[address.rsplit("/", 1)[1]]
    page = client.get(address).text
    key = re.search(r'name="key" value="([^"]+)"', page).group(1)
    answer = re.search(r'name="answer" value="([^"]+)"', page).group(1)
    assert client.post(f"{address}/answers", data={"key": key, "answer": answer}, follow_redirects=False).status_code == 303
    assert cloud[address.rsplit("/", 1)[1]] != before
    assert client.get(address).text != page


def test_nobody_sees_a_list_of_projects(client, address):
    home = client.get("/").text
    assert address not in home and "sample_architecture.pdf" not in home


def test_delete_removes_the_stored_copy(cloud, client, address):
    client.post(f"{address}/delete")
    assert cloud == {}
    assert client.get(address).status_code == 404


def test_failed_uploads_and_unknown_projects_store_nothing(cloud, client):
    assert upload(client, {"architecture": ("a.pdf", b"no pdf")}).status_code == 400
    assert client.post("/projects/0123456789abcdef/assistants").status_code == 404
    assert cloud == {}


@pytest.mark.parametrize("action", ["folder", "run", "stop", "link"])
def test_the_website_never_touches_folders_or_runs_commands(client, address, tmp_path, action):
    data = {"folder": str(tmp_path), "trust": "yes", "approved": "x", "test": "x"}
    assert client.post(f"{address}/testing/{action}", data=data).status_code == 403
    with pytest.raises(FolderError):
        open_folder(str(tmp_path))
    page = client.get(f"{address}/testing").text
    assert "start.bat" in page and 'name="folder"' not in page


def test_the_owners_ai_key_is_never_used(client, address, monkeypatch):
    monkeypatch.setenv("PTA_AI_PROVIDER", "anthropic")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "not-a-real-key")
    assert client.post(f"{address}/ai", data={"agree": "yes"}).status_code == 400
    assert "Read the documents with AI" not in client.get(address).text


def test_setup_starts_with_the_visitors_system(cloud, client, sample_files):
    for agent, system in (("Mozilla/5.0 (Windows NT 10.0)", b'"windows"'), ("Mozilla/5.0 (Macintosh)", b'"mac or linux"')):
        client.headers["user-agent"] = agent
        upload(client, sample_files)
        with tarfile.open(fileobj=io.BytesIO(list(cloud.values())[-1])) as archive:
            assert system in archive.extractfile("./setup.json").read().lower()


def test_a_storage_problem_is_reported_and_not_hidden(cloud, client, sample_files, monkeypatch):
    async def broken(project_id, data):
        raise OSError("storage is down")

    monkeypatch.setattr(hosted, "write", broken)
    response = upload(client, sample_files)
    assert response.status_code == 503 and "storage" in response.json()["message"]


def test_reads_ask_for_the_newest_copy(monkeypatch):
    monkeypatch.setenv("BLOB_STORE_ID", "store_AbC123")
    assert hosted._fresh_url("projects/x.tar.gz") == "https://abc123.private.blob.vercel-storage.com/projects/x.tar.gz?cache=0"


def test_cleanup_deletes_only_expired_projects(cloud, client, monkeypatch):
    from vercel import blob

    now, deleted = datetime.now(UTC), []

    async def query(prefix):
        yield SimpleNamespace(pathname="projects/old.tar.gz", uploaded_at=now - timedelta(days=config.KEEP_DAYS + 1))
        yield SimpleNamespace(pathname="projects/new.tar.gz", uploaded_at=now - timedelta(days=1))

    async def delete(names):
        deleted.extend(names)

    monkeypatch.setattr(blob, "query_blobs", query)
    monkeypatch.setattr(blob, "delete_blob", delete)
    assert client.get("/cleanup").json() == {"deleted": 1}
    assert deleted == ["projects/old.tar.gz"]


def test_the_local_app_has_no_website_parts(client):
    assert client.get("/cleanup").status_code == 404
    assert "data-hosted" not in client.get("/").text


def test_the_website_writes_only_to_the_temporary_folder():
    """The app's own folder is read-only on Vercel, and the tool search keeps its answers for a day."""
    code = "from app import config; from app.discovery.web import Web; print(Web()._folder.is_relative_to(config.ROOT))"
    result = subprocess.run(
        [sys.executable, "-c", code], cwd=config.ROOT, env={**os.environ, "VERCEL": "1"}, capture_output=True, text=True, check=True
    )
    assert result.stdout.strip() == "False"
