from datetime import datetime, timezone

import pytest
from pydantic import ValidationError

from app import scheduler
from app.scheduler import Schedule, load_schedules, next_run, set_schedule


def dt(*a):
    return datetime(*a, tzinfo=timezone.utc)


NOW = dt(2026, 12, 27, 10, 0)  # Sunday


def test_daily():
    assert next_run(NOW, Schedule(every="daily", time="23:30")) == dt(2026, 12, 27, 23, 30)
    assert next_run(NOW, Schedule(every="daily")) == dt(2026, 12, 28, 3, 0)


def test_weekly():
    assert next_run(NOW, Schedule(every="weekly", weekday=6)) == dt(2027, 1, 3, 3, 0)
    assert next_run(NOW, Schedule(every="weekly", weekday=2)) == dt(2026, 12, 30, 3, 0)


def test_monthly():
    assert next_run(NOW, Schedule(every="monthly", day=28)) == dt(2026, 12, 28, 3, 0)
    assert next_run(NOW, Schedule(every="monthly", day=1)) == dt(2027, 1, 1, 3, 0)  # year rollover
    assert next_run(dt(2027, 1, 31, 10), Schedule(every="monthly", day=15)) == dt(2027, 2, 15, 3, 0)


@pytest.mark.parametrize("bad", [
    {"every": "hourly"}, {"every": "monthly", "day": 31}, {"every": "daily", "time": "25:00"},
    {"every": "weekly", "weekday": 7},
])
def test_schedule_validation(bad):
    with pytest.raises(ValidationError):
        Schedule(**bad)


@pytest.fixture
def sched_file(tmp_path, monkeypatch):
    monkeypatch.setenv("BACKUP_SCHEDULE_FILE", str(tmp_path / "data" / "s.json"))
    return tmp_path / "data" / "s.json"


def test_set_load_remove_roundtrip(sched_file):
    assert load_schedules() == {}
    set_schedule("poetry-site", Schedule(every="monthly"))
    set_schedule("news-site", Schedule(every="daily", time="01:15"))
    assert load_schedules()["news-site"].time == "01:15"
    set_schedule("poetry-site", None)
    assert list(load_schedules()) == ["news-site"]


def test_load_skips_bad_entries_and_garbage(sched_file):
    sched_file.parent.mkdir()
    sched_file.write_text('{"poetry-site": {"every": "hourly"}, "nope": {"every": "daily"}, "news-site": {"every": "daily"}}')
    assert list(load_schedules()) == ["news-site"]
    sched_file.write_text("not json")
    assert load_schedules() == {}


async def test_api_put_get_delete(client, auth_headers, sched_file):
    r = await client.put("/api/schedules/poetry-site", json={"every": "weekly", "weekday": 1}, headers=auth_headers)
    assert r.status_code == 200
    site = next(s for s in (await client.get("/api/sites", headers=auth_headers)).json() if s["name"] == "poetry-site")
    assert site["schedule"]["every"] == "weekly" and site["next_run"]
    assert (await client.put("/api/schedules/poetry-site", json={"every": "hourly"}, headers=auth_headers)).status_code == 422
    assert (await client.put("/api/schedules/nope", json={"every": "daily"}, headers=auth_headers)).status_code == 404
    assert (await client.delete("/api/schedules/poetry-site", headers=auth_headers)).status_code == 200
    assert load_schedules() == {}
    assert (await client.put("/api/schedules/poetry-site", json={"every": "daily"})).status_code in (401, 403)
