"""Scheduled backups, edited from the UI and stored per site.

Schedules live in a JSON file on a persistent volume (BACKUP_SCHEDULE_FILE). The loop re-reads it
every TICK_SECONDS, so UI changes apply without a restart. Times are UTC. Sites with no schedule are
not backed up automatically. No extra dependency.
"""

import asyncio
import json
import logging
import os
import uuid
from datetime import datetime, timedelta, timezone
from typing import Literal, Optional

from pydantic import BaseModel, Field, ValidationError

from app.config import SITES

log = logging.getLogger("scheduler")

TICK_SECONDS = 30


def schedule_file() -> str:
    return os.getenv("BACKUP_SCHEDULE_FILE", "/app/data/backup-schedule.json")


class Schedule(BaseModel):
    every: Literal["daily", "weekly", "monthly"]
    time: str = Field("03:00", pattern=r"^([01]\d|2[0-3]):[0-5]\d$")  # HH:MM, UTC
    weekday: int = Field(6, ge=0, le=6)  # weekly, Mon=0
    day: int = Field(1, ge=1, le=28)  # monthly; 29-31 skipped to avoid short months


def next_run(now: datetime, spec: Schedule) -> datetime:
    hour, minute = map(int, spec.time.split(":"))
    run = now.replace(hour=hour, minute=minute, second=0, microsecond=0)
    if spec.every == "weekly":
        run += timedelta(days=(spec.weekday - run.weekday()) % 7)
        return run if run > now else run + timedelta(days=7)
    if spec.every == "monthly":
        run = run.replace(day=spec.day)
        if run <= now:
            run = (run.replace(day=1) + timedelta(days=32)).replace(day=spec.day)
        return run
    return run if run > now else run + timedelta(days=1)


def load_schedules() -> dict[str, Schedule]:
    """Unreadable file or invalid entries are logged and skipped, never fatal."""
    try:
        with open(schedule_file()) as f:
            raw = json.load(f)
    except FileNotFoundError:
        return {}
    except (OSError, ValueError) as exc:
        log.error("Cannot read %s: %s", schedule_file(), exc)
        return {}
    result = {}
    for site, spec in raw.items():
        try:
            if site in SITES:
                result[site] = Schedule(**spec)
        except (ValidationError, TypeError) as exc:
            log.error("Ignoring bad schedule for %s: %s", site, exc)
    return result


def set_schedule(site: str, spec: Optional[Schedule]) -> None:
    """Save or (spec=None) remove a site's schedule. shortcut: read-modify-write isn't locked, fine for two admins."""
    data = {s: v.model_dump() for s, v in load_schedules().items()}
    if spec is None:
        data.pop(site, None)
    else:
        data[site] = spec.model_dump()
    path = schedule_file()
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w") as f:
        json.dump(data, f, indent=2)
    os.replace(tmp, path)  # atomic: the loop never sees a half-written file


async def scheduler_loop() -> None:
    from app.api.backups import _jobs, _run_backup  # late import: avoids a cycle at startup

    due: dict[str, datetime] = {}
    seen: dict[str, Schedule] = {}
    while True:
        schedules = load_schedules()
        now = datetime.now(timezone.utc)
        for site in list(due):  # removed or edited in the UI: recompute from now
            if schedules.get(site) != seen[site]:
                del due[site]
        for site, spec in schedules.items():
            if site not in due:
                due[site], seen[site] = next_run(now, spec), spec
        for site in [s for s, at in due.items() if at <= now]:  # sequential: one pg_dump at a time
            job_id = str(uuid.uuid4())
            await _run_backup(job_id, site)  # records failures in _jobs, never raises
            job = _jobs[job_id]
            (log.info if job["status"] == "done" else log.error)(
                "Scheduled backup %s: %s (%s)", site, job["status"], job["message"]
            )
            due[site] = next_run(datetime.now(timezone.utc), seen[site])
        await asyncio.sleep(TICK_SECONDS)
