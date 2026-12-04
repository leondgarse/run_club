"""Incremental local cache of Garmin data for training analysis.

    cd garmin/client && RUNNER=WGW uv run python ../sync.py            # update from last stored date
    cd garmin/client && RUNNER=WGW uv run python ../sync.py 2026-01-01 # (re)fetch from a given date

Writes, into private/<RUNNER>/ (gitignored):
  activities.json     slim activity summaries (all types), sorted by start time
  strength_sets.json  {activity_id: per-set detail} for strength sessions
  laps.json           {activity_id: [per-km lap: pace, HR, cadence, ascent]} for runs, from the FIT file
  hrv.json            nightly HRV summaries, one per calendar day
  body_battery.json   daily charged/drained + events (raw value arrays dropped)
  sleep.json          nightly sleep summaries (duration, stages, score, resting HR, sleep need)
Needs GARMIN_API_KEY in the environment (see garmin/daily.sh).
"""

from __future__ import annotations

import asyncio
import datetime as dt
import json
import os
import sys
from pathlib import Path

RUNNER = os.environ.get("RUNNER") or sys.exit("RUNNER not set (e.g. RUNNER=WGW)")
REPO = Path(__file__).resolve().parents[1]
HERE = REPO / "private" / RUNNER  # the runner's private data folder (gitignored)
sys.path.insert(0, str(Path(__file__).resolve().parent / "client"))
import server  # noqa: E402

DEFAULT_START = dt.date(2026, 1, 1)
OVERLAP_DAYS = 3  # refetch a few days so late-synced data and HRV recalcs land


def load(name: str, default):
    p = HERE / name
    return json.loads(p.read_text()) if p.exists() else default


def save(name: str, data) -> None:
    tmp = HERE / (name + ".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1))
    os.replace(tmp, HERE / name)


def chunks(start: dt.date, end: dt.date, days: int = 28):
    while start <= end:
        e = min(start + dt.timedelta(days=days - 1), end)
        yield start, e
        start = e + dt.timedelta(days=1)


async def sync_activities(start: dt.date, end: dt.date) -> list[dict]:
    acts = {a["activityId"]: a for a in load("activities.json", [])}
    path = "/activitylist-service/activities/search/activities"
    offset = 0
    while True:
        page = await server.garmin.get(path, {
            "start": offset, "limit": 100,
            "startDate": start.isoformat(), "endDate": end.isoformat(),
        })
        if not page:
            break
        for a in page:
            acts[a["activityId"]] = server._slim_activity(a)
        offset += len(page)
        if len(page) < 100:
            break
    out = sorted(acts.values(), key=lambda a: a["startTimeLocal"])
    save("activities.json", out)
    return out


async def sync_strength(acts: list[dict]) -> int:
    sets = load("strength_sets.json", {})
    new = 0
    for a in acts:
        key = str(a["activityId"])
        if a.get("type") != "strength_training" or key in sets:
            continue
        raw = await server.get_strength_sets(a["activityId"])
        try:
            sets[key] = json.loads(raw)
        except json.JSONDecodeError:
            sets[key] = {"activity_id": a["activityId"], "note": raw}
        new += 1
    save("strength_sets.json", sets)
    return new


RUN_TYPES = ("running", "treadmill_running", "trail_running")


async def sync_laps(acts: list[dict]) -> int:
    """Per-km laps for runs, decoded once from the FIT file (like strength sets) and never refetched."""
    laps = load("laps.json", {})
    new = 0
    for a in acts:
        key = str(a["activityId"])
        if a.get("type") not in RUN_TYPES or key in laps:
            continue
        try:
            laps[key] = await server.run_laps(a["activityId"])
        except Exception as e:  # one bad file shouldn't stop the sync; retried next run
            print(f"laps {key}: {e}", file=sys.stderr)
            continue
        new += 1
    save("laps.json", laps)
    return new


async def sync_daily(start: dt.date, end: dt.date) -> None:
    hrv = {h["calendarDate"]: h for h in load("hrv.json", [])}
    bb = {b["date"]: b for b in load("body_battery.json", [])}
    sleep = {x["calendarDate"]: x for x in load("sleep.json", [])}
    for s, e in chunks(start, end):
        h = await server.garmin.get(f"/hrv-service/hrv/daily/{s}/{e}")
        for x in (h or {}).get("hrvSummaries", []):
            hrv[x["calendarDate"]] = x
        b = await server.garmin.get(
            "/wellness-service/wellness/bodyBattery/reports/daily",
            {"startDate": s.isoformat(), "endDate": e.isoformat()},
        )
        for x in b or []:
            x.pop("bodyBatteryValuesArray", None)
            x.pop("bodyBatteryValueDescriptorDTOList", None)
            bb[x["date"]] = x
        sl = await server.garmin.get(
            "/sleep-service/sleep/dailySleepSummariesByDate",
            {"startDate": s.isoformat(), "endDate": e.isoformat()},
        )
        for x in sl or []:
            if x.get("calendarDate") and x.get("sleepTimeSeconds"):
                sleep[x["calendarDate"]] = x
    save("hrv.json", [hrv[k] for k in sorted(hrv)])
    save("body_battery.json", [bb[k] for k in sorted(bb)])
    save("sleep.json", [sleep[k] for k in sorted(sleep)])


def last_date() -> dt.date | None:
    acts = load("activities.json", [])
    hrv = load("hrv.json", [])
    dates = [a["startTimeLocal"][:10] for a in acts[-1:]] + [h["calendarDate"] for h in hrv[-1:]]
    return dt.date.fromisoformat(min(dates)) if dates else None


async def main() -> None:
    end = dt.date.today()
    if len(sys.argv) > 1:
        start = dt.date.fromisoformat(sys.argv[1])
    else:
        ld = last_date()
        start = ld - dt.timedelta(days=OVERLAP_DAYS) if ld else DEFAULT_START
    acts = await sync_activities(start, end)
    n_sets = await sync_strength(acts)
    n_laps = await sync_laps(acts)
    await sync_daily(start, end)
    print(f"synced {start}..{end}: {len(acts)} activities total, {n_sets} new strength sessions decoded, "
          f"{n_laps} new runs with laps")


if __name__ == "__main__":
    asyncio.run(main())
