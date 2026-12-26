// 可选的浏览器回归。只读本机校样，拦截首次出图以复现冲印中刷新和失败重试。
const assert = require("node:assert/strict");
const { chromium, webkit } = require("playwright");
const match = require("../app/road/match.js");
const port = Number(process.env.HIMA_ROAD_PORT || "8876");
assert(Number.isInteger(port) && port > 0 && port < 65536);
const url = `http://127.0.0.1:${port}/road`;
async function play(engine) {
  const browser = await engine.launch();
  try {
    const page = await browser.newPage({
      viewport: { width: 320, height: 568 },
      isMobile: true,
      hasTouch: true,
      reducedMotion: "reduce",
    });
    page.setDefaultTimeout(10000);
    const el = (id) => page.locator("#" + id);
    const errors = [];
    const pending = [];
    const sent = [Promise.withResolvers(), Promise.withResolvers()];
    page.on("pageerror", (e) => errors.push(e.message));
    await page.route("**/*", (route) => {
      const r = route.request();
      if (r.method() !== "GET" || !r.url().startsWith(url)) {
        errors.push(r.method() + " " + r.url());
        return route.abort();
      }
      if (r.url().endsWith(".png") && pending.length < 2) {
        sent[pending.length].resolve();
        pending.push(route);
        return;
      }
      return route.continue();
    });
    const response = page.waitForResponse(url + "/book");
    await page.goto(url);
    const book = await (await response).json();
    assert(book.album && !book.examples);
    const p = book.profiles.r27;
    const answers = [...p.signals.slice(0, 10), p.tones[0], "c"];
    const initial = match(book, answers);
    const id = ({ profile, frame, look }) => [profile, frame, look].join("-");
    const show = async (expected) => {
      await el("poster").waitFor();
      assert.equal(
        await el("poster").getAttribute("src"),
        "/road/issue/" + id(expected) + ".png",
      );
      assert.equal(await el("name").textContent(), p.title);
    };
    const choose = async (i) => {
      await el("question")
        .filter({ hasText: book.questions[i].question })
        .waitFor();
      const cards = el("options button");
      assert.deepEqual(
        await cards.allTextContents(),
        book.questions[i].options.map(([v, t]) => v.toUpperCase() + t),
      );
      assert.equal(await el("options img").count(), 0);
      assert(await el("result").isHidden());
      await cards.nth("abc".indexOf(answers[i])).tap();
    };
    await el("start").tap();
    for (let i = 0; i < 12; i++) {
      assert.equal(pending.length, 0);
      await choose(i);
    }
    // 在两次请求都未返回时，标题、车型、造型及保存按钮均不可见。
    for (let i = 0; i < 2; i++) {
      await el("darkroom").waitFor();
      await Promise.race([
        sent[i].promise,
        new Promise((_, reject) =>
          setTimeout(() => reject(new Error("未请求海报")), 5000).unref(),
        ),
      ]);
      assert(await el("result").isHidden());
      if (!i) await page.reload({ waitUntil: "domcontentloaded" });
    }
    assert.equal(pending.length, 2);
    await pending[1].abort();
    await el("reloadPic").waitFor();
    assert.equal(await el("save").getAttribute("href"), null);
    await el("reloadPic").tap();
    await show(initial);

    await el("locations button").last().tap();
    await el("looks button").last().tap();
    await el("poster").waitFor();
    const changed = await el("poster").getAttribute("src");
    await page.reload();
    await el("poster").waitFor();
    assert.equal(await el("poster").getAttribute("src"), changed);
    assert.notEqual(changed, "/road/issue/" + id(initial) + ".png");
    await el("why summary").tap();
    assert.equal(await el("styling .setting").count(), 2);
    await el("original").tap();
    await show(initial);
    assert.equal(await el("styling .setting").count(), 1);
    for (const i of [11, 10]) {
      await el("revise").tap();
      const stops = await el("stops button").allTextContents();
      assert.equal(stops.length, 12);
      for (const [n, v] of answers.entries()) {
        assert(
          stops[n].endsWith(
            book.questions[n].options.find((o) => o[0] === v)[1],
          ),
        );
      }
      await el("stops button").nth(i).tap();
      answers[i] = i === 11 ? "b" : p.tones[1];
      await choose(i);
      await show(match(book, answers));
      assert(await el("original").isHidden());
    }
    assert.deepEqual(errors, []);
    console.log(
      engine.name(),
      "12 道情境题、冲印中刷新、失败重试、试装还原和单题重算通过",
    );
  } finally {
    await browser.close();
  }
}
(async () => {
  for (const engine of [chromium, webkit]) await play(engine);
})().catch((e) => {
  console.error(e);
  process.exitCode = 1;
});
