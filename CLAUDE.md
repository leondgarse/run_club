# Run Club

Weekly running plans for three runners (TJH, WGW, SJH) with logging, a shared dashboard and a daily
suggestion per runner. Cloudflare Pages + Functions + D1. See README.md for layout, deploy and the daily job.

## Who's who
- The person working in this repo is **WGW**: "my run / my data / my gym" means WGW (TJH and SJH are other people,
  their data is in D1). WGW's data is not in D1: it's the Garmin cache in `private/WGW/` (gitignored); its own
  CLAUDE.md there (athlete notes) says how to sync and read it. Read it there, answer in the terminal, and never put
  it in a tracked file.

## Rules
- **This repo is public.** Never commit runners' data: seed SQL stays in `seed/`, Garmin caches/notes/athlete
  config in `private/<RUNNER>/` (both gitignored, guarded by `scripts/githooks/pre-commit`), `public/wgw.json` is
  generated (gitignored), `.dev.vars` and `garmin/client/.env` hold secrets. No health data, athletes' numbers
  (1RMs, caps, thresholds: they go in `private/<RUNNER>/athlete.json`), names beyond the initials, or personal paths
  or host names in tracked files.
- WGW's Garmin health data (HRV, sleep, body battery, weights) stays in `private/WGW/`, never in git or on the site.
  Only `public/wgw.json` (calendar, weekly minutes, a qualitative suggestion) leaves it, written by
  `garmin/build_public.py` (README "Contract" lists exactly what leaves `private/`).
  Exception WGW chose: the suggestion's gym block shows the *prescribed* kg for the next session (computed in
  `garmin/build_dashboard.py`); weights lifted in past sessions still never appear.
  Second exception WGW chose: each run's date, km, moving time and avg/max HR go to D1 (`wgw_runs`, POSTed by
  `garmin/push_runs.py` to `/api/wgwruns`, behind the passcode, never in `wgw.json`) for the Pace vs heart rate chart; `wgw.json`'s
  weekly totals also carry km run and activity count.
- Club: each runner's prompt may include the other runners' recent sessions (`lib/club.js`, quoted as data) for one
  optional "club" line; the advice itself stays this runner's. WGW appears to others only via public `wgw.json`.
- Coaching numbers (VDOT, zones, form bands, prehab) are computed in `lib/`; the model only phrases them.
  When a computed value would mislead (e.g. a VDOT from a sub-maximal run), fix the computation, not the prompt.
- Deploy from the repo root: `npx wrangler pages deploy --branch main --commit-dirty=true`.
  D1: `npx wrangler d1 execute run-club --remote ...` (needs CLOUDFLARE_API_TOKEN / CLOUDFLARE_ACCOUNT_ID).
