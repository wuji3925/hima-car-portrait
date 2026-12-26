// 从 Python 接口读出浏览器实际使用的题库，不在测试里另抄一份新刊配置。
const { execFileSync } = require("node:child_process");
const assert = require("node:assert/strict");
const match = require("../app/road/match.js");
const [book, classic, assets] = JSON.parse(
  execFileSync(
    process.env.PYTHON || "python",
    [
      "-c",
      "from app.road.album import ALBUM, BOOK, CHOICES; import json; print(json.dumps([ALBUM, BOOK, list(CHOICES)]))",
    ],
    { cwd: require("node:path").join(__dirname, ".."), encoding: "utf8" },
  ),
);
assert.equal(book.questions.length, 12);
assert.deepEqual(
  book.questions.slice(-2).map((q) => q.axis),
  ["frame", "pose"],
);
const places = new Set(),
  looks = new Set(),
  results = new Set(),
  routes = new Set(),
  scores = new Set(),
  quotes = new Set();
let ways = 0,
  preferences = 0;
const reversed = {
  ...book,
  profiles: Object.fromEntries(Object.entries(book.profiles).reverse()),
};
for (const [code, p] of Object.entries(book.profiles)) {
  const example = [...p.signals.slice(0, 10)];
  const got = match.rank(book, example);
  assert.equal(got.profile, code);
  const options = match.question(book, example, 10).options;
  assert.equal(options.length, 2);
  for (const [frame, [place, text]] of options.entries()) {
    const loc = book.locations[place];
    assert.equal(text, loc.prompt);
    assert.equal(p.scenes[frame], place);
    quotes.add(p.quotes[frame]);
    const next = [...example, place];
    const q = match.question(book, next, 11);
    assert.equal(q.scene, place);
    assert.equal(q.options[0][0], p.preferred[frame]);
    assert(3 <= q.options.length && q.options.length <= 5);
    assert.deepEqual(
      q.options.map(([key]) => key).sort(),
      [...loc.looks].sort(),
    );
    for (const [key, phrase, name] of q.options) {
      assert.equal(phrase, book.phrases[key]);
      assert.equal(name, book.actions[key]);
      assert(book.outfits[key]);
    }
    for (const look of Object.keys(book.outfits)) {
      if (!loc.looks.includes(look))
        assert.equal(match(book, [...next, look]), null);
    }
  }
  for (const place of Object.keys(book.locations))
    if (!p.scenes.includes(place)) {
      const other = [...example, place];
      assert.equal(match.question(book, other, 11), null);
      assert.equal(
        match(book, [...other, book.locations[place].looks[0]]),
        null,
      );
    }
}
function walk(core) {
  if (core.length < 10) {
    const q = book.questions[core.length];
    for (const [value] of q.options) walk([...core, value]);
    return;
  }
  preferences++;
  // 每种性格都要保留旧版的车型、证据题序及标签。视觉题不可改变结果。
  const old = match(classic, [...core.slice(0, 7), "l", ...core.slice(7), "h"]);
  const score = match.rank(book, core);
  assert.deepEqual(match.rank(reversed, core), score);
  assert.equal(score.profile, old.profile);
  assert.deepEqual(score.labels, old.labels);
  assert.deepEqual(
    score.evidence,
    old.evidence.map((n) => (n < 8 ? n : n - 1)),
  );
  assert.deepEqual(
    score.traces,
    score.evidence.map(
      (n) => book.questions[n - 1].options.find((v) => v[0] === core[n - 1])[3],
    ),
  );
  scores.add(score.profile);
  for (const [frame, [scene]] of match
    .question(book, core, 10)
    .options.entries()) {
    const next = [...core, scene];
    places.add(scene);
    routes.add(score.profile + "-" + scene);
    for (const [look] of match.question(book, next, 11).options) {
      assert.deepEqual(match(book, [...next, look]), { ...score, frame, look });
      ways++;
      looks.add(look);
      results.add([score.profile, frame, look].join("-"));
    }
  }
}
walk([]);
// 12 个动作均有推荐位。雪松木屋有四个称号和三套冬日穿搭，允许一次复用。
const firsts = Object.values(book.profiles).flatMap((p) =>
  p.preferred.map((look, i) => [p.scenes[i], look]),
);
assert.equal(new Set(firsts.map(([, look]) => look)).size, 12);
assert.equal(new Set(firsts.map((pair) => pair.join("-"))).size, 43);
assert.equal(ways, 524719);
assert.equal(preferences, 59049);
assert.deepEqual(
  [
    scores.size,
    places.size,
    looks.size,
    routes.size,
    quotes.size,
    results.size,
  ],
  [22, 12, 12, 44, 44, 194],
);
assert.deepEqual([...results].sort(), assets.sort());
for (const bad of [
  null,
  [],
  {},
  Array(12).fill("a"),
  [..."aaaaaaaaaa", "B19", "F11"],
  Array(11).fill("b"),
]) {
  assert.equal(match(book, bad), null);
}
console.log({
  preferences,
  ways,
  profiles: scores.size,
  quotes: quotes.size,
  posters: results.size,
});
