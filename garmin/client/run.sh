#!/usr/bin/env bash
# Starts the Garmin MCP server and makes sure Tailscale Funnel exposes it.
#   Public URL: https://<mac>.<tailnet>.ts.net/<MCP_PATH_SECRET>/mcp
# Funnel config persists across reboots (tailscaled runs via `sudo brew services`),
# so normally only the server needs starting.
# NOTE: Cloudflare quick tunnels (*.trycloudflare.com) do NOT work - claude.ai rejects that domain.
set -euo pipefail
cd "$(dirname "$0")"
set -a; source .env; set +a
if [[ -z "${GARMIN_API_KEY:-}" && -f "$HOME/.zsh_secrets" ]]; then
  # launchd doesn't load shell rc files; take only this one line from the secrets file
  eval "$(grep -E '^export GARMIN_API_KEY=' "$HOME/.zsh_secrets")"
fi
: "${GARMIN_API_KEY:?GARMIN_API_KEY must be exported in your shell}"
unset VIRTUAL_ENV

# Funnel is best-effort: its config persists, and Tailscale may still be starting at login.
if ! tailscale funnel status 2>/dev/null | grep -q "127.0.0.1:${PORT}"; then
  tailscale funnel --bg "${PORT}" || echo ">> warning: could not enable Tailscale Funnel" >&2
fi
HOST_DNS=$(tailscale status --json 2>/dev/null | python3 -c 'import json,sys;print(json.load(sys.stdin)["Self"]["DNSName"].rstrip("."))' 2>/dev/null || echo "<mac>.<tailnet>.ts.net")
echo ">> Connector URL: https://${HOST_DNS}/<MCP_PATH_SECRET>/mcp"
exec uv run python server.py
