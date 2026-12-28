from datetime import datetime, timezone

import pytest
from pydantic import ValidationError

from app import scheduler
from app.scheduler import Schedule, SiteSettings, load_settings, next_run, selection, set_settings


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


def test_settings_roundtrip(sched_file):
    assert load_settings() == {}
    set_settings("poetry-site", SiteSettings(schedule=Schedule(every="monthly")))
    set_settings("news-site", SiteSettings(db=False, volumes=["photos"]))
    got = load_settings()
    assert got["poetry-site"].schedule.every == "monthly"
    assert got["news-site"].db is False and got["news-site"].volumes == ["photos"]


def test_load_skips_bad_entries_and_garbage(sched_file):
    sched_file.parent.mkdir()
    sched_file.write_text('{"poetry-site": {"schedule": {"every": "hourly"}}, "nope": {}, "news-site": {"db": false}}')
    assert list(load_settings()) == ["news-site"]
    sched_file.write_text("not json")
    assert load_settings() == {}


def test_selection_defaults_and_choices(sched_file):
    assert selection("family-kitchen-recipes")[0] is True
    assert [v["name"] for v in selection("family-kitchen-recipes")[1]] == ["uploads", "documents"]
    set_settings("family-kitchen-recipes", SiteSettings(db=False, volumes=["documents"]))
    with_db, vols = selection("family-kitchen-recipes")
    assert with_db is False and [v["name"] for v in vols] == ["documents"]


async def test_api_settings(client, auth_headers, sched_file):
    url = "/api/sites/poetry-site/settings"
    r = await client.put(url, json={"db": False, "volumes": ["uploads"], "schedule": {"every": "weekly", "weekday": 1}}, headers=auth_headers)
    assert r.status_code == 200
    site = next(x for x in (await client.get("/api/sites", headers=auth_headers)).json() if x["name"] == "poetry-site")
    assert site["settings"]["db"] is False and site["next_run"] and site["has_db"]
    assert (await client.put(url, json={"volumes": ["nope"]}, headers=auth_headers)).status_code == 422
    assert (await client.put(url, json={"db": False, "volumes": []}, headers=auth_headers)).status_code == 422
    assert (await client.put(url, json={"schedule": {"every": "hourly"}}, headers=auth_headers)).status_code == 422
    assert (await client.put(url, json={"retention": 0}, headers=auth_headers)).status_code == 422
    assert (await client.put(url, json={"retention": 6}, headers=auth_headers)).status_code == 200
    site = next(x for x in (await client.get("/api/sites", headers=auth_headers)).json() if x["name"] == "poetry-site")
    assert site["settings"]["retention"] == 6
    assert (await client.put("/api/sites/nope/settings", json={}, headers=auth_headers)).status_code == 404
    assert (await client.put(url, json={})).status_code in (401, 403)
