"""
Backup and restore operations for all sites.

Backup structure inside zip:
  metadata.json
  db.dump          (pg_dump custom format, optional)
  files/
    <volume_name>.tar  (one tar per volume, owners/modes preserved; optional)

Backup *artefacts* (the zip files themselves) are persisted via a pluggable
``BackupStore`` — see ``app.storage`` for backend selection (local FS or S3).
"""

import asyncio
import json
import os
import shutil
import tempfile
import uuid
import zipfile
from datetime import datetime, timezone
from typing import Optional

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException
from pydantic import BaseModel

from app.auth import get_current_user
from app import volumes as vol_store
from app.config import ADMIN_DB_PASSWORD, ADMIN_DB_USER, BACKUPS_DIR, DB_HOST, SITES
from app.scheduler import SiteSettings, get_settings, load_settings, next_run, selection
from app.storage import get_store

router = APIRouter()

# In-memory job tracker: job_id -> {status, message, site, filename}
_jobs: dict = {}


# ── Helpers ──────────────────────────────────────────────────────────────────

def _get_site(site: str) -> dict:
    if site not in SITES:
        raise HTTPException(status_code=404, detail=f"Unknown site: {site}")
    return SITES[site]


def _admin_env() -> dict:
    """Dumps and restores run as the admin role, so no per-site passwords are needed."""
    env = os.environ.copy()
    env["PGPASSWORD"] = ADMIN_DB_PASSWORD
    return env


def _ident(name: str) -> str:
    return '"' + name.replace('"', '""') + '"'


def _prune(site: str, keep: int) -> int:
    """Delete a site's backups beyond the newest `keep` (the one just made counts). Returns how many."""
    store = get_store()
    old = [b for b in store.list_backups() if b["site"] == site][keep:]  # list is newest first
    for b in old:
        store.delete(b["filename"])
    return len(old)


def _validate_filename(filename: str) -> None:
    if "/" in filename or "\\" in filename or ".." in filename:
        raise HTTPException(status_code=400, detail="Invalid filename")


def _last_backup_for_site(site: str) -> Optional[str]:
    prefix = site + "_"
    try:
        backups = get_store().list_backups()
    except Exception:
        return None
    for b in backups:
        if b["filename"].startswith(prefix):
            return b["created_at"]
    return None


# ── Background tasks ─────────────────────────────────────────────────────────

async def _run_backup(job_id: str, site: str):
    _jobs[job_id] = {"status": "running", "message": "Starting backup…", "site": site, "filename": None}
    tmpdir = tempfile.mkdtemp(prefix="admin_backup_")
    try:
        site_cfg = SITES[site]
        with_db, vols = selection(site)
        if not with_db and not vols:
            raise RuntimeError("Nothing selected to back up")
        db = site_cfg["db"]

        if with_db:
            _jobs[job_id]["message"] = "Dumping database…"
            proc = await asyncio.create_subprocess_exec(
                "pg_dump",
                "-h", DB_HOST,
                "-U", ADMIN_DB_USER,
                "-d", db["name"],
                "-Fc",          # custom compressed format
                "-f", os.path.join(tmpdir, "db.dump"),
                env=_admin_env(),
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
            )
            _, stderr = await proc.communicate()
            if proc.returncode != 0:
                raise RuntimeError(f"pg_dump failed: {stderr.decode()}")

        files_dir = os.path.join(tmpdir, "files")
        os.makedirs(files_dir, exist_ok=True)
        for vol in vols:
            _jobs[job_id]["message"] = f"Copying volume {vol['name']}…"
            await asyncio.to_thread(vol_store.backup_volume, vol["key"], os.path.join(files_dir, vol["name"] + ".tar"))

        metadata = {
            "site": site,
            "db_name": db["name"] if with_db else None,
            "db_host": DB_HOST,
            "volumes": [v["name"] for v in vols],
            "created_at": datetime.utcnow().isoformat() + "Z",
        }
        with open(os.path.join(tmpdir, "metadata.json"), "w") as f:
            json.dump(metadata, f, indent=2)

        _jobs[job_id]["message"] = "Compressing archive…"
        timestamp = datetime.utcnow().strftime("%Y%m%d_%H%M%S")
        filename = f"{site}_{timestamp}.zip"
        # Build the zip in our tmp working dir; the store decides where it lives.
        zip_path = os.path.join(tmpdir, filename)
        with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as zf:
            for root, _, files in os.walk(tmpdir):
                for file in files:
                    if file == filename and root == tmpdir:
                        # Don't include the zip in itself.
                        continue
                    abs_path = os.path.join(root, file)
                    arc_name = os.path.relpath(abs_path, tmpdir)
                    zf.write(abs_path, arc_name)

        store = get_store()
        _jobs[job_id]["message"] = f"Uploading to {store.backend_name} storage…"
        await asyncio.to_thread(store.save_local_file, zip_path, filename)

        message = "Backup complete."
        try:  # a failed cleanup must not turn a good backup into a failed job
            removed = await asyncio.to_thread(_prune, site, get_settings(site).retention)
            if removed:
                message += f" Removed {removed} old backup(s)."
        except Exception as exc:
            message += f" Cleanup of old backups failed: {exc}"
        _jobs[job_id].update({"status": "done", "message": message, "filename": filename})
    except Exception as exc:
        _jobs[job_id].update({"status": "failed", "message": str(exc)})
    finally:
        shutil.rmtree(tmpdir, ignore_errors=True)


async def _run_restore(job_id: str, filename: str):
    _jobs[job_id] = {"status": "running", "message": "Fetching archive…", "site": None, "filename": filename}
    tmpdir = tempfile.mkdtemp(prefix="admin_restore_")
    try:
        store = get_store()
        local_zip = os.path.join(tmpdir, filename)
        try:
            await asyncio.to_thread(store.fetch_to_local, filename, local_zip)
        except FileNotFoundError:
            raise RuntimeError("Backup file not found")

        _jobs[job_id]["message"] = "Extracting archive…"
        extract_dir = os.path.join(tmpdir, "extracted")
        os.makedirs(extract_dir, exist_ok=True)
        with zipfile.ZipFile(local_zip, "r") as zf:
            zf.extractall(extract_dir)

        meta_path = os.path.join(extract_dir, "metadata.json")
        if not os.path.isfile(meta_path):
            raise RuntimeError("metadata.json missing in archive")
        with open(meta_path) as f:
            metadata = json.load(f)

        site = metadata["site"]
        _jobs[job_id]["site"] = site
        site_cfg = SITES.get(site)
        if not site_cfg:
            raise RuntimeError(f"Unknown site in metadata: {site}")

        env = _admin_env()
        dump_path = os.path.join(extract_dir, "db.dump")
        # Only touch the database when the archive actually contains a dump.
        if os.path.isfile(dump_path):
            db = site_cfg["db"]
            if not db:
                raise RuntimeError(f"{site} has no database configured, cannot restore db.dump")
            dbname, owner = _ident(db["name"]), _ident(db["owner"])
            _jobs[job_id]["message"] = "Restoring database…"
            drop_sql = (
                "SELECT pg_terminate_backend(pid) FROM pg_stat_activity "
                f"WHERE datname='{db['name'].replace(chr(39), chr(39) * 2)}' AND pid<>pg_backend_pid();"
                f"DROP DATABASE IF EXISTS {dbname};"
                f"CREATE DATABASE {dbname} OWNER {owner};"
                f"GRANT ALL PRIVILEGES ON DATABASE {dbname} TO {owner};"
            )
            proc = await asyncio.create_subprocess_exec(
                "psql", "-h", DB_HOST, "-U", ADMIN_DB_USER, "-d", "postgres", "-c", drop_sql,
                env=env,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
            )
            _, stderr = await proc.communicate()
            if proc.returncode != 0:
                raise RuntimeError(f"DB drop/recreate failed: {stderr.decode()}")

            proc = await asyncio.create_subprocess_exec(
                "pg_restore", "-h", DB_HOST, "-U", ADMIN_DB_USER, "-d", db["name"],
                "--no-owner", "--role", db["owner"], dump_path,
                env=env,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
            )
            _, stderr = await proc.communicate()
            # pg_restore may return non-zero even on partial success (warnings); check for real errors
            if proc.returncode not in (0, 1):
                raise RuntimeError(f"pg_restore failed: {stderr.decode()}")

        files_dir = os.path.join(extract_dir, "files")
        for vol in site_cfg["volumes"]:
            tar_path = os.path.join(files_dir, vol["name"] + ".tar")
            legacy_dir = os.path.join(files_dir, vol["name"])  # backups made before volumes became tars
            if not os.path.isfile(tar_path) and os.path.isdir(legacy_dir):
                tar_path = await asyncio.to_thread(vol_store.tar_directory, legacy_dir)
            if os.path.isfile(tar_path):
                _jobs[job_id]["message"] = f"Restoring volume {vol['name']}…"
                await asyncio.to_thread(vol_store.restore_volume, vol["key"], tar_path)

        _jobs[job_id].update({"status": "done", "message": "Restore complete."})
    except Exception as exc:
        _jobs[job_id].update({"status": "failed", "message": str(exc)})
    finally:
        shutil.rmtree(tmpdir, ignore_errors=True)


# ── Routes ───────────────────────────────────────────────────────────────────

@router.get("/sites")
async def list_sites(_: str = Depends(get_current_user)):
    settings = load_settings()
    now = datetime.utcnow().replace(tzinfo=timezone.utc)
    result = []
    for name, cfg in SITES.items():
        st = settings.get(name, SiteSettings())
        result.append({
            "name": name,
            "last_backup": _last_backup_for_site(name),
            "has_db": bool(cfg["db"]),
            "volumes": [v["name"] for v in cfg["volumes"]],
            "settings": st,
            "next_run": next_run(now, st.schedule).isoformat() if st.schedule else None,
        })
    return result


@router.get("/backups")
async def list_backups(_: str = Depends(get_current_user)):
    return await asyncio.to_thread(get_store().list_backups)


@router.get("/backups/storage-info")
async def backup_storage_info(_: str = Depends(get_current_user)):
    """Expose which backend is currently active (handy for the UI/diagnostics)."""
    store = get_store()
    info: dict = {"backend": store.backend_name}
    if store.backend_name == "s3":
        info["bucket"] = getattr(store, "bucket", None)
        info["prefix"] = getattr(store, "prefix", None)
    else:
        info["dir"] = BACKUPS_DIR
    return info


class CreateBackupRequest(BaseModel):
    site: str


@router.post("/backups/create")
async def create_backup(
    req: CreateBackupRequest,
    background_tasks: BackgroundTasks,
    _: str = Depends(get_current_user),
):
    _get_site(req.site)
    job_id = str(uuid.uuid4())
    background_tasks.add_task(_run_backup, job_id, req.site)
    return {"job_id": job_id}


@router.get("/backups/status/{job_id}")
async def backup_status(job_id: str, _: str = Depends(get_current_user)):
    job = _jobs.get(job_id)
    if job is None:
        raise HTTPException(status_code=404, detail="Job not found")
    return job


@router.get("/backups/{filename}/download")
async def download_backup(filename: str, _: str = Depends(get_current_user)):
    _validate_filename(filename)
    store = get_store()
    if not await asyncio.to_thread(store.exists, filename):
        raise HTTPException(status_code=404, detail="Backup not found")
    return await asyncio.to_thread(store.download_response, filename)


@router.post("/backups/{filename}/restore")
async def restore_backup(
    filename: str,
    background_tasks: BackgroundTasks,
    _: str = Depends(get_current_user),
):
    _validate_filename(filename)
    store = get_store()
    if not await asyncio.to_thread(store.exists, filename):
        raise HTTPException(status_code=404, detail="Backup not found")
    job_id = str(uuid.uuid4())
    background_tasks.add_task(_run_restore, job_id, filename)
    return {"job_id": job_id}


@router.delete("/backups/{filename}")
async def delete_backup(filename: str, _: str = Depends(get_current_user)):
    _validate_filename(filename)
    store = get_store()
    if not await asyncio.to_thread(store.exists, filename):
        raise HTTPException(status_code=404, detail="Backup not found")
    await asyncio.to_thread(store.delete, filename)
    return {"ok": True}
