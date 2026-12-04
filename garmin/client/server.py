"""Garmin Connect Personal API -> remote MCP server (streamable HTTP) for claude.ai.

Auth flow (per Garmin docs):
  personal API key  --POST /personalapitoken-service/.../token (Authorization: ApiKey <key>)-->
  24h OAuth2 access token (raw JWT)  --Authorization: Bearer <jwt>-->  data endpoints

The MCP endpoint is served at /<MCP_PATH_SECRET>/mcp so the public tunnel URL alone
is not enough to reach your data.
"""

from __future__ import annotations

import asyncio
import base64
import datetime as dt
import json
import os
import time
from typing import Any

import httpx
from mcp.server.mcpserver import MCPServer
from mcp.server.transport_security import TransportSecuritySettings
from mcp.types import ToolAnnotations

API_KEY = os.environ.get("GARMIN_API_KEY", "").strip()
BASE_URL = os.environ.get(
    "GARMIN_BASE_URL",
    "https://personal.connectapi.garmin.cn"
    if os.environ.get("GARMIN_IS_CN", "").lower() in ("1", "true", "yes")
    else "https://personal.connectapi.garmin.com",
)
TOKEN_PATH = "/personalapitoken-service/personal-api/personal-api-key/token"
PATH_SECRET = os.environ.get("MCP_PATH_SECRET", "").strip("/ ")
HOST = os.environ.get("HOST", "127.0.0.1")
PORT = int(os.environ.get("PORT", "8787"))
MAX_CHARS = int(os.environ.get("MAX_RESPONSE_CHARS", "120000"))


# --------------------------------------------------------------------------- Garmin client


class GarminClient:
    def __init__(self, api_key: str, base_url: str) -> None:
        self._key = api_key
        self._http = httpx.AsyncClient(base_url=base_url, timeout=30.0)
        self._token: str | None = None
        self._exp: float = 0.0
        self._lock = asyncio.Lock()

    async def _refresh(self) -> str:
        r = await self._http.post(TOKEN_PATH, headers={"Authorization": f"ApiKey {self._key}"})
        if r.status_code != 200:
            raise RuntimeError(
                f"Garmin token exchange failed (HTTP {r.status_code}). "
                "The personal API key may be expired or deleted - create a new one at "
                "https://connect.garmin.com/app/settings/personalApiToken"
            )
        token = r.text.strip().strip('"')
        if token.startswith("{"):  # tolerate a JSON envelope if Garmin ever adds one
            token = json.loads(token)["access_token"]
        try:
            payload = token.split(".")[1]
            payload += "=" * (-len(payload) % 4)
            self._exp = float(json.loads(base64.urlsafe_b64decode(payload))["exp"])
        except Exception:
            self._exp = time.time() + 23 * 3600
        self._token = token
        return token

    async def token(self, force: bool = False) -> str:
        async with self._lock:
            if force or not self._token or time.time() > self._exp - 300:
                return await self._refresh()
            return self._token

    async def get(self, path: str, params: dict[str, Any] | None = None) -> Any:
        params = {k: v for k, v in (params or {}).items() if v is not None}
        for attempt in (0, 1):
            tok = await self.token(force=attempt == 1)
            r = await self._http.get(path, params=params, headers={"Authorization": f"Bearer {tok}"})
            if r.status_code == 401 and attempt == 0:
                continue
            break
        if r.status_code == 204 or not r.content:
            return None
        if r.status_code >= 400:
            raise RuntimeError(f"Garmin API {path} returned HTTP {r.status_code}: {r.text[:300]}")
        return r.json()

    async def get_bytes(self, path: str) -> bytes:
        for attempt in (0, 1):
            tok = await self.token(force=attempt == 1)
            r = await self._http.get(path, headers={"Authorization": f"Bearer {tok}"}, timeout=60.0)
            if r.status_code == 401 and attempt == 0:
                continue
            break
        if r.status_code >= 400:
            raise RuntimeError(f"Garmin API {path} returned HTTP {r.status_code}: {r.text[:300]}")
        return r.content


garmin = GarminClient(API_KEY, BASE_URL)


def _out(data: Any) -> str:
    """Compact JSON, truncated so a single tool call can't flood the context."""
    if data is None:
        return "No data returned for this request."
    s = json.dumps(data, separators=(",", ":"), ensure_ascii=False, default=str)
    if len(s) > MAX_CHARS:
        return s[:MAX_CHARS] + f'... [truncated: {len(s)} chars total; narrow the date range]'
    return s


def _date(d: str | None) -> str:
    """Accept YYYY-MM-DD, 'today', 'yesterday'; default today (server local time)."""
    today = dt.date.today()
    if not d or d.lower() == "today":
        return today.isoformat()
    if d.lower() == "yesterday":
        return (today - dt.timedelta(days=1)).isoformat()
    return dt.date.fromisoformat(d).isoformat()


def _range(start: str | None, end: str | None, default_days: int = 7) -> tuple[str, str]:
    e = _date(end)
    s = _date(start) if start else (dt.date.fromisoformat(e) - dt.timedelta(days=default_days - 1)).isoformat()
    return s, e


# --------------------------------------------------------------------------- MCP server

mcp = MCPServer(
    name="garmin",
    title="Garmin Connect",
    version="0.1.0",
    instructions=(
        "Read-only access to the user's own Garmin Connect data via Garmin's official Personal API. "
        "Dates are YYYY-MM-DD (or 'today'/'yesterday'). Prefer range tools for trends and keep "
        "ranges modest (<= ~31 days) to limit response size. Distances are meters, durations seconds."
    ),
)

RO = ToolAnnotations(readOnlyHint=True, openWorldHint=True)


@mcp.tool(annotations=RO)
async def get_profile_settings() -> str:
    """User profile settings: display name, units, time zone, locale, HR/power formats."""
    return _out(await garmin.get("/userprofile-service/userprofile/settings"))


@mcp.tool(annotations=RO)
async def get_daily_summary(date: str = "today") -> str:
    """Full daily summary for one day: steps, calories, distance, intensity minutes, floors,
    resting/min/max HR, stress, body battery, SpO2, respiration."""
    return _out(await garmin.get("/usersummary-service/usersummary/daily", {"calendarDate": _date(date)}))


@mcp.tool(annotations=RO)
async def get_daily_summaries(start_date: str | None = None, end_date: str | None = None) -> str:
    """Daily summaries for a date range (default last 7 days). Best tool for day-by-day trends."""
    s, e = _range(start_date, end_date)
    return _out(await garmin.get("/usersummary-service/v2/dailysummaries", {"startDate": s, "endDate": e}))


@mcp.tool(annotations=RO)
async def get_sleep(date: str = "today") -> str:
    """Detailed sleep for the night ending on `date`: stages, sleep score, HRV, respiration, SpO2."""
    return _out(await garmin.get("/sleep-service/sleep/dailySleep", {"date": _date(date)}))


@mcp.tool(annotations=RO)
async def get_sleep_summaries(start_date: str | None = None, end_date: str | None = None) -> str:
    """Sleep summaries (duration, stages, score) per night over a range (default last 7 days)."""
    s, e = _range(start_date, end_date)
    return _out(await garmin.get("/sleep-service/sleep/dailySleepSummariesByDate", {"startDate": s, "endDate": e}))


@mcp.tool(annotations=RO)
async def get_hrv(start_date: str | None = None, end_date: str | None = None) -> str:
    """Overnight HRV summaries per day (weekly avg, last-night avg, baseline, status). Default last 7 days."""
    s, e = _range(start_date, end_date)
    return _out(await garmin.get(f"/hrv-service/hrv/daily/{s}/{e}"))


@mcp.tool(annotations=RO)
async def get_hrv_detail(date: str = "today") -> str:
    """Detailed HRV readings for a single night."""
    return _out(await garmin.get(f"/hrv-service/hrv/{_date(date)}"))


@mcp.tool(annotations=RO)
async def get_heart_rate(date: str = "today") -> str:
    """Heart rate for one day: resting/min/max plus the intraday HR time series."""
    return _out(await garmin.get("/wellness-service/wellness/dailyHeartRate", {"date": _date(date)}))


@mcp.tool(annotations=RO)
async def get_heart_rate_zones() -> str:
    """Configured heart rate zones per sport."""
    return _out(await garmin.get("/biometric-service/heartRateZones/v2"))


@mcp.tool(annotations=RO)
async def get_body_battery(start_date: str | None = None, end_date: str | None = None) -> str:
    """Body Battery daily reports (charged/drained, highs/lows) over a range (default last 7 days)."""
    s, e = _range(start_date, end_date)
    return _out(await garmin.get("/wellness-service/wellness/bodyBattery/reports/daily", {"startDate": s, "endDate": e}))


@mcp.tool(annotations=RO)
async def get_stats(
    metric: str,
    start_date: str | None = None,
    end_date: str | None = None,
) -> str:
    """Daily aggregate stats over a range (default last 7 days).
    metric: one of 'steps', 'stress', 'hydration'."""
    if metric not in ("steps", "stress", "hydration"):
        return "metric must be one of: steps, stress, hydration"
    s, e = _range(start_date, end_date)
    return _out(await garmin.get(f"/usersummary-service/stats/{metric}/daily/{s}/{e}"))


@mcp.tool(annotations=RO)
async def get_spo2_acclimation(date: str = "today") -> str:
    """Pulse Ox / altitude acclimation data for a day."""
    return _out(await garmin.get(f"/wellness-service/wellness/daily/spo2acclimation/{_date(date)}"))


@mcp.tool(annotations=RO)
async def get_fitness_age(date: str = "today") -> str:
    """Fitness age and its contributing factors (VO2max, BMI, resting HR, vigorous days)."""
    return _out(await garmin.get(f"/fitnessage-service/fitnessage/v2/{_date(date)}"))


@mcp.tool(annotations=RO)
async def get_weight(start_date: str | None = None, end_date: str | None = None) -> str:
    """Weight / body composition entries over a range (default last 30 days). Weights are grams."""
    s, e = _range(start_date, end_date, default_days=30)
    return _out(await garmin.get(f"/weight-service/weight/range/{s}/{e}", {"includeAll": True}))


@mcp.tool(annotations=RO)
async def get_weight_goals(start_date: str | None = None, end_date: str | None = None) -> str:
    """Effective weight goals over a range (default last 30 days)."""
    s, e = _range(start_date, end_date, default_days=30)
    return _out(await garmin.get(f"/goal-service/goal/user/effective/weightgoal/{s}/{e}"))


@mcp.tool(annotations=RO)
async def get_nutrition(date: str = "today") -> str:
    """Food log for a day, with nutrition totals and goals."""
    return _out(
        await garmin.get(
            f"/nutrition-service/food/logs/{_date(date)}",
            {"includeGoals": True, "includeNutrition": True, "includeMedia": False},
        )
    )


@mcp.tool(annotations=RO)
async def get_menstrual_cycle(date: str = "today") -> str:
    """Menstrual cycle summary for the cycle containing `date` (empty if not tracked)."""
    return _out(await garmin.get(f"/periodichealth-service/menstrualcycle/summary/{_date(date)}"))


@mcp.tool(annotations=RO)
async def list_activities(
    start_date: str | None = None,
    end_date: str | None = None,
    activity_type: str | None = None,
    search: str | None = None,
    limit: int = 20,
    start: int = 0,
    detailed: bool = False,
) -> str:
    """List activities, newest first. Optional filters: date range, activity_type
    (e.g. 'running', 'cycling', 'swimming', 'strength_training'), free-text `search` on name.
    Paginate with `start`. Returns key fields per activity (id, type, time, distance, duration,
    HR, HR zones, training effect/load); set detailed=True for Garmin's full raw records."""
    params = {
        "start": start,
        "limit": max(1, min(limit, 100)),
        "startDate": _date(start_date) if start_date else None,
        "endDate": _date(end_date) if end_date else None,
        "activityType": activity_type,
        "search": search,
    }
    path = "/activitylist-service/activities/search/activities"
    try:
        acts = await garmin.get(path, params)
    except RuntimeError as e:
        # Garmin's activityType only takes parent types (running, cycling, fitness_equipment, swimming...);
        # child types like strength_training / lap_swimming must go in activitySubType.
        if not activity_type or "HTTP 400" not in str(e):
            raise
        params["activitySubType"], params["activityType"] = activity_type, None
        acts = await garmin.get(path, params)
    if detailed or not isinstance(acts, list):
        return _out(acts)
    return _out([_slim_activity(a) for a in acts])


_ACTIVITY_KEEP = (
    "activityId", "activityName", "startTimeLocal", "distance", "duration", "movingDuration",
    "elapsedDuration", "averageSpeed", "averageHR", "maxHR", "calories", "steps",
    "aerobicTrainingEffect", "anaerobicTrainingEffect", "trainingEffectLabel", "activityTrainingLoad",
    "moderateIntensityMinutes", "vigorousIntensityMinutes", "differenceBodyBattery", "lapCount",
    "totalSets", "totalReps", "activeSets", "isPR",
    "hrTimeInZone_1", "hrTimeInZone_2", "hrTimeInZone_3", "hrTimeInZone_4", "hrTimeInZone_5",
)


def _slim_activity(a: dict) -> dict:
    out = {k: a[k] for k in _ACTIVITY_KEEP if a.get(k) is not None}
    out["type"] = (a.get("activityType") or {}).get("typeKey")
    return out


@mcp.tool(annotations=RO)
async def get_activity(activity_id: int) -> str:
    """Full detail for one activity (summary metrics, splits summary, training effect, etc.)."""
    return _out(await garmin.get(f"/activity-service/activity/{activity_id}"))


def _exercise_name(category: Any, subtype: Any) -> str | None:
    """FIT category + subtype -> e.g. 'hip_raise/barbell_hip_thrust_on_floor'. Watch guesses are lists;
    the first entry is the most likely one."""
    from garmin_fit_sdk import Profile

    c = category[0] if isinstance(category, list) else category
    n = subtype[0] if isinstance(subtype, list) else subtype
    if not c or c == "unknown":
        return None
    name = Profile["types"].get(f"{c}_exercise_name", {}).get(n) if isinstance(n, int) else None
    return f"{c}/{name}" if name else str(c)


async def _fit_messages(activity_id: int) -> tuple[dict, list]:
    """Download an activity's original FIT file and decode it -> (messages, decode errors)."""
    import io
    import zipfile

    from garmin_fit_sdk import Decoder, Stream

    raw = await garmin.get_bytes(f"/download-service/files/activity/{activity_id}")
    if raw[:2] == b"PK":
        with zipfile.ZipFile(io.BytesIO(raw)) as z:
            fit_name = next(n for n in z.namelist() if n.lower().endswith(".fit"))
            raw = z.read(fit_name)
    return Decoder(Stream.from_byte_array(bytearray(raw))).read()


async def run_laps(activity_id: int) -> list[dict]:
    """Laps of a run from its FIT file (auto-lap is 1 km): distance, time, pace, HR, cadence, ascent.
    The JSON /activity-service/.../splits endpoint is 404 for personal API keys, so the FIT file is the source."""
    msgs, _ = await _fit_messages(activity_id)
    out = []
    for i, m in enumerate(msgs.get("lap_mesgs", []), 1):
        d, t = m.get("total_distance") or 0, m.get("total_timer_time") or 0
        p = t / (d / 1000) if d else None
        cad = m.get("avg_running_cadence") or m.get("avg_cadence")
        out.append({
            "lap": i,
            "km": round(d / 1000, 3),
            "sec": round(t, 1),
            "pace": f"{round(p) // 60}:{round(p) % 60:02d}" if p else None,
            "hr": m.get("avg_heart_rate"),
            "max_hr": m.get("max_heart_rate"),
            "cadence": round(cad * 2) if cad else None,  # FIT stores strides/min per foot
            "ascent_m": m.get("total_ascent"),
        })
    return out


@mcp.tool(annotations=RO)
async def get_run_laps(activity_id: int) -> str:
    """Per-lap (usually per-km) splits of a run, decoded from its FIT file: pace, avg/max HR, cadence (spm), ascent."""
    return _out(await run_laps(activity_id))


@mcp.tool(annotations=RO)
async def get_strength_sets(activity_id: int) -> str:
    """Per-set detail for a strength-training activity, decoded from the activity's original FIT file:
    each active set's reps, weight (kg), duration (s) and following rest (s), plus the watch's
    exercise guess (null when the watch couldn't tell; exercise names edited later in the Garmin
    Connect app are not in the FIT file). Includes session totals: sets, reps, volume (kg x reps)."""
    msgs, errors = await _fit_messages(activity_id)
    sets_raw = msgs.get("set_mesgs", [])
    if not sets_raw:
        return "No set data in this activity's FIT file (not a strength activity, or sets weren't recorded)."

    sets: list[dict] = []
    for m in sets_raw:
        if m.get("set_type") == "rest":
            if sets:
                sets[-1]["rest_s"] = round(m.get("duration") or 0, 1)
            continue
        reps, weight = m.get("repetitions"), m.get("weight")
        sets.append({
            "set": len(sets) + 1,
            "start": str(m.get("start_time")),
            "exercise": _exercise_name(m.get("category"), m.get("category_subtype")),
            "reps": reps,
            "weight_kg": round(weight, 2) if weight is not None else None,
            "duration_s": round(m.get("duration") or 0, 1),
        })
    total_reps = sum(s["reps"] or 0 for s in sets)
    volume = sum((s["reps"] or 0) * (s["weight_kg"] or 0) for s in sets)
    return _out({
        "activity_id": activity_id,
        "totals": {"sets": len(sets), "reps": total_reps, "volume_kg": round(volume, 1)},
        "sets": sets,
        "decode_errors": [str(e) for e in errors] or None,
    })


@mcp.tool(annotations=RO)
async def get_activity_workouts(activity_id: int) -> str:
    """Planned structured workout attached to an activity (usually empty). For what was actually
    done in a strength session (reps/weight per set) use get_strength_sets."""
    return _out(await garmin.get(f"/activity-service/activity/{activity_id}/workouts"))


@mcp.tool(annotations=RO)
async def get_wellness_activity_summary(start_date: str | None = None, end_date: str | None = None) -> str:
    """Wellness activity summaries over a range (default last 7 days)."""
    s, e = _range(start_date, end_date)
    return _out(await garmin.get(f"/wellnessactivity-service/activity/summary/range/{s}/{e}"))


# --------------------------------------------------------------------------- entrypoint


def main() -> None:
    if not API_KEY:
        raise SystemExit("GARMIN_API_KEY is not set")
    if len(PATH_SECRET) < 16:
        raise SystemExit(
            "MCP_PATH_SECRET must be set (>=16 chars). Generate one with:\n"
            "  python3 -c 'import secrets;print(secrets.token_urlsafe(24))'"
        )
    import uvicorn

    path = f"/{PATH_SECRET}/mcp"
    print(f"Garmin MCP listening on http://{HOST}:{PORT}/<secret>/mcp  (base {BASE_URL})", flush=True)
    app = mcp.streamable_http_app(
        streamable_http_path=path,
        stateless_http=os.environ.get("MCP_STATELESS", "0") == "1",
        json_response=os.environ.get("MCP_JSON", "0") == "1",
        # The Host header will be the public tunnel hostname, so the localhost-only
        # DNS-rebinding guard has to go; the unguessable path is the access control.
        transport_security=TransportSecuritySettings(enable_dns_rebinding_protection=False),
        host=HOST,
    )
    if os.environ.get("MCP_DEBUG"):
        app = _debug_wrap(app)

    import logging

    class _RedactSecret(logging.Filter):
        """Keep the URL secret out of uvicorn's access log (it records request paths)."""

        def filter(self, record: logging.LogRecord) -> bool:
            if record.args:
                record.args = tuple(
                    a.replace(PATH_SECRET, "<secret>") if isinstance(a, str) else a for a in record.args
                )
            return True

    config = uvicorn.Config(app, host=HOST, port=PORT, log_level="info")
    server = uvicorn.Server(config)  # Config() sets up logging, so attach the filter after it
    logging.getLogger("uvicorn.access").addFilter(_RedactSecret())
    server.run()


def _debug_wrap(app):
    """Log each request's method/headers/JSON-RPC body and the first bytes of the response."""

    async def wrapped(scope, receive, send):
        if scope["type"] != "http":
            return await app(scope, receive, send)
        hdrs = {k.decode(): v.decode() for k, v in scope["headers"]
                if k.decode() in ("accept", "content-type", "mcp-protocol-version", "mcp-session-id",
                                  "user-agent", "authorization", "origin")}
        if "authorization" in hdrs:
            hdrs["authorization"] = hdrs["authorization"][:12] + "..."
        body = b""

        async def recv():
            nonlocal body
            msg = await receive()
            if msg["type"] == "http.request":
                body += msg.get("body", b"")
            return msg

        status, out = None, b""

        async def snd(msg):
            nonlocal status, out
            if msg["type"] == "http.response.start":
                status = msg["status"]
                print(f"[dbg] <- status {status} resp-headers="
                      f"{ {k.decode(): v.decode() for k, v in msg.get('headers', [])} }", flush=True)
            elif msg["type"] == "http.response.body":
                out += msg.get("body", b"")
            await send(msg)

        p = scope["path"].replace(PATH_SECRET, "<secret>")
        await app(scope, recv, snd)
        print(f"[dbg] -> {scope['method']} {p} headers={hdrs}", flush=True)
        print(f"[dbg]    req-body={body[:600].decode(errors='replace')}", flush=True)
        print(f"[dbg]    resp-body({len(out)}B)={out[:1500].decode(errors='replace')}", flush=True)

    return wrapped


if __name__ == "__main__":
    main()
