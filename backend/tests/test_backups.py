"""
Tests for backup/restore endpoints.

pg_dump and pg_restore subprocesses are mocked so no real database is needed.
File operations run in pytest's tmp_path fixture.
"""

import json
import os
import zipfile
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from tests.conftest import TEST_USER1


# ── Helpers ───────────────────────────────────────────────────────────────────

def _make_fake_process(returncode: int = 0, stderr: bytes = b"") -> MagicMock:
    proc = AsyncMock()
    proc.returncode = returncode
    proc.communicate = AsyncMock(return_value=(b"", stderr))
    return proc


async def _fake_subprocess(*args, **kwargs):
    return _make_fake_process()


def _build_backup_zip(tmp_path, site: str = "reminders-app") -> str:
    """Create a minimal valid backup ZIP and return its filename."""
    from datetime import datetime

    filename = f"{site}_20260101_120000.zip"
    zip_path = tmp_path / filename

    metadata = {
        "site": site,
        "db_name": f"{site.replace('-', '_')}",
        "db_host": "recipes-db",
        "volumes": [],
        "created_at": datetime.utcnow().isoformat() + "Z",
    }

    with zipfile.ZipFile(zip_path, "w") as zf:
        zf.writestr("metadata.json", json.dumps(metadata))
        zf.writestr("db.dump", b"PGDMP fake dump data")

    return filename


# ── GET /api/sites ────────────────────────────────────────────────────────────

EXPECTED_SITES = {
    "family-kitchen-recipes",
    "poetry-site",
    "news-site",
    "budget-site",
    "reminders-app",
    "family-archive",
    "servinga-dashboard",
    "portuguese-expenses",
}


@pytest.mark.asyncio
async def test_list_sites_returns_all_sites(client, auth_headers, tmp_path, monkeypatch):
    monkeypatch.setattr("app.api.backups.BACKUPS_DIR", str(tmp_path))
    resp = await client.get("/api/sites", headers=auth_headers)
    assert resp.status_code == 200
    names = {s["name"] for s in resp.json()}
    assert names == EXPECTED_SITES


@pytest.mark.asyncio
async def test_list_sites_includes_volumes_field(client, auth_headers, tmp_path, monkeypatch):
    monkeypatch.setattr("app.api.backups.BACKUPS_DIR", str(tmp_path))
    resp = await client.get("/api/sites", headers=auth_headers)
    for site in resp.json():
        assert "volumes" in site
        assert isinstance(site["volumes"], list)


@pytest.mark.asyncio
async def test_list_sites_last_backup_none_when_empty(client, auth_headers, tmp_path, monkeypatch):
    monkeypatch.setattr("app.api.backups.BACKUPS_DIR", str(tmp_path))
    resp = await client.get("/api/sites", headers=auth_headers)
    for site in resp.json():
        assert site["last_backup"] is None


# ── GET /api/backups ──────────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_list_backups_empty(client, auth_headers, tmp_path, monkeypatch):
    monkeypatch.setattr("app.api.backups.BACKUPS_DIR", str(tmp_path))
    resp = await client.get("/api/backups", headers=auth_headers)
    assert resp.status_code == 200
    assert resp.json() == []


@pytest.mark.asyncio
async def test_list_backups_shows_created_file(client, auth_headers, tmp_path, monkeypatch):
    monkeypatch.setattr("app.api.backups.BACKUPS_DIR", str(tmp_path))
    filename = _build_backup_zip(tmp_path, "reminders-app")
    resp = await client.get("/api/backups", headers=auth_headers)
    assert resp.status_code == 200
    backups = resp.json()
    assert len(backups) == 1
    assert backups[0]["filename"] == filename
    assert backups[0]["site"] == "reminders-app"
    assert backups[0]["size_bytes"] > 0


@pytest.mark.asyncio
async def test_list_backups_ignores_non_zip_files(client, auth_headers, tmp_path, monkeypatch):
    monkeypatch.setattr("app.api.backups.BACKUPS_DIR", str(tmp_path))
    (tmp_path / "readme.txt").write_text("hello")
    _build_backup_zip(tmp_path, "news-site")
    resp = await client.get("/api/backups", headers=auth_headers)
    assert len(resp.json()) == 1


# ── POST /api/backups/create ──────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_create_backup_unknown_site(client, auth_headers):
    resp = await client.post("/api/backups/create", json={"site": "nonexistent"}, headers=auth_headers)
    assert resp.status_code == 404


@pytest.mark.asyncio
async def test_create_backup_returns_job_id(client, auth_headers, tmp_path, monkeypatch):
    monkeypatch.setattr("app.api.backups.BACKUPS_DIR", str(tmp_path))
    with patch("asyncio.create_subprocess_exec", side_effect=_fake_subprocess):
        resp = await client.post(
            "/api/backups/create",
            json={"site": "reminders-app"},
            headers=auth_headers,
        )
    assert resp.status_code == 200
    data = resp.json()
    assert "job_id" in data
    assert isinstance(data["job_id"], str)
    assert len(data["job_id"]) > 0


# ── GET /api/backups/status/{job_id} ──────────────────────────────────────────

@pytest.mark.asyncio
async def test_job_status_not_found(client, auth_headers):
    resp = await client.get("/api/backups/status/nonexistent-job-id", headers=auth_headers)
    assert resp.status_code == 404


@pytest.mark.asyncio
async def test_job_status_exists_after_create(client, auth_headers, tmp_path, monkeypatch):
    monkeypatch.setattr("app.api.backups.BACKUPS_DIR", str(tmp_path))
    with patch("asyncio.create_subprocess_exec", side_effect=_fake_subprocess):
        create_resp = await client.post(
            "/api/backups/create",
            json={"site": "reminders-app"},
            headers=auth_headers,
        )
    job_id = create_resp.json()["job_id"]

    status_resp = await client.get(f"/api/backups/status/{job_id}", headers=auth_headers)
    assert status_resp.status_code == 200
    data = status_resp.json()
    assert data["status"] in ("pending", "running", "done", "failed")
    assert "message" in data


# ── DELETE /api/backups/{filename} ────────────────────────────────────────────

@pytest.mark.asyncio
async def test_delete_backup_not_found(client, auth_headers, tmp_path, monkeypatch):
    monkeypatch.setattr("app.api.backups.BACKUPS_DIR", str(tmp_path))
    resp = await client.delete("/api/backups/ghost.zip", headers=auth_headers)
    assert resp.status_code == 404


@pytest.mark.asyncio
async def test_delete_backup_success(client, auth_headers, tmp_path, monkeypatch):
    monkeypatch.setattr("app.api.backups.BACKUPS_DIR", str(tmp_path))
    filename = _build_backup_zip(tmp_path, "reminders-app")

    resp = await client.delete(f"/api/backups/{filename}", headers=auth_headers)
    assert resp.status_code == 200
    assert resp.json() == {"ok": True}
    assert not (tmp_path / filename).exists()


@pytest.mark.asyncio
async def test_delete_backup_path_traversal_rejected(client, auth_headers, tmp_path, monkeypatch):
    monkeypatch.setattr("app.api.backups.BACKUPS_DIR", str(tmp_path))
    resp = await client.delete("/api/backups/..%2Fetc%2Fpasswd", headers=auth_headers)
    assert resp.status_code in (400, 404)


# ── GET /api/backups/{filename}/download ─────────────────────────────────────

@pytest.mark.asyncio
async def test_download_backup_not_found(client, auth_headers, tmp_path, monkeypatch):
    monkeypatch.setattr("app.api.backups.BACKUPS_DIR", str(tmp_path))
    resp = await client.get("/api/backups/ghost.zip/download", headers=auth_headers)
    assert resp.status_code == 404


@pytest.mark.asyncio
async def test_download_backup_success(client, auth_headers, tmp_path, monkeypatch):
    monkeypatch.setattr("app.api.backups.BACKUPS_DIR", str(tmp_path))
    filename = _build_backup_zip(tmp_path, "poetry-site")

    resp = await client.get(f"/api/backups/{filename}/download", headers=auth_headers)
    assert resp.status_code == 200
    assert resp.headers["content-type"] == "application/zip"
    assert len(resp.content) > 0


# ── POST /api/backups/{filename}/restore ─────────────────────────────────────

@pytest.mark.asyncio
async def test_restore_backup_not_found(client, auth_headers, tmp_path, monkeypatch):
    monkeypatch.setattr("app.api.backups.BACKUPS_DIR", str(tmp_path))
    resp = await client.post("/api/backups/ghost.zip/restore", headers=auth_headers)
    assert resp.status_code == 404


@pytest.mark.asyncio
async def test_restore_backup_returns_job_id(client, auth_headers, tmp_path, monkeypatch):
    monkeypatch.setattr("app.api.backups.BACKUPS_DIR", str(tmp_path))
    filename = _build_backup_zip(tmp_path, "reminders-app")

    with patch("asyncio.create_subprocess_exec", side_effect=_fake_subprocess):
        resp = await client.post(
            f"/api/backups/{filename}/restore",
            headers=auth_headers,
        )
    assert resp.status_code == 200
    data = resp.json()
    assert "job_id" in data


@pytest.mark.asyncio
async def test_restore_path_traversal_rejected(client, auth_headers, tmp_path, monkeypatch):
    monkeypatch.setattr("app.api.backups.BACKUPS_DIR", str(tmp_path))
    resp = await client.post("/api/backups/..%2Fetc%2Fpasswd/restore", headers=auth_headers)
    assert resp.status_code in (400, 404)


# ── Health endpoint ───────────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_health_endpoint(client):
    resp = await client.get("/health")
    assert resp.status_code == 200
    assert resp.json() == {"status": "ok"}


# ── last_backup tracking ──────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_last_backup_shown_after_file_created(client, auth_headers, tmp_path, monkeypatch):
    monkeypatch.setattr("app.api.backups.BACKUPS_DIR", str(tmp_path))
    _build_backup_zip(tmp_path, "reminders-app")

    resp = await client.get("/api/sites", headers=auth_headers)
    reminders = next(s for s in resp.json() if s["name"] == "reminders-app")
    assert reminders["last_backup"] is not None


# ── selection-aware backup / safe restore ─────────────────────────────────────

@pytest.fixture
def work(tmp_path, monkeypatch):
    """Run _run_backup/_run_restore against a tmp backups dir with all external calls recorded."""
    from app.api import backups as b
    from app import scheduler

    monkeypatch.setattr(b, "BACKUPS_DIR", str(tmp_path / "store"))
    monkeypatch.setenv("BACKUP_SCHEDULE_FILE", str(tmp_path / "settings.json"))
    calls = []

    async def fake_exec(*args, **kwargs):
        calls.append(args[0])
        if args[0] == "pg_dump":
            open(args[args.index("-f") + 1], "wb").write(b"PGDMP")
        return _make_fake_process()

    def fake_backup_volume(key, tar_path):
        calls.append(("backup_volume", key))
        open(tar_path, "wb").write(b"tar")

    monkeypatch.setattr(b.asyncio, "create_subprocess_exec", fake_exec)
    monkeypatch.setattr(b.vol_store, "backup_volume", fake_backup_volume)
    monkeypatch.setattr(b.vol_store, "restore_volume", lambda key, tar: calls.append(("restore_volume", key)))
    return b, scheduler, calls


async def test_backup_respects_selection(work):
    b, scheduler, calls = work
    scheduler.set_settings("family-kitchen-recipes", scheduler.SiteSettings(db=False, volumes=["documents"]))
    await b._run_backup("j1", "family-kitchen-recipes")
    assert b._jobs["j1"]["status"] == "done", b._jobs["j1"]
    assert calls == [("backup_volume", "family_kitchen_recipes_documents_data")]  # no pg_dump, one volume
    with zipfile.ZipFile(os.path.join(b.BACKUPS_DIR, b._jobs["j1"]["filename"])) as zf:
        assert sorted(zf.namelist()) == ["files/documents.tar", "metadata.json"]
        assert json.loads(zf.read("metadata.json"))["db_name"] is None


async def test_backup_default_is_db_and_all_volumes(work):
    b, _, calls = work
    await b._run_backup("j2", "poetry-site")
    assert b._jobs["j2"]["status"] == "done", b._jobs["j2"]
    assert calls == ["pg_dump", ("backup_volume", "poetry_site_uploads_data")]


async def test_backup_with_nothing_selected_fails(work):
    b, scheduler, calls = work
    scheduler.set_settings("reminders-app", scheduler.SiteSettings(db=False))
    await b._run_backup("j3", "reminders-app")
    assert b._jobs["j3"]["status"] == "failed" and "Nothing selected" in b._jobs["j3"]["message"]
    assert calls == []


async def test_restore_of_volume_only_archive_never_touches_the_database(work, tmp_path):
    b, _, calls = work
    store = tmp_path / "store"
    store.mkdir()
    name = "poetry-site_20260101_000000.zip"
    with zipfile.ZipFile(store / name, "w") as zf:
        zf.writestr("metadata.json", json.dumps({"site": "poetry-site"}))
        zf.writestr("files/uploads.tar", b"tar")
    await b._run_restore("r1", name)
    assert b._jobs["r1"]["status"] == "done", b._jobs["r1"]
    assert calls == [("restore_volume", "poetry_site_uploads_data")]  # no psql DROP DATABASE, no pg_restore


# ── ordering and retention ────────────────────────────────────────────────────

def _touch_backup(store_dir, name, mtime):
    path = store_dir / name
    path.write_bytes(b"zip")
    os.utime(path, (mtime, mtime))


async def test_list_is_newest_first_across_sites(client, auth_headers, tmp_path, monkeypatch):
    store = tmp_path / "s"
    store.mkdir()
    monkeypatch.setattr("app.api.backups.BACKUPS_DIR", str(store))
    _touch_backup(store, "zzz-site_20260101_000000.zip", 1000)   # newest name-wise, oldest by time
    _touch_backup(store, "aaa-site_20260101_000000.zip", 3000)
    _touch_backup(store, "mmm-site_20260101_000000.zip", 2000)
    names = [b["filename"] for b in (await client.get("/api/backups", headers=auth_headers)).json()]
    assert names == ["aaa-site_20260101_000000.zip", "mmm-site_20260101_000000.zip", "zzz-site_20260101_000000.zip"]


async def test_backup_prunes_to_retention_per_site(work, tmp_path):
    b, scheduler, _ = work
    store = tmp_path / "store"
    store.mkdir()
    for i in range(5):  # 5 old backups of this site
        _touch_backup(store, f"poetry-site_2026010{i + 1}_000000.zip", 1000 + i)
    _touch_backup(store, "news-site_20260101_000000.zip", 1)            # other site: untouched
    _touch_backup(store, "poetry-site-staging_20260101_000000.zip", 1)  # similar name: untouched
    scheduler.set_settings("poetry-site", scheduler.SiteSettings(retention=3))
    await b._run_backup("p1", "poetry-site")
    assert b._jobs["p1"]["status"] == "done", b._jobs["p1"]
    assert "Removed 3 old backup(s)" in b._jobs["p1"]["message"]
    left = sorted(f for f in os.listdir(store) if f.startswith("poetry-site_"))
    assert len(left) == 3 and b._jobs["p1"]["filename"] in left            # the new one is kept
    assert left[:2] == ["poetry-site_20260104_000000.zip", "poetry-site_20260105_000000.zip"]
    assert (store / "news-site_20260101_000000.zip").exists()
    assert (store / "poetry-site-staging_20260101_000000.zip").exists()


async def test_default_retention_is_four(work, tmp_path):
    b, _, _ = work
    store = tmp_path / "store"
    store.mkdir()
    for i in range(6):
        _touch_backup(store, f"poetry-site_2026010{i + 1}_000000.zip", 1000 + i)
    await b._run_backup("p2", "poetry-site")
    assert len([f for f in os.listdir(store) if f.startswith("poetry-site_")]) == 4


async def test_failed_backup_deletes_nothing(work, tmp_path):
    b, scheduler, _ = work
    store = tmp_path / "store"
    store.mkdir()
    _touch_backup(store, "reminders-app_20260101_000000.zip", 1000)
    scheduler.set_settings("reminders-app", scheduler.SiteSettings(db=False))  # nothing selected -> fails
    await b._run_backup("p3", "reminders-app")
    assert b._jobs["p3"]["status"] == "failed"
    assert (store / "reminders-app_20260101_000000.zip").exists()
