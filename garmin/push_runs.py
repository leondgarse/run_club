"""Push WGW's runs (date, start, km, moving time, avg/max HR; last 180 days) to the Run Club site's
/api/wgwruns, behind the passcode, for the Pace vs heart rate chart. Nothing else from private/ is sent.
The site only has this endpoint for WGW; another runner would need their own table/endpoint first.

    RUNNER=WGW RUNCLUB_PASSCODE=... python3 -I garmin/push_runs.py
"""

from __future__ import annotations

import datetime as dt
import json
import os
import sys
import urllib.request
from pathlib import Path

RUNNER = os.environ.get("RUNNER") or sys.exit("RUNNER not set (e.g. RUNNER=WGW)")
REPO = Path(__file__).resolve().parents[1]
HERE = REPO / "private" / RUNNER  # the runner's private data folder (gitignored)
URL = "https://run-club-b9w.pages.dev/api/wgwruns"


def hms(s: float) -> str:
    s = round(s)
    return f"{s // 3600}:{s % 3600 // 60:02d}:{s % 60:02d}" if s >= 3600 else f"{s // 60}:{s % 60:02d}"


def bpm(v):
    return int(round(v)) if v and 40 <= v <= 230 else None


def main():
    if RUNNER != "WGW":
        sys.exit(f"no runs endpoint for {RUNNER} on the site yet")
    since = (dt.date.today() - dt.timedelta(days=180)).isoformat()
    runs = {}
    for a in json.loads((HERE / "activities.json").read_text()):
        if a.get("type") not in ("running", "treadmill_running"):
            continue
        day, start = a["startTimeLocal"][:10], a["startTimeLocal"][11:16]
        km, sec = (a.get("distance") or 0) / 1000, a.get("movingDuration") or a.get("duration") or 0
        if day < since or km < 0.5 or sec < 60:
            continue
        runs[(day, start)] = {"date": day, "start": start, "km": round(km, 2), "duration": hms(sec),
                              "hr": bpm(a.get("averageHR")), "max_hr": bpm(a.get("maxHR"))}
    body = json.dumps({"runs": sorted(runs.values(), key=lambda r: (r["date"], r["start"]))}).encode()
    req = urllib.request.Request(URL, data=body, method="POST", headers={
        "content-type": "application/json", "x-passcode": os.environ.get("RUNCLUB_PASSCODE", ""), "user-agent": "run-club-daily"})
    with urllib.request.urlopen(req, timeout=20) as r:
        print(f"pushed {json.load(r).get('n')} runs")


if __name__ == "__main__":
    try:
        main()
    except Exception as e:  # the chart just stays a day old
        print(f"push_runs failed: {e}", file=sys.stderr)
        sys.exit(1)
