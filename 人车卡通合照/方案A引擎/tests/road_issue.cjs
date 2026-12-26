// 从 Python 接口读出浏览器实际使用的题库，不在测试里另抄一份新刊配置。
const { execFileSync } = require("node:child_process");
const assert = require("node:assert/strict");
const match = require("../app/road/match.js");
const [book, classic, assets, examples] = JSON.parse(
  execFileSync(
    process.env.PYTHON || "python",
    [
      "-c",
      "from app.road.album import ALBUM, BOOK, CHOICES, EXAMPLES; import json; print(json.dumps([ALBUM, BOOK, list(CHOICES), EXAMPLES]))",
    ],
    { cwd: require("node:path").join(__dirname, ".."), encoding: "utf8" },
  ),
);
assert.equal(book.questions.length, 12);
assert.equal(new Set(book.questions.map((q) => q.scene)).size, 12);
assert(!book.examples);
for (const [i, q] of book.questions.entries()) {
  assert(!q.axis);
  assert.deepEqual(
    q.options.map((o) => o[0]),
    ["a", "b", "c"],
  );
  assert(q.options.every((o) => o.length === 5));
  // 不能根据玩家的答案改变收尾题的文字、配图或按钮数量。
  assert.equal(match.question(book, Array(12).fill("c"), i), q);
  if (i < 10) continue;
  for (const leak of [
    ...Object.values(book.locations).flatMap((loc) => [loc.place, loc.subject]),
    ...Object.values(book.actions),
    ...Object.values(book.outfits),
    ...Object.values(book.profiles).flatMap((p) => [p.title, p.name]),
  ]) {
    assert(
      ![q.question, ...q.options.map((o) => o[1])].join(" ").includes(leak),
      leak,
    );
  }
}
assert.deepEqual(Object.keys(examples).sort(), [...assets].sort());
assert.equal(new Set(Object.values(examples)).size, 194);
for (const [key, answers] of Object.entries(examples)) {
  assert.match(answers, /^[abc]{12}$/);
  const r = match(book, [...answers]);
  assert.equal([r.profile, r.frame, r.look].join("-"), key);
}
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
  assert.equal(new Set(p.tones).size, 2);
  assert.equal(new Set(p.scenes).size, 2);
  for (const quote of p.quotes) quotes.add(quote);
  for (const [i, scene] of p.scenes.entries()) {
    const loc = book.locations[scene];
    assert(loc.looks.length >= 3 && loc.looks.length <= 5);
    assert.deepEqual(
      Object.values(loc.moments)
        .flatMap((m) => Object.values(m))
        .sort(),
      [...loc.looks].sort(),
    );
    assert(loc.looks.includes(p.preferred[i]));
    // 旧版直接填写地点或造型的提交必须失效。
    assert.equal(match(book, [...example, scene, p.preferred[i]]), null);
    assert.equal(match(book, [...example, p.tones[i], p.preferred[i]]), null);
  }
}
const frequencies = new Map();
function walk(core) {
  if (core.length < 10) {
    const q = book.questions[core.length];
    for (const [value] of q.options) walk([...core, value]);
    return;
  }
  preferences++;
  // 每种性格都要保留旧版的车型、证据题序及标签。后两题不改变称号和车型。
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
  const p = book.profiles[score.profile];
  const both = new Set();
  for (const goodbye of "abc") {
    const choices = new Set();
    const frames = new Set();
    for (const memory of "abc") {
      const input = Object.freeze([...core, goodbye, memory]);
      const got = match(book, input);
      const { frame, look, ...base } = got;
      assert.deepEqual(base, score);
      const scene = p.scenes[frame];
      assert(book.locations[scene].looks.includes(look));
      if (p.tones.includes(goodbye)) assert.equal(p.tones[frame], goodbye);
      const branch = book.locations[scene].moments[memory];
      assert(Object.values(branch).includes(look));
      for (const [signal, action] of Object.entries(branch)) {
        if (
          signal === "*" ||
          core[Number(signal.slice(0, -1)) - 1] === signal.at(-1)
        )
          assert.equal(look, action);
      }
      // 自拍款式仅收窄同景造型，题目、称号、车色和取景必须不变。
      for (const choice of ["M", "F"]) {
        const variant = match(book, input, choice);
        assert.equal(variant.profile, got.profile);
        assert.equal(variant.frame, frame);
        assert(variant.look.startsWith(choice));
        assert(book.locations[scene].looks.includes(variant.look));
        if (look.startsWith(choice)) assert.equal(variant.look, look);
        if (Object.values(branch).some((pose) => pose.startsWith(choice)))
          assert(Object.values(branch).includes(variant.look));
      }
      const id = [got.profile, frame, look].join("-");
      frequencies.set(id, (frequencies.get(id) || 0) + 1);
      ways++;
      frames.add(frame);
      both.add(frame);
      choices.add(look);
      places.add(scene);
      looks.add(look);
      routes.add(score.profile + "-" + scene);
      results.add(id);
    }
    assert.equal(frames.size, 1);
    assert.equal(choices.size, 3);
  }
  assert.equal(both.size, 2);
}
walk([]);
// 12 个动作均有推荐位。雪松木屋有四个称号和三套冬日穿搭，允许一次复用。
const firsts = Object.values(book.profiles).flatMap((p) =>
  p.preferred.map((look, i) => [p.scenes[i], look]),
);
assert.equal(new Set(firsts.map(([, look]) => look)).size, 12);
assert.equal(new Set(firsts.map((pair) => pair.join("-"))).size, 43);
assert.equal(match(book, Array(12).fill("a"), "anything"), null);
assert.equal(ways, 531441);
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
  Array(12).fill("d"),
  [..."aaaaaaaaaaa", "M6"],
  [..."aaaaaaaaaa", "B19", "F11"],
  Array(11).fill("b"),
]) {
  assert.equal(match(book, bad), null);
}
console.log({
  preferences,
  ways,
  selfieFilters: 2 * ways,
  profiles: scores.size,
  quotes: quotes.size,
  posters: results.size,
  fewestPaths: Math.min(...frequencies.values()),
});
