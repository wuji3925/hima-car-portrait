// 离线穷举。用同一份 match.js 分值与火山入口渲染表交叉校验。
const assert = require("node:assert/strict");
const { execFileSync } = require("node:child_process");
const path = require("node:path");
const match = require("../app/road/match.js");
const { costume, rankScenes, predict, colorIndex, describe } = require("../app/road/itinerary.js");
const [b, valid, legacy] = JSON.parse(
  execFileSync(
    process.env.PYTHON || "python",
    [
      "-c",
      "from app.road import album as a,edition as e;import json;print(json.dumps([{**e.BOOK,'plan':e.PLAN}, {k:e.resolve(k)[3] for k in e.CHOICES},[c+'-'+a.ALBUM['profiles'][c]['scenes'][f]+'-'+l for c,f,l in a.CHOICES.values()]]))",
    ],
    { cwd: path.join(__dirname, ".."), encoding: "utf8" },
  ),
);
const ids = new Set(Object.keys(valid)),
  profiles = new Set(),
  reached = new Map(),
  looks = new Set(),
  locations = new Set();
assert.equal(legacy.length, 194);
for (const k of legacy) assert(ids.has(k));
assert.equal(Object.keys(b.plan.trios).length, 27);
const abc = "abc";
let played = 0,
  varied11 = 0,
  varied12 = 0;
const distribution = {};
const examples = {},
  scores = {},
  nearest = {};
for (let i = 0; i < 3 ** 10; i++) {
  const first = [...i.toString(3).padStart(10, "0")].map((c) => abc[Number(c)]);
  const { profile } = match.rank(b, first);
  profiles.add(profile);
  distribution[profile] = (distribution[profile] || 0) + 1;
  const row = describe(b, [...first, "a", "b"], "");
  assert.equal(row.rank.profile, profile);
  assert(row.hits.length >= 2);
  assert.equal(new Set(row.moments.map((x) => x.n)).size, 2);
  assert(row.moments.every((x) => row.evidence.includes(x)));
  assert(row.locationCues.every((x) => row.ending.includes(x) || row.cues.includes(x)));
  assert(
    row.evidence.every(
      (item) => first[item.n - 1] === item.code && b.profiles[profile].signals[item.n - 1] === item.code,
    ),
  );
  assert(
    row.hits.every((item) => b.profiles[profile].keys.includes(item.n) && first[item.n - 1] === item.code),
  );
  assert(row.ending.every((item) => b.plan.signals[row.rank.scene][item.n - 11] === item.code));
  const choices = ["", "M", "F"].map((c) => costume(b, first.slice(0, 3), c));
  assert(choices[1][0] === "M" && choices[2][0] === "F" && choices.slice(1).includes(choices[0]));
  looks.add(choices[0]);
  const outcomes = [[], []];
  for (const end of abc)
    for (const memory of abc) {
      const answers = [...first, end, memory];
      const original = match(b, answers);
      assert.equal(profile, original.profile);
      for (const [idx, look] of choices.slice(1).entries()) {
        const scenes = rankScenes(b, answers, profile, look);
        const scene = scenes[0];
        const key = profile + "-" + scene + "-" + look;
        assert(ids.has(key));
        assert.equal(colorIndex(b, profile, scene), valid[key]);
        assert(scenes.length >= 2);
        outcomes[idx].push(scene);
        locations.add(scene);
        reached.set(key, (reached.get(key) || 0) + 1);
        // 图鉴优先给与车型典型特征接近的示例，不按字母表顺序凑出一串 A。
        const score = first.reduce(
          (sum, v, i) => sum + (v === b.profiles[profile].signals[i] ? 2 : 0),
          Number(look === choices[0]),
        );
        const base = profile + "-" + look;
        if (!examples[key] || score > scores[key]) {
          examples[key] = answers.join("");
          scores[key] = score;
          if (!nearest[base] || scores[nearest[base]] < score) nearest[base] = key;
        }
        if (i % 2807 === 0) {
          const predicted = predict(b, answers, look[0]);
          assert.equal(predicted.profile, profile);
          assert.equal(predicted.look, look);
          assert.equal(predicted.scene, scene);
        }
      }
      played++;
    }
  for (const row of outcomes) {
    if ([0, 1, 2].some((k) => row[k] !== row[k + 3] || row[k + 3] !== row[k + 6])) varied11++;
    if ([0, 3, 6].some((k) => row[k] !== row[k + 1] || row[k + 1] !== row[k + 2])) varied12++;
  }
}
for (const k of legacy) assert(reached.has(k), k);
assert.equal(played, 531441);
assert.equal(profiles.size, 22);
assert.equal(looks.size, 12);
assert.equal(locations.size, 12);
assert.equal(varied11, 2 * 3 ** 10);
assert.equal(varied12, 2 * 3 ** 10);
for (const [sample, typed, expected] of [
  ["aababaaaaaaa", "F", "g09-B11-F6"],
  ["aaaaaabacaab", "F", "r27-B22-F11"],
  ["aacaaacabbba", "M", "m07-B19-M7"],
  ["abcacbabbcaa", "M", "m06-B18-M10"],
]) {
  const { profile, scene, look } = predict(b, [...sample], typed);
  assert.equal([profile, scene, look].join("-"), expected);
}
for (const [i, c] of require("../app/road/proof-index.json").cases.entries()) {
  const d = describe(b, [...c.answers], c.cut);
  assert.equal([d.rank.profile, d.rank.scene, d.rank.look].join("-"), c.trip);
  assert.deepEqual(
    d.moments.map((x) => x.n),
    [
      [1, 9],
      [1, 6],
      [4, 10],
      [8, 10],
    ][i],
  );
  assert.deepEqual(
    d.locationCues.map((x) => x.n),
    [
      [11, 3],
      [12, 5],
      [11, 6],
      [11, 12],
    ][i],
  );
  assert.deepEqual(
    d.hits.map((h) => h.n).sort((a, b) => a - b),
    [
      [1, 5, 9, 10],
      [6, 8],
      [2, 4, 10],
      [7, 8, 10],
    ][i],
  );
  assert.deepEqual(
    d.ending.map((h) => h.n),
    [[11], [12], [11], [11, 12]][i],
  );
}
assert.equal(
  Object.values(distribution).reduce((s, n) => s + n, 0),
  59049,
);
const guide = {};
for (const key of [...ids].sort()) {
  const [profile, scene, look] = key.split("-");
  const source = examples[key] ? key : nearest[profile + "-" + look];
  const answer = examples[source];
  const m = predict(b, [...answer], look[0]);
  assert.equal(m.profile, profile);
  assert.equal(m.look, look);
  assert.equal([profile, m.scene, look].join("-"), source);
  assert(b.plan.spots[look].includes(scene));
  guide[key] = answer;
}
const fs = require("node:fs");
const archive = path.join(__dirname, "../app/road/itinerary_examples.json");
if (process.argv.includes("--write-guide")) {
  fs.writeFileSync(archive, JSON.stringify(guide, null, 2) + "\n");
}
assert.deepEqual(JSON.parse(fs.readFileSync(archive)), guide);
assert.equal(predict(b, Array(12).fill("?")), null);
if (process.argv[2] && !process.argv[2].startsWith("--"))
  fs.writeFileSync(process.argv[2], JSON.stringify(examples));
console.log(
  JSON.stringify({
    played,
    distribution,
    typed: 2 * played,
    profiles: profiles.size,
    looks: looks.size,
    spots: locations.size,
    initiallyReached: reached.size,
    manual: ids.size,
    legacy: legacy.length,
    varied11,
    varied12,
    possible: 2 * 3 ** 10,
  }),
);
