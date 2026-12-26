// 无浏览器依赖，遍历所有有效答法，同时检查整轮计分、同票规则和搭配覆盖。
const assert = require("node:assert/strict");
const book = require("../app/road/journal.json");
const match = require("../app/road/match.js");
const profiles = new Map(),
  variants = new Set();
let count = 0;
function walk(answers) {
  const q = book.questions[answers.length];
  if (q) {
    for (const [value] of q.options) walk([...answers, value]);
    return;
  }
  const got = match(book, answers);
  assert.deepEqual(got, match(book, answers.slice()));
  const { profile, style, frame } = got;
  const p = book.profiles[profile];
  assert.ok(p && got.traces.length === 3);
  const winning = ["wish", "rhythm", "voice"].map((axis, i) => {
    const choices = answers.filter((_, n) => book.questions[n].axis === axis);
    const totals = Object.fromEntries(
      choices.map((k) => [k, choices.filter((x) => x === k).length]),
    );
    const best = Math.max(...Object.values(totals));
    const winners = Object.keys(totals).filter((k) => totals[k] === best);
    const selected = winners.length > 1 ? choices.at(-1) : winners[0];
    assert.ok(
      answers.some(
        (k, n) =>
          k === selected &&
          book.questions[n].options.some(
            ([v, , r]) => v === k && r === got.traces[i],
          ),
      ),
    );
    return selected;
  });
  assert.equal(profile, winning.join(""));
  assert.equal(frame, Number(answers[11] === "g"));
  assert.equal(style, Number(answers[7] === "d"));
  for (const look of p.pair.slice(style * 2, style * 2 + 2))
    variants.add([profile, frame, look].join("-"));
  profiles.set(profile, (profiles.get(profile) || 0) + 1);
  count++;
}
walk([]);
assert.equal(count, 20736);
assert.equal(profiles.size, 12);
assert.equal(variants.size, 96);
for (const count of profiles.values()) assert.equal(count, 1728);
for (const invalid of [null, {}, [], Array(12).fill("w"), Array(13).fill("x")])
  assert.equal(match(book, invalid), null);
console.log(
  count,
  "answer combinations,",
  profiles.size,
  "titles,",
  variants.size,
  "posters.",
);
