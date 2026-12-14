// Niggles: a pain the runner reports, tracked until they mark it gone (TJH/SJH; WGW's health data stays off the site).
//   GET  /api/niggle?person=&today=                -> { niggles: [{id, part, side, started, pain, status, resolved_on, checks}] }
//        active ones, plus those gone in the last 7 days (the card says "gone ✓", the suggestion eases back in)
//   POST /api/niggle { person, part, side?, pain?, started? }          -> new niggle (max 3 active)
//   POST /api/niggle { person, id, check, pain?, date }                -> today's check: better / same / worse / gone
//   POST /api/niggle { person, id, remove: true }                      -> delete one entered by mistake
// The daily suggestion reads them in functions/api/today.js; the stages and rehab are in public/rehab.js.
import { DATE, HttpError, fromQuery, handle, json } from "../../lib/shared.js";
import { NIGGLE_PARTS, NIGGLE_SIDES, NIGGLE_TRENDS } from "../../public/rehab.js";
import { loadNiggles, shift } from "../../lib/niggle.js";

const NIGGLE_PEOPLE = new Set(["TJH", "SJH"]);
const MAX_ACTIVE = 3;

function who(p) {
  if (p === "WGW") throw new HttpError(400, "WGW's health data stays off the site");
  if (!NIGGLE_PEOPLE.has(p)) throw new HttpError(400, "bad person");
  return p;
}
function painOf(v) {
  if (v == null || v === "") return null;
  const n = Math.round(Number(v));
  if (!(n >= 0 && n <= 10)) throw new HttpError(400, "Pain should be 0–10");
  return n;
}

export const onRequestGet = handle(async ({ request, env }) => {
  const q = fromQuery(request);
  const person = who(q.person);
  const today = DATE.test(q.today || "") ? q.today : new Date().toISOString().slice(0, 10);
  return json({ niggles: await loadNiggles(env, person, today) });
});

export const onRequestPost = handle(async ({ request, env }) => {
  const b = await request.json().catch(() => ({}));
  const person = who(b.person);
  const now = new Date().toISOString();
  const today = DATE.test(b.date || "") ? b.date : now.slice(0, 10);

  if (b.id != null) {
    const n = await env.DB.prepare("SELECT id, status FROM niggles WHERE id=?1 AND person=?2").bind(Number(b.id), person).first();
    if (!n) throw new HttpError(404, "no such niggle");
    if (b.remove) {
      await env.DB.batch([
        env.DB.prepare("DELETE FROM niggle_checks WHERE niggle_id=?1").bind(n.id),
        env.DB.prepare("DELETE FROM niggles WHERE id=?1").bind(n.id),
      ]);
      return json({ niggles: await loadNiggles(env, person, today) });
    }
    if (!NIGGLE_TRENDS.includes(b.check)) throw new HttpError(400, "check: better, same, worse or gone");
    const pain = b.check === "gone" ? 0 : painOf(b.pain);
    const gone = b.check === "gone";
    await env.DB.batch([
      env.DB.prepare("INSERT INTO niggle_checks (niggle_id, date, trend, pain) VALUES (?1, ?2, ?3, ?4) " +
        "ON CONFLICT(niggle_id, date) DO UPDATE SET trend=?3, pain=?4").bind(n.id, today, b.check, pain),
      // A later "same/worse" the day it was marked gone reopens it (a mis-tap).
      env.DB.prepare("UPDATE niggles SET status=?2, resolved_on=?3, updated_at=?4 WHERE id=?1")
        .bind(n.id, gone ? "gone" : "active", gone ? today : null, now),
    ]);
    return json({ niggles: await loadNiggles(env, person, today) });
  }

  if (!NIGGLE_PARTS[b.part]) throw new HttpError(400, "bad body part");
  const side = b.side ? String(b.side) : null;
  if (side && !NIGGLE_SIDES.includes(side)) throw new HttpError(400, "bad side");
  const started = DATE.test(b.started || "") ? b.started : today;
  if (started > today || started < shift(today, -90)) throw new HttpError(400, "Start date: within the last 90 days");
  const active = await env.DB.prepare("SELECT count(*) AS n FROM niggles WHERE person=?1 AND status='active'").bind(person).first();
  if ((active?.n || 0) >= MAX_ACTIVE) throw new HttpError(400, `Up to ${MAX_ACTIVE} at a time: mark one as gone first`);
  await env.DB.prepare("INSERT INTO niggles (person, part, side, started, pain, status, created_at, updated_at) " +
    "VALUES (?1, ?2, ?3, ?4, ?5, 'active', ?6, ?6)").bind(person, b.part, side, started, painOf(b.pain), now).run();
  return json({ niggles: await loadNiggles(env, person, today) });
});
