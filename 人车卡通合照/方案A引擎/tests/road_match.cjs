// 只在本机运行。枚举每一种答法，单独核对算分、证据、稳定性与搭配覆盖。
const assert = require("node:assert/strict");
const book = {
  ...require("../app/road/journal.json"),
  questions: require("../app/road/questions.json"),
};
const match = require("../app/road/match.js");
const entries = Object.entries(book.profiles);
const reversed = {
  ...book,
  profiles: Object.fromEntries([...entries].reverse()),
};
const counts = Object.fromEntries(entries.map(([k]) => [k, 0]));
const variants = new Set();
let count = 0,
  robustness = 0,
  minHits = 10,
  minKeys = 4;
const core = book.questions
  .map((q, i) => (q.axis ? null : i + 1))
  .filter(Boolean);
const order = [11, 1, 3, 10, 5, 2, 6, 4, 7, 9];
assert.deepEqual(
  [...order].sort((a, b) => a - b),
  core,
);
assert.equal(entries.length, 22);
assert.deepEqual(
  [...new Set(entries.map(([, p]) => p.brand))].sort(),
  ["问界", "智界", "享界", "尊界", "尚界"].sort(),
);
for (const field of ["id", "signals", "title", "quote", "story", "line"]) {
  assert.equal(
    new Set(entries.map(([, p]) => p[field])).size,
    entries.length,
    field,
  );
}
for (const [i, q] of book.questions.entries()) {
  const codes = q.options.map(([code]) => code);
  assert.equal(new Set(codes).size, codes.length);
  if (q.axis) continue;
  for (const option of q.options) {
    assert.equal(option.length, 5);
    assert(option.every((part) => typeof part === "string" && part.trim()));
    assert(
      entries.some(
        ([, p]) => p.keys.includes(i + 1) && p.signals[i] === option[0],
      ),
    );
  }
}
for (const [code, p] of entries) {
  assert.match(p.signals, /^[abc]{7}-[abc]{3}-$/);
  assert.equal(new Set(p.keys).size, 4);
  assert(p.keys.every((n) => core.includes(n)));
  if (p.focus) {
    assert.equal(new Set(p.focus).size, 2);
    assert(p.focus.every((n) => p.keys.includes(n)));
  }
  assert.match(p.source, /^https:\/\/(hima|aito)\.auto\//);
  const seed = [...p.signals.replace("-", "l").replace("-", "h")];
  assert.equal(match(book, seed).profile, code);
  // 每个示例单独改变任意一道性格题，不能只靠一题就换成另一辆车。
  for (const n of core)
    for (const [val] of book.questions[n - 1].options) {
      if (val === seed[n - 1]) continue;
      const alternate = seed.slice();
      alternate[n - 1] = val;
      assert.equal(match(book, alternate).profile, code, code + " Q" + n);
      robustness++;
    }
}
// 与网页独立实现的核对函数。用 4 进制编码十题同分顺序，按数值比较。
function expected(answers) {
  let highest = -1,
    winner = null,
    tie = false;
  for (const [code, p] of entries) {
    const hits = (n) => p.signals[n - 1] === answers[n - 1];
    const keys = p.keys.filter(hits).length,
      total = core.filter(hits).length;
    if (keys < 2 || (p.focus && !p.focus.some(hits))) continue;
    let rank = (2 * total + keys) * 11 + total;
    for (const n of order)
      rank = rank * 4 + (hits(n) ? (p.keys.includes(n) ? 3 : 2) : 0);
    if (rank > highest) {
      highest = rank;
      winner = code;
      tie = false;
    } else if (rank === highest) tie = true;
  }
  assert(winner && !tie, answers.join(""));
  return winner;
}
function walk(answers) {
  const q = book.questions[answers.length];
  if (q) {
    if (q.axis) return walk([...answers, q.options[0][0]]);
    for (const [value] of q.options) walk([...answers, value]);
    return;
  }
  const got = match(book, answers);
  const code = expected(answers);
  assert.equal(code, got.profile);
  assert.deepEqual(got, match(reversed, answers));
  const p = book.profiles[code];
  const hits = (n) => p.signals[n - 1] === answers[n - 1];
  minHits = Math.min(minHits, core.filter(hits).length);
  minKeys = Math.min(minKeys, p.keys.filter(hits).length);
  assert.equal(new Set(got.evidence).size, 3);
  if (p.focus) assert.ok(p.focus.includes(got.evidence[0]));
  for (const [i, n] of got.evidence.entries()) {
    assert(hits(n));
    if (i < 2) assert(p.keys.includes(n));
    const opt = book.questions[n - 1].options.find(
      ([c]) => c === answers[n - 1],
    );
    assert.equal(got.labels[i], opt[2]);
    assert.equal(got.traces[i], opt[3]);
  }
  // 题 8 和 12 只决定海报的穿搭和取景，证据与车型不随之改变。
  for (const style of [0, 1])
    for (const frame of [0, 1]) {
      const version = answers.slice();
      version[7] = ["l", "d"][style];
      version[11] = ["h", "g"][frame];
      assert.deepEqual(match(book, version), { ...got, style, frame });
      for (const look of p.pair.slice(style * 2, style * 2 + 2))
        variants.add([code, frame, look].join("-"));
      counts[code]++;
      count++;
    }
}
walk([]);
assert.equal(count, 236196);
assert.equal(robustness, 440);
assert.equal(variants.size, 176);
assert(minKeys >= 2 && minHits >= 4);
for (const c of Object.values(counts)) assert(c > 0);
for (const invalid of [null, {}, [], Array(12).fill("a"), Array(13).fill("x")])
  assert.equal(match(book, invalid), null);
console.log({
  count,
  robustness,
  minKeys,
  minHits,
  posters: variants.size,
  counts,
});
