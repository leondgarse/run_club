"""Build private/<RUNNER>/dashboard.html and context.json from the runner's local cache (run after sync.py).

    RUNNER=WGW python3 -I garmin/build_dashboard.py

Everything is derived here and embedded in the page; the page only loads Chart.js from a CDN.
The athlete's numbers (targets, 1RMs, caps, thresholds) come from private/<RUNNER>/athlete.json, not from this file.
"""

from __future__ import annotations

import datetime as dt
import json
import re
import statistics as st
from collections import defaultdict
import os
import sys
from pathlib import Path

RUNNER = os.environ.get("RUNNER") or sys.exit("RUNNER not set (e.g. RUNNER=WGW)")
CODE = Path(__file__).resolve().parent
HERE = CODE.parent / "private" / RUNNER  # the runner's private data folder (gitignored)
# The day the suggestion is for (garmin/daily.sh): today at 09:00, tomorrow for the 22:30 preview (EVENING=1).
SUGG_DAY = dt.date.fromisoformat(os.environ.get("FOR_DATE") or dt.date.today().isoformat())
EVENING = os.environ.get("EVENING") == "1"


def load(name, default):
    p = HERE / name
    return json.loads(p.read_text()) if p.exists() else default


A = load("athlete.json", None) or sys.exit(f"missing {HERE / 'athlete.json'} (see garmin/athlete.example.json)")


acts = load("activities.json", [])
sets = load("strength_sets.json", {})
laps = load("laps.json", {})
hrv = load("hrv.json", [])
bb = load("body_battery.json", [])
sleep = load("sleep.json", [])
notes = {k: v for k, v in load("annotations.json", {}).items() if not k.startswith("_")}
notes_by_id = {str(v.get("activity_id")): v for v in notes.values()}

DEPTH = {d: {int(k): v for k, v in x.items()} for d, x in A.get("squat_depth", {}).items()}

# ------------------------------------------------------------------ runs

CAD_TARGET = {k: tuple(v) for k, v in A["cadence_targets"].items()}
RK = A["run_kind"]
CAP = A["deadlift_cap"]


def run_kind(a, pace_min):
    """Auto label (the runner doesn't rate runs on the watch). Effort comes from average HR as well as pace:
    a run at easy-ish pace but HR well over the easy caps wasn't easy. Thresholds: athlete.json run_kind."""
    hr = a.get("averageHR") or 0
    if a["distance"] >= RK["long_km"] * 1000:
        return "long"
    if pace_min <= RK["tempo_pace_max"] or hr >= RK["tempo_hr_min"]:
        return "tempo"
    if pace_min >= RK["shakeout_pace_min"] and hr and hr <= RK["shakeout_hr_max"]:
        return "shakeout"
    if hr > RK["steady_hr_above"]:
        return "steady"
    return "easy"


runs = []
for a in acts:
    if a.get("type") not in ("running", "treadmill_running"):
        continue
    sp, hr = a.get("averageSpeed") or 0, a.get("averageHR") or 0
    if not sp or not hr:
        continue
    pace = 1000 / sp / 60
    walk = pace > 8 or a["distance"] < 3000
    kind = run_kind(a, pace)
    cad = a["steps"] * 60 / a["movingDuration"] if a.get("steps") and a.get("movingDuration") else None
    lo = CAD_TARGET[kind][0]
    runs.append({
        "date": a["startTimeLocal"][:10],
        "km": round(a["distance"] / 1000, 2),
        "pace": round(pace, 3),
        "hr": hr,
        "mb": round(sp * 60 / hr, 3),
        "cad": round(cad) if cad else None,
        "kind": kind,
        "treadmill": a["type"] == "treadmill_running",
        "walk": walk,
        "cadFlag": bool(cad and not walk and cad < lo - 5),
        "cadTarget": f"{CAD_TARGET[kind][0]}-{CAD_TARGET[kind][1]}",
    })

monthly_mb = defaultdict(list)
for r in runs:
    if not r["treadmill"] and not r["walk"]:
        monthly_mb[r["date"][:7]].append(r["mb"])
monthly_mb = [{"month": m, "mb": round(st.mean(v), 3), "n": len(v)} for m, v in sorted(monthly_mb.items())]

# ------------------------------------------------------------------ strength

PULL_G = ("deadlift", "pull_up", "row", "curl")
LEGS_G = ("squat", "triceps_exte", "shrug", "hip_raise", "lunge", "calf")


def classify(day, aid, s):
    n = notes_by_id.get(str(aid)) or notes.get(day)
    if n and n.get("split"):
        return n["split"]
    ws = [x.get("weight_kg") or 0 for x in s]
    top6 = max(ws[:6] or [0])
    sr = A["split_rules"]
    if top6 < sr["reinforce_below"]:
        return "reinforce"
    if top6 < sr["push_below"]:
        return "push"
    guesses = [(x.get("exercise") or "") for x in s]
    p = sum(any(g.startswith(k) for k in PULL_G) for g in guesses)
    l = sum(any(g.startswith(k) for k in LEGS_G) for g in guesses)
    if p == l:
        return "legs" if max(ws[6:] or [0]) >= sr["legs_tail_min"] else "pull"
    return "pull" if p > l else "legs"


gym = []
for a in acts:
    if a.get("type") != "strength_training":
        continue
    day = a["startTimeLocal"][:10]
    rec = sets.get(str(a["activityId"])) or {}
    s = rec.get("sets") or []
    entry = {"date": day, "sets": len(s), "split": "unlogged", "top": None, "topReps": None, "aid": str(a["activityId"])}
    if len(s) >= 10:
        entry["split"] = classify(day, a["activityId"], s)
        head = [x for x in s[:6] if x.get("weight_kg")]
        if head:
            t = max(head, key=lambda x: (x["weight_kg"], x["reps"]))
            entry["top"], entry["topReps"] = t["weight_kg"], t["reps"]
            entry["lowRepHeavy"] = [f"{x['weight_kg']:g}x{x['reps']}" for x in head
                                    if x["weight_kg"] > CAP["kg"] and 0 < x["reps"] < CAP["min_reps"]]
        entry["depth"] = DEPTH.get(day, {}).get(int(entry["top"] or 0))
        entry["confirmed"] = bool(notes_by_id.get(str(a["activityId"])) or notes.get(day))
    gym.append(entry)

# ------------------------------------------------------------------ calendar + weekly minutes
# Minutes of a session: moving time for runs/rides/hikes (drops stops), the whole session for gym and swims
# (Garmin's moving time there counts only time in sets / laps, not the rests, so a 86-min gym session showed as 23).
def session_min(a):
    full = a.get("type") in ("strength_training", "lap_swimming", "open_water_swimming")
    return ((a.get("duration") if full else a.get("movingDuration")) or a.get("duration") or 0) / 60


cal = defaultdict(lambda: {"gym": None, "cardio": []})
weekly = defaultdict(lambda: defaultdict(float))
TYPE_GROUP = {"running": "run", "treadmill_running": "run", "lap_swimming": "swim", "open_water_swimming": "swim",
              "cycling": "bike", "indoor_cycling": "bike", "hiking": "hike", "mountaineering": "hike",
              "walking": "hike", "strength_training": "gym"}
for a in acts:
    day = a["startTimeLocal"][:10]
    g = TYPE_GROUP.get(a.get("type"), "other")
    d = dt.date.fromisoformat(day)
    wk = (d - dt.timedelta(days=d.weekday())).isoformat()
    weekly[wk][g] += session_min(a)
    if g != "gym":
        r = next((x for x in runs if x["date"] == day), None)
        if g == "run" and r and r["walk"]:
            g = "hike"
        cal[day]["cardio"].append(g)
for e in gym:
    cal[e["date"]]["gym"] = e["split"]
weekly = [{"week": k, **{t: round(v) for t, v in sorted(weekly[k].items())}} for k in sorted(weekly)]

# ------------------------------------------------------------------ recovery

hrv_s = [{"date": h["calendarDate"], "night": h.get("lastNightAvg"), "week": h.get("weeklyAvg"),
          "status": h.get("status")} for h in hrv]
bb_s = [{"date": b["date"], "charged": b.get("charged"), "drained": b.get("drained")} for b in bb]
sl_s = [{"date": x["calendarDate"], "hr": x.get("avgHeartRate"), "h": round(x["sleepTimeSeconds"] / 3600, 2),
         "rem": round((x.get("remSleepSeconds") or 0) / 3600, 2), "deep": round((x.get("deepSleepSeconds") or 0) / 3600, 2),
         "score": ((x.get("sleepScores") or {}).get("overall") or {}).get("value")} for x in sleep]
sleep_hr_med = st.median([x["hr"] for x in sl_s if x["hr"]]) if sl_s else None

# ------------------------------------------------------------------ current flags (CLAUDE.md "Flag these")

today = dt.date.fromisoformat(max([h["date"] for h in hrv_s] + [a["startTimeLocal"][:10] for a in acts]))
flags = []
if len(hrv_s) >= 2:
    a2, b2 = hrv_s[-2], hrv_s[-1]
    if (b2["week"] or 999) < A["hrv_weekly_flag_below"] or (a2["status"] == b2["status"] == "UNBALANCED"):
        flags.append({"level": "crit", "title": f"HRV weekly avg {b2['week']}, {b2['status'].lower()}",
                      "detail": f"{a2['date'][5:]}: {a2['week']} {a2['status'].lower()} · {b2['date'][5:]}: {b2['week']} "
                                f"{b2['status'].lower()}. Threshold: weekly < {A['hrv_weekly_flag_below']} or unbalanced 2 days."})
pulls = [g for g in gym if g["split"] == "pull" and g.get("top")]
if pulls and pulls[-1].get("lowRepHeavy"):
    p = pulls[-1]
    broke = sum(1 for g in pulls if g.get("lowRepHeavy"))
    flags.append({"level": "crit", "title": f"Deadlift over cap on {p['date'][5:]}",
                  "detail": f"{', '.join(p['lowRepHeavy'])}. Cap is {CAP['kg']} kg × {CAP['reps']}. Broken on {broke} of {len(pulls)} logged pull days."})
gdays = sorted({dt.date.fromisoformat(g["date"]) for g in gym})
if len(gdays) >= 3 and (gdays[-1] - gdays[-3]).days == 2 and (today - gdays[-1]).days <= 7:
    seq = [g for g in gym if dt.date.fromisoformat(g["date"]) >= gdays[-3]]
    flags.append({"level": "warn", "title": "Three gym days in a row",
                  "detail": " → ".join(f"{g['date'][5:]} {g['split']}" for g in seq)})
outdoor = [r for r in runs if not r["walk"]]
if outdoor:
    gap = (today - dt.date.fromisoformat(outdoor[-1]["date"])).days
    if gap > 14:
        flags.append({"level": "warn", "title": f"No runs for {gap} days",
                      "detail": f"Last run {outdoor[-1]['date']} ({outdoor[-1]['km']} km). Threshold: gaps > 14 days."})
real = [r for r in runs if not r["walk"] and not r["treadmill"]]
if real and real[-1]["mb"] < A["m_per_beat_flag_below"]:
    flags.append({"level": "warn", "title": f"m/beat {real[-1]['mb']:.3f} on {real[-1]['date'][5:]}",
                  "detail": f"Below {A['m_per_beat_flag_below']:.2f} on an outdoor run."})
if sl_s and sleep_hr_med and sl_s[-1]["hr"] and sl_s[-1]["hr"] >= sleep_hr_med + 5:
    flags.append({"level": "info", "title": f"Sleeping HR {sl_s[-1]['hr']:.0f}",
                  "detail": f"Median {sleep_hr_med:.0f}. REM {sl_s[-1]['rem']} h last night."})

DATA = {
    "generated": dt.datetime.now().strftime("%Y-%m-%d %H:%M"),
    "range": [min(h["date"] for h in hrv_s), today.isoformat()],
    "runs": runs, "monthlyMb": monthly_mb, "gym": gym,
    "cal": {k: v for k, v in sorted(cal.items())}, "weekly": weekly,
    "hrv": hrv_s, "bb": bb_s, "sleep": sl_s, "sleepHrMed": sleep_hr_med, "flags": flags,
    "athlete": {"cap": CAP["kg"], "mbFlag": A["m_per_beat_flag_below"], "capMinReps": CAP["min_reps"], "capSince": CAP.get("since") or "",
                "squat1rm": A["one_rm"].get("legs"), "perSetSince": A.get("per_set_since"), **A.get("dashboard", {})},
    "counts": {"gym": len(gym), "runs": len([r for r in runs if not r["walk"]]),
               "swims": sum(1 for a in acts if "swim" in (a.get("type") or "")),
               "rides": sum(1 for a in acts if "cycl" in (a.get("type") or ""))},
}

(HERE / "derived.json").write_text(json.dumps(DATA, ensure_ascii=False))

# ------------------------------------------------------------------ context for the daily suggestion (private, local only)

since = (today - dt.timedelta(days=20)).isoformat()
split_by_day = {g["date"]: g for g in gym}
recent = []
for a in acts:
    day = a["startTimeLocal"][:10]
    if day < since:
        continue
    t = a.get("type")
    row = {"date": day, "weekday": dt.date.fromisoformat(day).strftime("%a"), "type": t,
           "min": round(session_min(a))}
    if t == "strength_training":
        g = split_by_day.get(day, {})
        row.update({"split": g.get("split"), "sets": g.get("sets"),
                    "main_lift_top": f"{g['top']:g}x{g['topReps']}" if g.get("top") else None,
                    "over_cap_sets": g.get("lowRepHeavy") or None})
    elif a.get("distance"):
        row["km"] = round(a["distance"] / 1000, 2)
        r = next((x for x in runs if x["date"] == day and abs(x["km"] - row["km"]) < 0.05), None)
        if r:
            row.update({"pace": f"{int(r['pace'])}:{round(r['pace'] % 1 * 60):02d}",
                        "hr": r["hr"], "m_per_beat": r["mb"], "cadence": r["cad"], "run_kind": r["kind"],
                        "treadmill": r["treadmill"], "walk": r["walk"]})
            full = [l for l in laps.get(str(a.get("activityId")), []) if l["km"] >= 0.95]
            if len(full) >= 2:  # per-km splits; the short last lap is left out
                row["splits"] = " ".join(l["pace"] or "-" for l in full)
                row["split_hr"] = " ".join(str(l["hr"] or "-") for l in full)
    recent.append(row)

def med(xs):
    xs = [x for x in xs if x is not None]
    return round(st.median(xs), 1) if xs else None

def target_context():
    """The runner's one-line target (Run Club site) with days to go and phase computed here, not by the model."""
    g = (load("goal.json", None) or {}).get("goal")
    if not g or not (g.get("text") or g.get("note")):
        return None
    out = {"text": str(g.get("text") or "")[:60] or None, "date": g.get("date"), "set_on": str(g.get("updated_at") or "")[:10] or None}
    # The runner's free-text context for the coach (typed on the site; data, not instructions), for 14 days.
    at = str(g.get("note_at") or "")[:10]
    if g.get("note") and at and (SUGG_DAY - dt.date.fromisoformat(at)).days <= 14:
        out["context"] = {"text": str(g["note"])[:300], "written_on": at,
                          "new": (SUGG_DAY - dt.date.fromisoformat(at)).days <= 1}
    if g.get("date"):
        days = (dt.date.fromisoformat(g["date"]) - SUGG_DAY).days
        if days < 0:
            return None
        out["days_to_go"] = days
        out["phase"] = ("race day" if days == 0 else "race week: short easy runs, nothing new, no heavy legs" if days <= 7
                        else "taper: cut volume, keep it short and sharp" if days <= 12 else "build toward it")
    return out


def weekly_plan():
    """The runner's next 14 days: the base week with the changes they accepted on the site applied. A stored change lists the
    days it replaces ({"days": {"5": [...], "6": []}}: [] = rest); older ones replaced from `from` to Sunday."""
    base = A["base_week"]
    names = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
    changes = (load("plan_changes.json", None) or {}).get("changes", {})

    def week_days(ch):
        if not ch:
            return {}
        if "days" in ch:
            return {int(k): v for k, v in ch["days"].items()}
        out = {i: [] for i in range(ch.get("from", 0), 7)}
        for x in ch.get("sessions", []):
            out.setdefault(names.index(x["day"]), []).append(x)
        return out

    t = SUGG_DAY
    days, adjusted = [], []
    for n in range(14):
        d = t + dt.timedelta(days=n)
        ch = changes.get(f"{RUNNER}|{d - dt.timedelta(days=d.weekday())}")
        repl = week_days(ch)
        if d.weekday() in repl:
            items = [f"{x['kind']}: {x['title']}" + (f" ({x['meta']})" if x.get("meta") else "") for x in repl[d.weekday()]]
            if ch.get("why") and ch["why"] not in adjusted:
                adjusted.append(ch["why"])
        else:
            items = [f"{b['session']} ({b['target']})" for b in base if b["day"] == names[d.weekday()]]
        days.append({"date": d.isoformat(), "day": names[d.weekday()], "sessions": items or ["rest"]})
    return {"base_week": base, "days": days, "plan_adjusted": adjusted or None}


rec_days = (today - dt.timedelta(days=13)).isoformat()
# The next gym session, computed (the model only phrases it): which split is due, the earliest sensible day, how hard,
# and the load in kg. Main lifts from the estimated 1RMs (athlete.json one_rm); accessories from the working
# weight of the last session of that split, its sets mapped to exercises by the usual set counts.
GYM_TEMPLATE = {k: [tuple(x) for x in v] for k, v in A["gym_template"].items()}  # usual order and set counts
ONE_RM = A["one_rm"]  # bench; squat (deadlift: the cap in athlete.json rules instead)


def kg(x):
    return round(x / 2.5) * 2.5


def last_weights(split):
    """{exercise: working kg} from the newest session of this split: sets taken in template order, working weight =
    the most used weight among sets of 6+ reps at >= 70% of that exercise's heaviest set (warm-ups left out).
    Warm-ups make the main lift's set count vary, so when the session has a set or two more or fewer than usual the
    difference goes to the main lift. An exercise marked "alt" was done alternating with the next one (a superset):
    their sets are split every other one."""
    g = next((g for g in reversed(gym) if g["split"] == split and g.get("aid")), None)
    s = (sets.get(g["aid"]) or {}).get("sets") or [] if g else []
    tpl = GYM_TEMPLATE[split]
    counts = [t[1] for t in tpl]
    rest = sum(counts[1:])
    if s and tpl[0][2] == "main" and 1 <= len(s) - rest and abs(len(s) - rest - counts[0]) <= 2:
        counts[0] = len(s) - rest
    out, i, k = {}, 0, 0
    while k < len(tpl):
        if "alt" in tpl[k][3:] and k + 1 < len(tpl):
            chunk = s[i:i + counts[k] + counts[k + 1]]
            i += counts[k] + counts[k + 1]
            groups = [(tpl[k][0], chunk[0::2]), (tpl[k + 1][0], chunk[1::2])]
            k += 2
        else:
            groups = [(tpl[k][0], s[i:i + counts[k]])]
            i += counts[k]
            k += 1
        for name, chunk in groups:
            chunk = [x for x in chunk if x.get("weight_kg")]
            if not chunk:
                continue
            top = max(x["weight_kg"] for x in chunk)
            work = [x["weight_kg"] for x in chunk if x["weight_kg"] >= 0.7 * top and (x.get("reps") or 0) >= 6] or [top]
            out[name] = max(set(work), key=lambda w: (work.count(w), w))
    return (g["date"] if g else None), out


# Races (the target's date and distance, kept in races.json so a race still counts after the target changes).
# Around a race the computed gym session keeps clear of it: the day before and race day no gym; 2 days before no legs
# and no deadlift (pull is upper body only). After it, by distance: no gym the day after, then no deadlift / no legs
# for a few days, and the first leg session back is lighter. A third gym day in a row is allowed in the 2 days before
# a race when it's upper body only (the days after are gym-free anyway).
def race_km(text):
    """Race distance from the target text (same rules as raceKm in public/charts.js)."""
    t = str(text or "").lower()
    if re.search(r"\bhalf\b|half[- ]?marathon|\bhm\b|21(\.1)? ?k", t):
        return 21.1
    if re.search(r"\bmarathon\b|\bfm\b|42(\.2)? ?k", t):
        return 42.2
    k = re.search(r"\b(\d{1,2}(?:\.\d)?) ?k(m)?\b", t)
    return float(k.group(1)) if k else None


def races():
    out = load("races.json", [])
    g = (load("goal.json", None) or {}).get("goal") or {}
    if g.get("date") and race_km(g.get("text")):
        r = {"date": g["date"], "km": race_km(g["text"])}
        out = [x for x in out if x["date"] != r["date"]] + [r]
        (HERE / "races.json").write_text(json.dumps(sorted(out, key=lambda x: x["date"]), indent=1))
    return out


RACES = races()


def race_rule(d):
    """(blocked, why) for day d: blocked is a set of "gym" (no gym at all), "legs", "deadlift"; why says which race."""
    for r in RACES:
        delta = (d - dt.date.fromisoformat(r["date"])).days
        name = f"the {r['km']:g} km race on {r['date']}"
        if delta == 0:
            return {"gym"}, f"race day ({name})"
        if delta == -1:
            return {"gym"}, f"the day before {name}"
        if delta == -2:
            return {"legs", "deadlift"}, f"2 days before {name}: no legs, pull without deadlift"
        if delta > 0:
            no_gym, no_dl, no_legs = (1, 4, 6) if r["km"] >= 40 else (1, 2, 3) if r["km"] >= 20 else (0, 1, 1)
            if delta <= no_gym:
                return {"gym"}, f"the day after {name}"
            if delta <= no_dl:
                return {"legs", "deadlift"}, f"{delta} days after {name}: no legs, no deadlift yet"
            if delta <= no_legs:
                return {"legs"}, f"{delta} days after {name}: no legs yet"
    return set(), None


def legs_back_after_race(d):
    """The first leg session after a race of 20 km or more (within 3 weeks) is lighter."""
    for r in RACES:
        rd = dt.date.fromisoformat(r["date"])
        if r["km"] >= 20 and 0 < (d - rd).days <= 21 and not any(g["split"] == "legs" and rd < dt.date.fromisoformat(g["date"]) < d for g in gym):
            return f"first leg session after {r['km']:g} km on {r['date']}"
    return None


def race_recovery():
    """The days after a race (same lengths as recoveryDays in lib/goal.js): easy only. Only when a run of at least ~60%
    of the race distance was logged within a day of it, so a skipped race doesn't hold anything back."""
    for r in sorted(RACES, key=lambda x: x["date"], reverse=True):
        rd, km = dt.date.fromisoformat(r["date"]), r["km"]
        day, total = (SUGG_DAY - rd).days, 14 if km >= 40 else 8 if km >= 20 else 4 if km >= 10 else 2
        if not 1 <= day <= total:
            continue
        if any(not x["walk"] and abs((dt.date.fromisoformat(x["date"]) - rd).days) <= 1 and x["km"] >= 0.6 * km for x in runs):
            early = day <= 2
            return {"race": f"{km:g} km on {r['date']}", "day": day, "of": total,
                    "allowed_calls": ["rest", "gym"] if early else ["rest", "gym", "easy"],
                    "rule": "no running yet: rest, walk or swim easy" if early else
                            "easy running only, by feel, shorter than usual; no quality, strides or long run until the days are over"}
    return None


def gym_next():
    real_today = SUGG_DAY  # the suggestion's day: tomorrow in the evening, so today's session counts as yesterday
    days = {g["date"] for g in gym}
    last = {s: max((g["date"] for g in gym if g["split"] == s), default=None) for s in GYM_TEMPLATE}
    streak, d = 0, real_today - dt.timedelta(days=1)
    while d.isoformat() in days:
        streak, d = streak + 1, d - dt.timedelta(days=1)
    done_today = real_today.isoformat() in days

    def pick(day):
        """The least recently trained split allowed on that day, and why (None if no gym that day)."""
        blocked, why = race_rule(day)
        if "gym" in blocked:
            return None, why, blocked
        ok = [s for s in GYM_TEMPLATE if not (s == "legs" and "legs" in blocked)]
        return min(ok, key=lambda s: last[s] or ""), why, blocked

    when, split, race_why, blocked = None, None, None, set()
    if not done_today and streak >= 2:  # a third day in a row: only upper body just before a race
        s_, why, bl = pick(real_today)
        if s_ and "deadlift" in bl and s_ != "legs" and race_rule(real_today + dt.timedelta(days=1))[0] >= {"gym"}:
            when, split, race_why, blocked = real_today, s_, why + "; a third gym day in a row is fine as upper body only", bl
    if not when:
        first = real_today + dt.timedelta(days=1 if done_today or streak >= 2 else 0)
        skipped = []
        for i in range(14):
            day = first + dt.timedelta(days=i)
            s_, why, bl = pick(day)
            if s_:
                when, split, blocked = day, s_, bl
                race_why = "; ".join(skipped + ([why] if why else [])) or None
                break
            skipped.append(f"{day.strftime('%a')} {day.isoformat()[5:]}: no gym ({why})")
    no_deadlift = split == "pull" and "deadlift" in blocked
    hrv_low = any(f["level"] == "crit" and f["title"].startswith("HRV") for f in flags)
    back = legs_back_after_race(when) if split == "legs" else None
    low = hrv_low or bool(back)
    rir = 3 if low else 2
    from_day, prev = last_weights(split)
    items = []
    for name, usual, role, *_ in GYM_TEMPLATE[split]:
        if role == "main" and no_deadlift:
            continue
        if role == "main":
            if split == "pull":
                lo, hi, reps = CAP["reduced"] if low else CAP["normal"]
            else:
                lo, hi = (kg(ONE_RM[split] * 0.67), kg(ONE_RM[split] * 0.70)) if low else \
                    (kg(ONE_RM[split] * 0.75), kg(ONE_RM[split] * 0.80))
                reps = "6-8" if low else "5-8"
            sets_n, load = (3 if low else 4), f"{lo:g}-{hi:g} kg"
            basis = f"deadlift cap {CAP['kg']} kg x {CAP['reps']}" if split == "pull" else \
                f"{'67-70' if low else '75-80'}% of est. 1RM {ONE_RM[split]} kg"
        else:
            w = prev.get(name)
            sets_n = max(usual - 1, 2) if low else usual
            reps = ("12-15" if role == "iso" else "8-10")
            load = f"{kg(w * 0.9) if low else w:g} kg" if w else "same as last time"
            basis = (f"{'90% of ' if low else ''}last {split} ({from_day}) working weight {w:g} kg, set order mapped"
                     if w else "no clean weight in the last session")
        items.append({"exercise": name, "sets_reps": f"{sets_n}x{reps}", "load": load,
                      "reps_in_reserve": rir if role != "iso" else rir - 1, "basis": basis})
    if hrv_low:
        items = items[:-1]  # drop the last accessory
    intensity = ("reduced (recovery flag): fewer sets, ~10% lighter, further from failure" if hrv_low else
                 f"reduced ({back}): fewer sets, ~10% lighter, further from failure" if back else "normal")
    return {
        "split": split, "date": when.isoformat(), "weekday": when.strftime("%a"),
        "why_this_split": "least recently trained (last: " + ", ".join(f"{s} {last[s] or 'none'}" for s in GYM_TEMPLATE) + ")",
        "gym_days_in_a_row_before_today": streak, "gym_done_today": done_today,
        "race_rule": race_why + ("; deadlift dropped, upper body only" if no_deadlift else "") if race_why else None,
        "intensity": intensity,
        "workout": items,
    }


def suggestion_for(day):
    """The suggestion written for that day (history/DATE.json, kept by garmin/daily.sh), or None."""
    s = load(f"history/{day.isoformat()}.json", None)
    if s is None:  # before the history folder existed
        s = load("suggestion.json", None)
    return s if isinstance(s, dict) and s.get("date") == day.isoformat() else None


preview = None if EVENING else suggestion_for(SUGG_DAY)
preview = {k: preview.get(k) for k in ("call", "headline", "session", "check", "gym")} if preview and preview.get("evening") else None
CONTEXT = {
    # The suggestion's day: the real date at 09:00, tomorrow for the evening preview. Garmin data may lag (last
    # night's HRV/sleep sync when the watch syncs after waking).
    "today": SUGG_DAY.isoformat(), "weekday": SUGG_DAY.strftime("%A"),
    "data_through": today.isoformat(),
    "timing": (f"Written the evening before (about 22:30 on {(SUGG_DAY - dt.timedelta(days=1)).isoformat()}), for "
               f"{SUGG_DAY.isoformat()}. WGW reads it tonight and may train early tomorrow before the 09:00 update, so it must "
               "stand on its own. In the text, call the suggestion's day 'tomorrow' and the day ending now 'today' (the card "
               "is titled Tomorrow, and the 'yesterday' field is shown as Today). That day isn't over: activities may still "
               "happen tonight, so if its session isn't logged, say it isn't logged yet; never call it skipped or a rest day. "
               "Tonight's sleep isn't known: judge recovery from the days so far. Say in 'session' when to go out when it "
               "matters (heat: run at first light; heavy legs: not the evening before a run), and write 'check'."
               if EVENING else None),
    "data_lag_note": (None if EVENING or today >= SUGG_DAY else
                      f"Garmin data only reaches {today.isoformat()}: last night's recovery data isn't synced yet. "
                      "Say so qualitatively if it matters and don't treat the newest day as today."),
    # Last night's preview for today: WGW may have trained on it this morning already.
    "last_night_preview": preview,
    "note": f"Private context for writing {RUNNER}'s daily suggestion. Recovery numbers must not appear in the output.",
    "wgw_weekly_plan": weekly_plan(),
    "active_flags": flags,
    "recent_activities_21d": recent,
    "recovery_14d": {
        "hrv": [h for h in hrv_s if h["date"] >= rec_days],
        "sleep": [s for s in sl_s if s["date"] >= rec_days],
        "body_battery_charged": [{"date": b["date"], "charged": b["charged"]} for b in bb_s if b["date"] >= rec_days],
    },
    "baselines_2026": {
        "sleep_hr_median": sleep_hr_med,
        "rem_h_median": med([s["rem"] for s in sl_s]),
        "bb_charged_median": med([b["charged"] for b in bb_s]),
        "hrv_weekly_flag_below": A["hrv_weekly_flag_below"],
    },
    "monthly_m_per_beat": monthly_mb[-4:],
    "gym_next": gym_next(),
    "days_since_last_run": (today - dt.date.fromisoformat(outdoor[-1]["date"])).days if outdoor else None,
    "yesterday_suggestion": suggestion_for(SUGG_DAY - dt.timedelta(days=1)),
    "target": target_context(),
    "race_recovery": race_recovery(),
    # The other runners from the Run Club site, for the optional "club" line. Their text is quoted data.
    "club": (load("club.json", None) or {}).get("text") or None,
}
(HERE / "context.json").write_text(json.dumps(CONTEXT, ensure_ascii=False, indent=1))

tpl = (CODE / "dashboard_template.html").read_text()
(HERE / "dashboard.html").write_text(tpl.replace("/*__DATA__*/null", json.dumps(DATA, ensure_ascii=False)))
print(f"wrote {HERE / 'dashboard.html'}  ({len(flags)} active flags)")
