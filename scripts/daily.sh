#!/usr/bin/env bash
# Run Club daily job (LaunchAgent local.run-club-daily, 09:00, and on wake if the Mac was asleep):
#   1. garmin/daily.sh RUNNER for each private/<RUNNER>/athlete.json (today WGW): Garmin sync + suggestion ->
#      public/<runner>.json. Their data stays in private/ (gitignored).
#   2. scripts/peer_suggest.py: Claude writes TJH's and SJH's suggestions into D1.
#   3. wrangler pages deploy (so the new public/<runner>.json goes live).
#   scripts/daily.sh              full run
#   scripts/daily.sh --no-deploy  no D1 writes, no deploy (dry run)
#   scripts/daily.sh --evening    22:30 (LaunchAgent local.run-club-evening): the same for TOMORROW, so a morning
#                                 session has its suggestion the night before. The 09:00 run replaces it (WGW always,
#                                 with last night's sleep; TJH/SJH only when they logged something since).
# Secrets come from ~/.zsh_secrets (launchd doesn't load shell rc files): only the lines needed are read.
set -uo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
# claude finds its login via USER; launchd sets it, but a bare environment may not.
export USER="${USER:-$(id -un)}" LOGNAME="${LOGNAME:-$(id -un)}"
export PATH="$HOME/.local/bin:$HOME/.local/share/fnm/aliases/default/bin:/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin"
DEPLOY=1 EVENING=()
for a in "$@"; do
  case "$a" in --no-deploy) DEPLOY=0 ;; --evening) EVENING=(--evening) ;; esac
done

log() { echo "[$(date '+%F %T')] $*"; }
fail() { log "FAILED: $*"; exit 1; }

if [[ -f "$HOME/.zsh_secrets" ]]; then
  [[ -z "${CLOUDFLARE_API_TOKEN:-}" ]] && eval "$(grep -E '^export CLOUDFLARE_(API_TOKEN|ACCOUNT_ID)=' "$HOME/.zsh_secrets")"
  [[ -z "${RUNCLUB_PASSCODE:-}" ]] && eval "$(grep -E '^export RUNCLUB_PASSCODE=' "$HOME/.zsh_secrets")"
fi

# launchd runs a missed job on wake: an evening run that starts in the morning would write the day after's preview.
if (( ${#EVENING[@]} )) && (( 10#$(date +%H) < 18 )); then
  log "evening run started at $(date +%H:%M) (Mac was asleep): skipped"; exit 0
fi
(( ${#EVENING[@]} )) && log "evening: writing tomorrow's suggestions"

for cfg in "$ROOT"/private/*/athlete.json; do
  [[ -f "$cfg" ]] || continue
  R="$(basename "$(dirname "$cfg")")"
  log "Garmin: $R"
  /bin/bash "$ROOT/garmin/daily.sh" "$R" ${EVENING[@]+"${EVENING[@]}"} || log "Garmin step for $R failed; deploying the rest anyway"
done

log "TJH/SJH suggestions"
PEER_SQL="$(mktemp).sql"
if python3 -I "$ROOT/scripts/peer_suggest.py" "$PEER_SQL" ${EVENING[@]+"${EVENING[@]}"}; then
  if (( DEPLOY )); then
    (cd "$ROOT" && npx --yes wrangler d1 execute run-club --remote --file="$PEER_SQL" 2>&1 | grep -E "Executed|ERROR") \
      || log "storing TJH/SJH suggestions failed"
  else
    log "dry run: not storing $(grep -c INSERT "$PEER_SQL") suggestion(s)"
  fi
else
  log "no TJH/SJH suggestions written (or kept)"
fi
rm -f "$PEER_SQL"

if (( DEPLOY )); then
  log "deploy"
  (cd "$ROOT" && npx --yes wrangler pages deploy --branch main --commit-dirty=true 2>&1 | tail -3) || fail "deploy"
fi
log "done"
