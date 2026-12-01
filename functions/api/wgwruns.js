// WGW's runs for the Pace vs heart rate chart (behind the passcode, like every /api route).
//   GET  /api/wgwruns                         -> { runs: [{date, start, km, duration, hr, max_hr}] }
//   POST /api/wgwruns {runs: [...]}           -> { ok, n }   WGW's private hook replaces the whole set each morning.
// Only date, distance, moving time and average/max HR: no other Garmin data comes here.
import { DATE, HttpError, handle, json } from "../../lib/shared.js";

const TIME = /^(\d{1,2}:)?\d{1,2}:\d{2}$/, HM = /^\d{2}:\d{2}$/;
const bpm = (v) => (v == null ? null : Number.isInteger(v) && v >= 40 && v <= 230 ? v : undefined);

export const onRequestGet = handle(async ({ env }) => {
  const { results } = await env.DB.prepare("SELECT date, start, km, duration, hr, max_hr FROM wgw_runs ORDER BY date, start").all();
  return json({ runs: results });
});

export const onRequestPost = handle(async ({ request, env }) => {
  const body = await request.json().catch(() => null);
  const runs = body?.runs;
  if (!Array.isArray(runs) || runs.length > 500) throw new HttpError(400, "bad runs");
  const rows = runs.map((r) => {
    const hr = bpm(r?.hr), max = bpm(r?.max_hr);
    if (!DATE.test(r?.date || "") || !HM.test(r?.start || "") || !(r.km > 0 && r.km < 200) || !TIME.test(r.duration || "")
      || hr === undefined || max === undefined) throw new HttpError(400, "bad run");
    return [r.date, r.start, Math.round(r.km * 100) / 100, r.duration, hr, max];
  });
  const ins = env.DB.prepare("INSERT OR REPLACE INTO wgw_runs (date, start, km, duration, hr, max_hr) VALUES (?, ?, ?, ?, ?, ?)");
  await env.DB.batch([
    env.DB.prepare("DELETE FROM wgw_runs"),
    ...rows.map((r) => ins.bind(...r)),
  ]);
  return json({ ok: true, n: rows.length });
});
