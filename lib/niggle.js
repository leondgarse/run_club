// Loading a runner's niggles (functions/api/niggle.js) for the site and for the daily suggestion (functions/api/today.js).

import { niggleState, rehabFor } from "../public/rehab.js";

export const shift = (d, n) => new Date(Date.parse(d + "T00:00:00Z") + n * 864e5).toISOString().slice(0, 10);

/** Active niggles and the ones gone in the last 7 days, each with its checks (oldest first). */
export async function loadNiggles(env, person, today) {
  const [ns, cs] = await env.DB.batch([
    env.DB.prepare("SELECT id, part, side, started, pain, status, resolved_on, updated_at FROM niggles WHERE person=?1 " +
      "AND (status='active' OR resolved_on >= ?2) ORDER BY started").bind(person, shift(today, -7)),
    env.DB.prepare("SELECT c.niggle_id, c.date, c.trend, c.pain FROM niggle_checks c JOIN niggles n ON n.id=c.niggle_id " +
      "WHERE n.person=?1 AND (n.status='active' OR n.resolved_on >= ?2) ORDER BY c.date").bind(person, shift(today, -7)),
  ]);
  return ns.results.map((n) => ({ ...n, checks: cs.results.filter((c) => c.niggle_id === n.id).map(({ niggle_id, ...c }) => c) }));
}


/**
 * The INJURY TRACKER block of the daily prompt. allowed: the calls the active niggles permit (the strictest wins), or
 * null when nothing is active; scripts/peer_suggest.py refuses a suggestion with any other call.
 */
export function niggleContext(niggles, today) {
  if (!niggles?.length) return { text: "", allowed: null, active: false };
  const lines = [];
  let allowed = null, seePhysio = false;
  for (const n of niggles) {
    const r = rehabFor(n.part, "en"), where = `${r.label}${n.side ? ` (${n.side})` : ""}`;
    if (n.status !== "active") {
      lines.push(`- ${where}: marked GONE on ${n.resolved_on}. Ease back in: easy runs first, no hard session in the first few days, stop if it returns.`);
      continue;
    }
    const st = niggleState(n, today);
    seePhysio ||= st.seePhysio;
    allowed = allowed ? allowed.filter((c) => st.allowed.includes(c)) : st.allowed;
    const checks = n.checks.slice(-7).map((c) => `${c.date} ${c.trend}${c.pain != null ? ` ${c.pain}/10` : ""}`).join(", ");
    lines.push(`- ${where}: since ${n.started} (day ${st.day}), pain ${st.painNow != null ? `${st.painNow}/10` : "not rated"}` +
      `${n.pain != null ? ` (${n.pain}/10 when reported)` : ""}. Daily checks: ${checks || "none yet"}${st.checkedToday ? "" : " (not checked today yet)"}.
  STAGE: ${st.stage === "calm" ? "CALM (sore or getting worse): no running at all; rest, pain-free cross-training (bike, swim, walk) and the calm rehab" :
    "BUILD (settling): only pain-free easy running, short and flat, stop if it hurts or changes the stride; plus the build rehab"}.
  Avoid: ${r.avoid}.
  Rehab now: ${(st.stage === "calm" ? r.calm : r.build).join("; ")}.
  Back to normal training only when: ${r.ret.join("; ")}.`);
  }
  if (!allowed) {
    return { text: `INJURY TRACKER (runner-reported):\n${lines.join("\n")}\n\n`, allowed: null, active: false };
  }
  return {
    active: true, allowed,
    text: `INJURY TRACKER (runner-reported, computed stage; it overrides the plan and the target until they mark it gone):
${lines.join("\n")}
The "call" MUST be one of: ${allowed.join(", ")}. No quality, strides, hills, jumps or long run. Planned sessions that
don't fit become rest, cross-training or the rehab. On a "gym" or rest day, "session" can be the rehab above (2-3x/week).
Say what the niggle means for the TARGET in plain words.${seePhysio ? `
It has gone on for 2+ weeks without getting better, or got worse twice in a row: say plainly, in "why", that it is
time to see a physio or sports doctor.` : ""} A physio or doctor should look at it if it swells, locks, gives way, or
hurts at rest or at night. No diagnosis, no medication.

`,
  };
}
