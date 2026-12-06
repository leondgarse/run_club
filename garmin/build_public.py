"""Write public/<runner>.json (e.g. public/wgw.json): the only Garmin-derived data that goes on the public site.

    RUNNER=WGW python3 -I garmin/build_public.py

Contains: the activity calendar, weekly minutes per activity type (+ km run, activity count), and today's suggestion
(from private/<RUNNER>/suggestion.json, written by the daily Claude run). No HRV, sleep, body battery,
weights, paces or heart rates. The suggestion is checked for recovery figures before it is used.
"""

from __future__ import annotations

import datetime as dt
import json
import re
import sys
import os
from pathlib import Path

RUNNER = os.environ.get("RUNNER") or sys.exit("RUNNER not set (e.g. RUNNER=WGW)")
REPO = Path(__file__).resolve().parents[1]
HERE = REPO / "private" / RUNNER  # the runner's private data folder (gitignored)
# The only file this pipeline writes outside private/.
OUT = REPO / "public" / f"{RUNNER.lower()}.json"

CALLS = {"rest", "easy", "planned", "quality", "gym"}
# Recovery metrics followed (or preceded) closely by a number = a private reading leaking out.
LEAK = re.compile(
    r"(hrv|heart rate variability|sleep(ing)?\s*(hr|heart)|resting\s*hr|body\s*battery|rem\b|deep sleep|sleep score"
    r"|心率变异|睡眠|静息心率|身体电量|快速眼动|深睡|浅睡)"
    r"[^.;。；\n]{0,25}\d|\d[^.;。；\n]{0,12}(ms\b|hrv|毫秒)", re.I)


# Anything that looks like system/personal details (Claude Code gives the model the account email and machine
# context; nothing should ever copy it into a public card).
SYS = re.compile(
    r"[\w.+-]+@[\w-]+\.[\w.-]+|https?://|\bwww\.|\b[\w-]+\.(com|net|org|io|dev|app|ai|cn|life)\b"
    r"|(^|[\s(])(/|~/)(Users|private|var|tmp|home|etc|opt|Library)\b|\b\d{1,3}(\.\d{1,3}){3}\b"
    r"|\b(darwin|macos|zsh|system prompt|working directory|api[ _-]?key|passcode|password|token|claude code|oauth)\b",
    re.I)


# Mirrors run_club public/plans.js cleanChange (the site checks it again when WGW taps Accept).
DAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
KINDS = {"Easy", "Long", "Long · Easy", "Tempo", "Threshold", "Interval", "Repetition", "Goal pace", "Test", "Race",
         "Strength", "Cross", "Rest"}
PLAN_TEXT = re.compile(r"^[A-Za-z0-9 .,:;'’()+\-–—/&!?@×·%~≤≥=]*$")


def plan_change(c, today):
    """Claude's optional proposal → {start, end, why, sessions: [{date, kind, title, meta}]}, or None if absent or
    malformed. A date range from today, at most 14 days; dates in it without a session are rest (public/plans.js)."""
    if not isinstance(c, dict) or not isinstance(c.get("sessions"), list):
        return None
    try:
        t = dt.date.fromisoformat(today)
        start, end = dt.date.fromisoformat(str(c.get("start"))), dt.date.fromisoformat(str(c.get("end")))
    except ValueError:
        return None
    start = max(start, t)
    if end < start or end > t + dt.timedelta(days=13):
        print("    plan_change dropped: bad dates", file=sys.stderr)
        return None
    out = []
    for x in c["sessions"][:20]:
        if not isinstance(x, dict):
            return None
        try:
            d = dt.date.fromisoformat(str(x.get("date")))
        except ValueError:
            return None
        kind = x.get("kind")
        title = " ".join(str(x.get("title") or ("Rest" if kind == "Rest" else "")).split())
        meta = " ".join(str(x.get("meta") or "").split())
        if (not start <= d <= end or kind not in KINDS or not title or len(title) > 50 or len(meta) > 40
                or not PLAN_TEXT.match(title) or not PLAN_TEXT.match(meta)):
            print(f"    plan_change dropped: bad session {x!r}"[:200], file=sys.stderr)
            return None
        out.append({"date": d.isoformat(), "kind": kind, "title": title, "meta": meta})
    why = " ".join(str(c.get("why") or "").split())
    if not why or len(why) > 200 or not PLAN_TEXT.match(why):
        print("    plan_change dropped: bad reason", file=sys.stderr)
        return None
    if any(LEAK.search(t) or SYS.search(t) for t in [why] + [x["title"] + " " + x["meta"] for x in out]):
        print("plan_change dropped: reason not publishable", file=sys.stderr)
        return None
    return {"start": start.isoformat(), "end": end.isoformat(), "why": why, "sessions": sorted(out, key=lambda x: x["date"])}


KG = re.compile(r"(\d+(?:\.\d+)?)\s*(?:kg|公斤|千克)", re.I)


def gym_text(v, limit):
    """One line of the gym block, or None: short, no recovery figures or system details. Prescribed loads in kg are
    shown (WGW's choice), but only loads from today's computed gym_next (or the deadlift cap)."""
    if not isinstance(v, str) or not v.strip() or len(v) > limit or LEAK.search(v) or SYS.search(v):
        return None
    if any(float(m) not in ALLOWED_KG for m in KG.findall(v)):
        return None
    return v.strip()


def allowed_kg():
    """Every kg figure in today's computed workout (context.json gym_next), plus the deadlift cap."""
    try:
        g = json.loads((HERE / "context.json").read_text()).get("gym_next") or {}
    except Exception:
        g = {}
    text = " ".join(str(i.get("load", "")) for i in g.get("workout", []))
    try:
        cap = {float(json.loads((HERE / "athlete.json").read_text())["deadlift_cap"]["kg"])}
    except Exception:
        cap = set()
    return cap | {float(x) for x in re.findall(r"\d+(?:\.\d+)?", text)}


ALLOWED_KG = set()


def clean_gym(g):
    """{title, items, note} for the next gym session, or None if any line fails the checks."""
    if not isinstance(g, dict) or not isinstance(g.get("items"), list) or not 1 <= len(g["items"]) <= 8:
        return None
    items = [gym_text(x, 70) for x in g["items"]]
    title = gym_text(g.get("title"), 50)
    note = gym_text(g["note"], 140) if g.get("note") else None
    if None in items or not title or (g.get("note") and not note):
        print(f"gym dropped: a line failed the check: {g!r}"[:300], file=sys.stderr)
        return None
    return {"title": title, "items": items, **({"note": note} if note else {})}


def check_suggestion(s, today):
    if not isinstance(s, dict):
        return None, "missing"
    if s.get("date") != today:
        return None, f"stale (dated {s.get('date')})"
    if s.get("call") not in CALLS:
        return None, f"bad call {s.get('call')!r}"
    out = {"date": today, "call": s["call"]}
    for k, limit in (("headline", 90), ("check", 140), ("session", 120), ("why", 320), ("next", 200), ("yesterday", 240),
                     ("club", 200)):
        v = s.get(k)
        if v is None:
            continue
        if not isinstance(v, str) or len(v) > limit:
            return None, f"{k} too long or not text"
        if LEAK.search(v):
            return None, f"{k} contains a recovery figure: {v!r}"
        if SYS.search(v):
            return None, f"{k} looks like system or personal details"
        out[k] = v.strip()
    if not out.get("headline"):
        return None, "no headline"
    if s.get("evening") is True:  # the preview written the evening before (garmin/daily.sh --evening)
        out["evening"] = True
    for k, limit in (("science", 300), ("reply", 300)):
        v = s.get(k)
        if isinstance(v, str) and v.strip() and len(v) <= limit and not LEAK.search(v) and not SYS.search(v):
            out[k] = v.strip()
    gym = clean_gym(s.get("gym"))
    if gym:
        out["gym"] = gym
    pc = plan_change(s.get("plan_change"), today)
    if pc:
        out["plan_change"] = pc
    zh = s.get("zh")
    if isinstance(zh, dict):  # Chinese copy: same checks; dropped (English still published) if anything is off
        clean = {}
        for k, limit in (("headline", 90), ("check", 140), ("session", 120), ("why", 320), ("next", 200), ("yesterday", 240), ("club", 200),
                         ("science", 300), ("reply", 300), ("plan_why", 200)):
            if k in ("science", "reply", "check") and k not in out:
                continue
            if k == "plan_why" and "plan_change" not in out:
                continue
            v = zh.get(k)
            if v is None:
                continue
            if not isinstance(v, str) or len(v) > limit or LEAK.search(v) or SYS.search(v):
                print(f"zh dropped: {k} failed the check: {v!r}", file=sys.stderr)
                clean = None
                break
            clean[k] = v.strip()
        if clean and "gym" in out:
            g = clean_gym(zh.get("gym"))
            if g and len(g["items"]) == len(out["gym"]["items"]):
                clean["gym"] = g
        if clean:
            out["zh"] = clean
    return out, None


def main():
    ALLOWED_KG.update(allowed_kg())
    derived = json.loads((HERE / "derived.json").read_text())
    today = derived["range"][1]
    # The calendar's "today" is the latest data day; the suggestion is for the actual date (tomorrow for the evening
    # preview, FOR_DATE from garmin/daily.sh).
    real_today = os.environ.get("FOR_DATE") or dt.date.today().isoformat()
    sugg_path = HERE / "suggestion.json"
    raw = json.loads(sugg_path.read_text()) if sugg_path.exists() else None
    sugg, why = check_suggestion(raw, real_today)
    if why:
        print(f"suggestion not published: {why}", file=sys.stderr)

    cal = {d: {"gym": v["gym"], "cardio": v["cardio"]} for d, v in derived["cal"].items()}
    weekly = [{k: v for k, v in w.items() if k in ("week", "gym", "run", "swim", "bike", "hike")}
              for w in derived["weekly"]]
    # Weekly km run and number of activities (WGW's choice, for the site's week summary); no paces or HR here.
    km, n = {}, {}
    for a in json.loads((HERE / "activities.json").read_text()):
        d = dt.date.fromisoformat(a["startTimeLocal"][:10])
        wk = (d - dt.timedelta(days=d.weekday())).isoformat()
        n[wk] = n.get(wk, 0) + 1
        if a.get("type") in ("running", "treadmill_running"):
            km[wk] = km.get(wk, 0) + (a.get("distance") or 0) / 1000
    for w in weekly:
        w["n"] = n.get(w["week"], 0)
        if km.get(w["week"]):
            w["km"] = round(km[w["week"]], 1)
    pub = {
        "generated": dt.datetime.now().strftime("%Y-%m-%d %H:%M"),
        "dataThrough": today,
        "suggestion": sugg,
        "calendar": cal,
        "weekly": weekly,
    }
    OUT.write_text(json.dumps(pub, ensure_ascii=False, separators=(",", ":")))
    print(f"wrote {OUT} ({OUT.stat().st_size // 1024} KB, suggestion {'ok' if sugg else 'none'})")


if __name__ == "__main__":
    main()
