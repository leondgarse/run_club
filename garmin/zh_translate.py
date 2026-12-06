"""Add a Simplified Chinese copy (`zh`) to private/<RUNNER>/suggestion.json for the Run Club 中文 setting.

    RUNNER=WGW python3 -I garmin/zh_translate.py   # called by garmin/daily.sh after Claude writes the suggestion

Runs `claude -p` with no tools from an empty directory (no CLAUDE.md, so no health data in context): it only sees
the already-written public suggestion. build_public.py checks the Chinese text for recovery numbers too.
"""
import json
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path

RUNNER = os.environ.get("RUNNER") or sys.exit("RUNNER not set (e.g. RUNNER=WGW)")
PATH = Path(__file__).resolve().parents[1] / "private" / RUNNER / "suggestion.json"
KEYS = ["headline", "check", "session", "why", "next", "yesterday", "club", "science", "reply"]
PROMPT = """Translate the string values of this JSON from English into natural Simplified Chinese, as a coach would
say it to a Chinese-speaking athlete. Keep every number, pace (m:ss), unit (km, bpm, spm, /km, min, kg) and
abbreviation (Z1, HR, 1RM) exactly as written. Keep the same keys and list lengths; exercise names in "gym" in the
usual Chinese gym terms (e.g. 硬拉, 宽握高位下拉). Reply with ONLY the JSON object.

"""


def main():
    s = json.loads(PATH.read_text())
    src = {k: s[k] for k in KEYS if isinstance(s.get(k), str) and s[k].strip()}
    pc = s.get("plan_change")
    if isinstance(pc, dict) and isinstance(pc.get("why"), str) and pc["why"].strip():
        src["plan_why"] = pc["why"]
    g = s.get("gym")
    if isinstance(g, dict) and isinstance(g.get("items"), list):
        src["gym"] = {k: g[k] for k in ("title", "items", "note") if g.get(k)}
    if not src:
        return 0
    with tempfile.TemporaryDirectory() as empty:
        none = Path(empty) / "no-mcp.json"
        none.write_text('{"mcpServers": {}}')  # no connectors (Gmail, Drive, ...): --tools "" alone keeps them
        p = subprocess.run(["claude", "-p", "Follow the instructions on stdin exactly.", "--tools", "",
                            "--strict-mcp-config", "--mcp-config", str(none),
                            "--no-session-persistence", "--output-format", "json"],
                           input=PROMPT + json.dumps(src, ensure_ascii=False, indent=1),
                           capture_output=True, text=True, cwd=empty, timeout=240)
    try:
        text = json.loads(p.stdout).get("result", "")
        zh = json.loads(re.search(r"\{.*\}", text, re.S).group(0))
    except Exception:
        print("  zh: translation unusable, skipped", file=sys.stderr)
        return 1
    s["zh"] = {k: zh[k].strip() for k in src if isinstance(zh.get(k), str) and zh[k].strip()}
    if isinstance(zh.get("gym"), dict):  # build_public.py checks it again (same item count, no kilograms)
        s["zh"]["gym"] = zh["gym"]
    PATH.write_text(json.dumps(s, ensure_ascii=False, indent=1))
    print("  zh: " + s["zh"].get("headline", ""))
    return 0


if __name__ == "__main__":
    sys.exit(main())
