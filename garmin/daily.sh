#!/usr/bin/env bash
# One Garmin runner's daily step, called by scripts/daily.sh for each private/<RUNNER>/ that has an athlete.json:
#   garmin/daily.sh WGW              09:00: today's suggestion (with last night's sleep)
#   garmin/daily.sh WGW --evening    22:30: tomorrow's, written the night before (FOR_DATE / EVENING for the scripts)
# Garmin sync -> rebuild dashboard/context -> Claude writes today's suggestion -> build_public.py writes
# public/<runner>.json (calendar, weekly minutes/km/count, qualitative suggestion only) -> push_runs.py
# (runs' date, km, time, avg/max HR to the site's /api/wgwruns, behind the passcode; WGW only). No deploy here.
# Health data stays in private/<RUNNER>/ (gitignored); nothing leaves it except public/<runner>.json and the run list.
set -uo pipefail

RUNNER="${1:?usage: garmin/daily.sh RUNNER [--evening]}"
if [[ "${2:-}" == "--evening" ]]; then
  export EVENING=1 FOR_DATE="$(date -v+1d +%F)"
else
  export EVENING=0 FOR_DATE="$(date +%F)"
fi
CODE="$(cd "$(dirname "$0")" && pwd)"          # .../run_club/garmin
DATA="$(dirname "$CODE")/private/$RUNNER"
export RUNNER
# claude finds its login via USER; launchd sets it, but a bare environment may not.
export USER="${USER:-$(id -un)}" LOGNAME="${LOGNAME:-$(id -un)}"
export PATH="$HOME/.local/bin:$HOME/.local/share/fnm/aliases/default/bin:/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin"
SITE="https://run-club-b9w.pages.dev"

log() { echo "[$(date '+%F %T')] $RUNNER: $*"; }
fail() { log "FAILED: $*"; exit 1; }
[[ -f "$DATA/athlete.json" ]] || fail "no $DATA/athlete.json (see garmin/athlete.example.json)"

# Garmin key: GARMIN_API_KEY_<RUNNER> if set (one per runner), else GARMIN_API_KEY. Only those lines are read.
KEYVAR="GARMIN_API_KEY_$RUNNER"
if [[ -z "${!KEYVAR:-}" && -z "${GARMIN_API_KEY:-}" && -f "$HOME/.zsh_secrets" ]]; then
  eval "$(grep -E "^export (GARMIN_API_KEY|$KEYVAR)=" "$HOME/.zsh_secrets")"
fi
export GARMIN_API_KEY="${!KEYVAR:-${GARMIN_API_KEY:-}}"
[[ -n "$GARMIN_API_KEY" ]] || fail "GARMIN_API_KEY not set"

log "sync"
# Keep stderr in the log so a failed sync says why; retry once (the API sometimes times out).
sync() { (cd "$CODE/client" && uv run python ../sync.py 2>&1 | tail -3); }
sync || { log "sync failed, retrying in 60 s"; sleep 60; sync; } || fail "garmin sync"

[[ -z "${RUNCLUB_PASSCODE:-}" && -f "$HOME/.zsh_secrets" ]] && eval "$(grep -E '^export RUNCLUB_PASSCODE=' "$HOME/.zsh_secrets")"
fetch() {  # fetch URL FILE: a stale/missing file just means that part of the context is absent
  curl -fsS --max-time 20 -H "x-passcode: ${RUNCLUB_PASSCODE:-}" -H "user-agent: run-club-daily" "$1" > "$2.tmp" \
    && mv "$2.tmp" "$2" || { rm -f "$2.tmp"; log "not fetched: $(basename "$2")"; }
}
# The runner's one-line target from the site (not health data).
fetch "$SITE/api/goal?person=$RUNNER" "$DATA/goal.json"
# Plan changes the runner accepted on the site (this and next week), so the context shows the plan as it now stands.
MON="$(python3 -I -c 'import datetime as d; t=d.date.today(); print(t-d.timedelta(days=t.weekday()))')"
NEXT="$(python3 -I -c 'import datetime as d; t=d.date.today(); print(t-d.timedelta(days=t.weekday())+d.timedelta(days=14))')"
fetch "$SITE/api/plan?from=$MON&to=$NEXT" "$DATA/plan_changes.json"
# The other runners' recent sessions for the "club" line (their data from the site; nothing private goes back).
fetch "$SITE/api/club?person=$RUNNER&today=$FOR_DATE" "$DATA/club.json"

log "build"
python3 -I "$CODE/build_dashboard.py" || fail "build_dashboard"

log "suggestion"
# No tools, no MCP, run from an empty folder so no CLAUDE.md (the repo's included) is loaded: Claude sees only the
# prompt + this runner's athlete notes (private/<RUNNER>/CLAUDE.md) and the context on stdin, and answers with JSON.
# --tools "" alone leaves the account's connectors (Gmail, Drive, ...); an empty --strict-mcp-config removes them.
# No hooks either: the room hooks reach 10.88.76.207, and under launchd macOS then asks "Allow claude to find
# devices on local networks?" for every new claude build.
OUT="$(mktemp)"; EMPTY="$(mktemp -d)"
echo '{"mcpServers": {}}' > "$EMPTY/no-mcp.json"
PROMPT="$(cat "$CODE/suggest_prompt.md")"
[[ -f "$DATA/CLAUDE.md" ]] && PROMPT="$PROMPT

# Athlete notes ($RUNNER)

$(cat "$DATA/CLAUDE.md")"
(cd "$EMPTY" && claude -p "$PROMPT" \
   --tools "" --strict-mcp-config --mcp-config "$EMPTY/no-mcp.json" \
   --settings '{"disableAllHooks": true}' \
   --no-session-persistence --output-format json < "$DATA/context.json" > "$OUT" 2>>"$DATA/.claude_err.log")
rm -rf "$EMPTY"
if python3 -I -c '
import json, os, re, sys
outer = json.load(open(sys.argv[1]))
text = outer.get("result", "") if isinstance(outer, dict) else ""
s = json.loads(re.search(r"\{.*\}", text, re.S).group(0))
s["date"] = os.environ["FOR_DATE"]
if os.environ.get("EVENING") == "1":
    s["evening"] = True
else:
    s.pop("evening", None); s.pop("check", None)  # the morning check is for the preview only
json.dump(s, open(sys.argv[2], "w"), ensure_ascii=False, indent=1)
print("  " + str(s.get("call")) + ": " + str(s.get("headline")))
' "$OUT" "$DATA/suggestion.json"
then :; else log "suggestion: Claude output unusable, publishing without it"; fi
rm -f "$OUT"
python3 -I "$CODE/zh_translate.py" || log "suggestion: no Chinese copy today"
# Keep each day's suggestion (history/DATE.json, the newest version for that day): the 09:00 run reads last night's
# preview, and the next suggestion compares yesterday against it.
python3 -I -c '
import json, os, pathlib, sys
d = pathlib.Path(sys.argv[1]); s = json.loads((d / "suggestion.json").read_text())
if s.get("date") == os.environ["FOR_DATE"]:
    (d / "history").mkdir(exist_ok=True)
    (d / "history" / (s["date"] + ".json")).write_text(json.dumps(s, ensure_ascii=False, indent=1))
' "$DATA" || log "suggestion: not archived"

log "publish"
python3 -I "$CODE/build_public.py" || fail "build_public"
if [[ "$RUNNER" == "WGW" ]]; then  # the site's runs table/endpoint exists for WGW only
  python3 -I "$CODE/push_runs.py" || log "runs: not pushed"
fi
