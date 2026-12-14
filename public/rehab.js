// Niggles (a runner-reported pain, tracked until they mark it gone) and the rehab that goes with each body part.
// Shared by the site (the niggle card) and functions/api/today.js (the INJURY TRACKER block of the prompt), so the
// card and the suggestion read the same rules. Rule-based: the model phrases the day, it never picks the exercises.
// Content follows the usual running-injury rehab (e.g. the patellofemoral pain guideline, Willy et al. 2019 JOSPT:
// hip + knee strengthening together; load management; cadence +5-10% to unload the knee). Not a diagnosis.

export const NIGGLE_SIDES = ["left", "right", "both"];
export const NIGGLE_TRENDS = ["better", "same", "worse", "gone"];

const L = (en, zh) => ({ en, zh });

/** Body parts a runner can pick. calm = while it's sore; build = once it's settling; ret = back to running when… */
export const NIGGLE_PARTS = {
  knee_front: {
    label: L("Front of knee / kneecap", "膝前 / 髌骨周围"),
    avoid: "downhill running, stairs down, deep squats and jumps while it hurts",
    calm: [
      L("Wall sit at a pain-free depth, 5×30–45 s (holds calm kneecap pain)", "靠墙静蹲，无痛角度，5×30–45 秒（等长收缩可缓解髌骨痛）"),
      L("Side-lying hip abduction 3×15/side (glute medius)", "侧卧抬腿 3×15/侧（臀中肌）"),
      L("Banded clamshell 3×15/side", "弹力带蚌式开合 3×15/侧"),
      L("Glute bridge 3×12", "臀桥 3×12"),
    ],
    build: [
      L("Leg extension in the 90°→45° range, 3×10–12, slow", "坐姿腿屈伸，90°→45° 范围，3×10–12，慢放"),
      L("Box squat to a pain-free depth, 3×10", "箱式深蹲，无痛深度，3×10"),
      L("Lateral step-down 3×10/leg, knee over the 2nd toe (use a mirror)", "侧向下台阶 3×10/腿，膝盖对准第二脚趾（对着镜子）"),
      L("Banded side walk 3×15 steps each way", "弹力带侧向走 3×15 步/方向"),
      L("Single-leg Romanian deadlift 3×8/leg", "单腿罗马尼亚硬拉 3×8/腿"),
    ],
    ret: [
      L("Stairs and a single-leg squat don't hurt", "上下楼梯、单腿蹲不痛"),
      L("10 single-leg hops each leg, pain-free", "单腿跳 10 次/腿，不痛"),
      L("Next morning after the rehab session, no worse", "力量训练后第二天早上，没有加重"),
    ],
  },
  knee_outer: {
    label: L("Outside of knee", "膝外侧"),
    avoid: "downhill and cambered roads, long runs and track bends while it hurts",
    calm: [
      L("Wall sit at a pain-free depth, 5×30–45 s", "靠墙静蹲，无痛角度，5×30–45 秒"),
      L("Side-lying hip abduction 3×15/side (glute medius: stops the knee caving in)", "侧卧抬腿 3×15/侧（臀中肌：防止膝内扣）"),
      L("Side plank 3×20–30 s/side", "侧平板支撑 3×20–30 秒/侧"),
      L("Glute bridge 3×12", "臀桥 3×12"),
    ],
    build: [
      L("Pelvic drop on a step (hip hike) 3×12/side", "台阶骨盆下沉-上提 3×12/侧"),
      L("Banded side walk 3×15 steps each way", "弹力带侧向走 3×15 步/方向"),
      L("Lateral step-down 3×10/leg, knee over the 2nd toe (use a mirror)", "侧向下台阶 3×10/腿，膝盖对准第二脚趾（对着镜子）"),
      L("Split squat 3×8/leg", "分腿蹲 3×8/腿"),
      L("Single-leg Romanian deadlift 3×8/leg", "单腿罗马尼亚硬拉 3×8/腿"),
    ],
    ret: [
      L("Stairs and a single-leg squat don't hurt", "上下楼梯、单腿蹲不痛"),
      L("10 single-leg hops each leg, pain-free", "单腿跳 10 次/腿，不痛"),
      L("A brisk 30 min walk without pain", "快走 30 分钟不痛"),
    ],
  },
  shin: {
    label: L("Shin", "小腿胫骨"),
    avoid: "hard surfaces, speed work and hills; pain on one spot of the bone needs a doctor (stress fracture)",
    calm: [
      L("Seated calf raises 3×15, slow", "坐姿提踵 3×15，慢"),
      L("Toe raises (tibialis) 3×15", "勾脚尖（胫骨前肌）3×15"),
      L("Glute bridge 3×12", "臀桥 3×12"),
    ],
    build: [
      L("Standing calf raises, straight + bent knee, 3×15 each, then single-leg", "站姿提踵，直膝+屈膝各 3×15，再进阶单腿"),
      L("Single-leg balance 3×30 s/leg", "单腿站立平衡 3×30 秒/腿"),
      L("Low pogo hops 3×20 once pain-free", "无痛后低幅快速跳 3×20"),
    ],
    ret: [
      L("No pain pressing along the bone", "按压胫骨无痛点"),
      L("20 single-leg hops each leg, pain-free", "单腿跳 20 次/腿，不痛"),
      L("A brisk 30 min walk without pain", "快走 30 分钟不痛"),
    ],
  },
  achilles_calf: {
    label: L("Achilles / calf", "跟腱 / 小腿肚"),
    avoid: "hills, speed work and flat shoes while it hurts; stretching a sore Achilles hard",
    calm: [
      L("Isometric calf raise hold, 5×45 s at a pain-free height", "提踵等长保持 5×45 秒，无痛高度"),
      L("Seated calf raises 3×15", "坐姿提踵 3×15"),
    ],
    build: [
      L("Calf raises, slow 3 s down, straight + bent knee 3×15, then single-leg", "提踵，3 秒慢放，直膝+屈膝 3×15，再进阶单腿"),
      L("Weighted single-leg calf raise 3×8–12", "负重单腿提踵 3×8–12"),
      L("Low pogo hops 3×20 once pain-free", "无痛后低幅快速跳 3×20"),
    ],
    ret: [
      L("25 single-leg calf raises each side, pain-free", "单腿提踵 25 次/侧，不痛"),
      L("Morning stiffness gone within a few minutes", "晨僵几分钟内消失"),
      L("20 single-leg hops each leg, pain-free", "单腿跳 20 次/腿，不痛"),
    ],
  },
  heel_foot: {
    label: L("Heel / sole of foot", "足跟 / 足底"),
    avoid: "barefoot walking on hard floors and long runs while it hurts",
    calm: [
      L("Seated calf raises 3×15", "坐姿提踵 3×15"),
      L("Towel scrunches or short-foot holds 3×10", "毛巾抓握或足弓收缩 3×10"),
    ],
    build: [
      L("Calf raises with toes up on a rolled towel, slow 3 s down, 3×12 (plantar fascia loading)", "脚趾垫毛巾卷提踵，3 秒慢放，3×12（足底筋膜加载）"),
      L("Single-leg calf raises 3×10", "单腿提踵 3×10"),
      L("Single-leg balance 3×30 s/leg", "单腿站立平衡 3×30 秒/腿"),
    ],
    ret: [
      L("First steps in the morning don't hurt", "早上起床第一步不痛"),
      L("A brisk 30 min walk without pain", "快走 30 分钟不痛"),
      L("15 single-leg calf raises each side, pain-free", "单腿提踵 15 次/侧，不痛"),
    ],
  },
  hip_glute: {
    label: L("Hip / glute", "髋 / 臀部"),
    avoid: "long runs, hills and speed work while it hurts; sitting cross-legged",
    calm: [
      L("Glute bridge 3×12", "臀桥 3×12"),
      L("Side-lying hip abduction 3×15/side", "侧卧抬腿 3×15/侧"),
      L("Dead bug 3×8/side", "死虫式 3×8/侧"),
    ],
    build: [
      L("Hip thrust 3×10", "臀推 3×10"),
      L("Split squat 3×8/leg", "分腿蹲 3×8/腿"),
      L("Single-leg Romanian deadlift 3×8/leg", "单腿罗马尼亚硬拉 3×8/腿"),
      L("Banded side walk 3×15 steps each way", "弹力带侧向走 3×15 步/方向"),
    ],
    ret: [
      L("Single-leg squat and stairs don't hurt", "单腿蹲、上下楼梯不痛"),
      L("A brisk 30 min walk without pain", "快走 30 分钟不痛"),
      L("10 single-leg hops each leg, pain-free", "单腿跳 10 次/腿，不痛"),
    ],
  },
  hamstring: {
    label: L("Back of thigh (hamstring)", "大腿后侧（腘绳肌）"),
    avoid: "strides, speed work, hills and hard stretching while it hurts",
    calm: [
      L("Isometric hamstring hold (heel into the floor, knee bent) 5×30 s, pain-free", "腘绳肌等长（屈膝脚跟压地）5×30 秒，无痛"),
      L("Glute bridge 3×12", "臀桥 3×12"),
    ],
    build: [
      L("Single-leg bridge 3×10/leg", "单腿臀桥 3×10/腿"),
      L("Romanian deadlift 3×8, slow down", "罗马尼亚硬拉 3×8，慢放"),
      L("Hamstring slider curls 3×8, then Nordic curls once easy", "滑盘腿弯举 3×8，轻松后进阶北欧挺"),
    ],
    ret: [
      L("Full-speed swing of the leg and a brisk walk without pain", "快速摆腿、快走不痛"),
      L("Single-leg bridge 20 reps, pain-free", "单腿臀桥 20 次，不痛"),
      L("Easy jog 10 min, pain-free, before any speed", "先无痛慢跑 10 分钟，再考虑提速"),
    ],
  },
  lower_back: {
    label: L("Lower back", "下背部"),
    avoid: "heavy deadlifts and squats while it hurts; numbness or pain down the leg needs a doctor",
    calm: [
      L("Walk 20–30 min (movement usually helps)", "步行 20–30 分钟（适度活动通常有帮助）"),
      L("Dead bug 3×8/side", "死虫式 3×8/侧"),
      L("Bird dog 3×8/side", "鸟狗式 3×8/侧"),
    ],
    build: [
      L("Side plank 3×20–30 s/side", "侧平板支撑 3×20–30 秒/侧"),
      L("Glute bridge → hip thrust 3×10", "臀桥 → 臀推 3×10"),
      L("Light Romanian deadlift 3×10, neutral spine", "轻重量罗马尼亚硬拉 3×10，脊柱中立"),
    ],
    ret: [
      L("Bending and getting up from a chair don't hurt", "弯腰、从椅子上起身不痛"),
      L("A brisk 30 min walk without pain", "快走 30 分钟不痛"),
    ],
  },
  other: {
    label: L("Somewhere else", "其他部位"),
    avoid: "anything that makes it hurt or changes the stride",
    calm: [
      L("Only movements that don't hurt; walking and easy cycling or swimming if pain-free", "只做不痛的动作；不痛的话可步行、轻松骑车或游泳"),
    ],
    build: [
      L("Ask a physio for exercises for this spot", "请物理治疗师针对这个部位给出训练"),
    ],
    ret: [
      L("Normal daily movement doesn't hurt", "日常活动不痛"),
      L("A brisk 30 min walk without pain", "快走 30 分钟不痛"),
    ],
  },
};

const day = (d) => Date.parse(d + "T00:00:00Z") / 864e5;

/**
 * Where a niggle stands today. n = { part, side, started, pain, status, resolved_on, checks: [{date, trend, pain}] }.
 * day: 1 on the day it started.
 * stage: "calm" (sore: no running) or "build" (settling: pain-free easy running only). allowed: the suggestion calls
 * it permits. seePhysio: 14+ days without getting better, or worse twice in a row.
 */
export function niggleState(n, today) {
  const checks = [...(n.checks || [])].filter((c) => c.date <= today).sort((a, b) => (a.date < b.date ? -1 : 1));
  const last = checks[checks.length - 1] || null;
  const painNow = last?.pain ?? n.pain ?? null;
  const days = Math.max(0, Math.round(day(today) - day(n.started)));
  const recent = checks.slice(-2).map((c) => c.trend);
  // Calm while it's sore, getting worse, or not rated yet (a fresh pain with nothing known stays on the safe side).
  const stage = (painNow != null && painNow >= 4) || last?.trend === "worse" || (painNow == null && !last) ? "calm" : "build";
  const better = checks.some((c) => c.trend === "better" && day(today) - day(c.date) <= 3);
  return {
    days, day: days + 1, painNow, last, stage,
    checkedToday: last?.date === today,
    allowed: stage === "calm" ? ["rest", "cross", "gym"] : ["rest", "cross", "gym", "easy"],
    seePhysio: (days >= 14 && !better) || (recent.length === 2 && recent.every((t) => t === "worse")),
  };
}

/** One part's rehab text in a language ("en" | "zh"). */
export function rehabFor(part, lang = "en") {
  const p = NIGGLE_PARTS[part] || NIGGLE_PARTS.other;
  const pick = (xs) => xs.map((x) => x[lang] || x.en);
  return { label: p.label[lang] || p.label.en, calm: pick(p.calm), build: pick(p.build), ret: pick(p.ret), avoid: p.avoid };
}
