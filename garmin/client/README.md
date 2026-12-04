# Garmin client / MCP server (remote, for claude.ai)

`server.py` is both the Garmin client that `../sync.py` imports for the daily pipeline (no server needed for that)
and, run on its own, an MCP server you can add to claude.ai. Secrets: `.env` here (gitignored).

Read-only MCP server over Garmin's **official Personal API**
(`personal.connectapi.garmin.com`). 22 tools: daily summaries, sleep, HRV, heart rate,
body battery, stress/steps/hydration, SpO2, fitness age, weight, nutrition, activities,
and per-set strength detail (reps + weight, decoded from the activity FIT file).

## How it works
- `GARMIN_API_KEY` (from connect.garmin.com/app/settings/personalApiToken) is exchanged for a
  24h access token. The server caches it and refreshes it automatically, so nothing goes stale.
- Data is fetched live from Garmin on every tool call. There is no local DB or sync job.
- The MCP endpoint is `/<MCP_PATH_SECRET>/mcp` (secret in `.env`). Any other path returns 404.

## Run
```bash
export GARMIN_API_KEY=...        # already in your shell env
./run.sh                         # server on :8787, exposed via Tailscale Funnel
```
The connector URL is permanent: `https://<mac>.<tailnet>.ts.net/<MCP_PATH_SECRET>/mcp` (`run.sh` prints it).

One-time setup (already done): `sudo brew services start tailscale`, `tailscale up`,
enable Funnel in the tailnet admin, then `tailscale funnel --bg 8787`. Funnel config persists;
turn it off with `tailscale funnel --https=443 off`.

> **Cloudflare quick tunnels (`*.trycloudflare.com`) don't work.** claude.ai sends `initialize`
> and then drops the connection with "无法连接到…". The identical server works on other domains.

## Auto-start (LaunchAgent)
`~/Library/LaunchAgents/local.garmin-mcp.plist` runs `run.sh` at login and restarts it if it dies.
`run.sh` reads only the `GARMIN_API_KEY` line from `~/.zsh_secrets`, because launchd doesn't load shell rc files.
```bash
launchctl print gui/$(id -u)/local.garmin-mcp | grep -E "state|pid"   # status
launchctl kickstart -k gui/$(id -u)/local.garmin-mcp                  # restart (e.g. after editing server.py)
launchctl bootout gui/$(id -u)/local.garmin-mcp                       # stop + disable until next bootstrap
launchctl bootstrap gui/$(id -u) ~/Library/LaunchAgents/local.garmin-mcp.plist   # enable + start
tail -f ~/Library/Logs/garmin-mcp.log                                 # logs (URL secret is redacted)
```

## Add to claude.ai
Settings → Connectors → **Add custom connector** → paste the URL → leave OAuth fields empty → Add.
Then enable "Garmin" in a chat's tools menu. It syncs to the mobile apps too.

## Caveats
- Debugging: `MCP_DEBUG=1` logs every JSON-RPC request/response, which includes your health data.
  `MCP_STATELESS=1` / `MCP_JSON=1` switch the transport mode.
- It only works while this Mac is awake (the server starts automatically at login).
- The path secret is the only access control. Anyone with the full URL can read your
  data. To rotate it, change `MCP_PATH_SECRET` in `.env` and update the connector URL.
- The Personal API key expires after 30–365 days, depending on what you chose. Garmin emails a reminder.
- China accounts: set `GARMIN_IS_CN=true` in `.env`.
