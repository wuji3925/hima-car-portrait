// 只允许本机绘制。用现有虚构人物作为测试输入，绝不向外部站点提交照片。
const { chromium, webkit } = require("playwright");
const assert = require("node:assert/strict");
const { readFileSync } = require("node:fs");
const path = require("node:path");
const match = require("../app/road/match.js");
const port = Number(process.env.HIMA_ROAD_PORT || "8886");
assert(Number.isInteger(port) && port > 0 && port < 65536);
const url = `http://127.0.0.1:${port}/road`;
const root = url + "/portraits";
const sample = readFileSync(
  path.join(__dirname, "../app/road/examples/original.webp"),
);
const pace = Number(process.env.HIMA_ROAD_ANSWER_MS || 0);
assert(Number.isFinite(pace) && pace >= 0 && pace <= 6000);

const measure = process.argv.includes("--measure");

async function test(engine, mode = "no-preference") {
  const browser = await engine.launch();
  const page = await browser.newPage({
    viewport: { width: 390, height: 844 },
    isMobile: true,
    hasTouch: true,
    acceptDownloads: true,
    reducedMotion: mode,
  });
  page.setDefaultTimeout(8000);
  const $ = (id) => page.locator("#" + id);
  const round = () =>
    page.evaluate(() =>
      JSON.parse(sessionStorage.getItem("hima.trip.selfie.1")),
    );
  const error = [];
  const tickets = [];
  let phase = measure ? "ready" : "waiting",
    displayed = 0,
    posters = 0,
    samples = 0,
    thumbs = 0,
    requests = 0,
    deletions = 0;
  const refresh = !measure && engine === webkit;
  const receipt = Promise.withResolvers();
  page.on("response", (reply) => {
    if (
      reply.url().startsWith(root) &&
      reply.url().endsWith(".png") &&
      reply.status() === 200
    )
      displayed++;
  });
  page.on("pageerror", (e) => error.push(e.name));
  await page.route(/^https?:/, async (route) => {
    const req = route.request(),
      address = req.url();
    if (!address.startsWith(url)) {
      error.push("external");
      return route.abort();
    }
    if (address === url + "/preload") {
      assert.equal(req.method(), "POST");
      assert.deepEqual(req.postDataJSON(), {});
    }
    if (address.includes("/issue/") && address.endsWith(".png")) samples++;
    if (address.startsWith(root)) {
      if (req.method() === "POST") {
        requests++;
        assert.deepEqual(Object.keys(req.postDataJSON()).sort(), [
          "consent",
          "image",
          "request_id",
        ]);
        if (measure) {
          tickets.push(req.postDataJSON().request_id);
          return route.continue();
        }
        const reply = await route.fetch();
        assert.equal(reply.status(), 202);
        const job = await reply.json();
        tickets.push(job.id);
        if (refresh && requests === 1) {
          // 服务已收件，浏览器还没收到回执时刷新。
          receipt.resolve();
          return;
        }
        return route.fulfill({ response: reply });
      }
      if (req.method() === "DELETE") deletions++;
      if (address.endsWith(".webp")) thumbs++;
      if (address.endsWith(".png")) {
        posters++;
        if (phase === "waiting" || phase === "changing")
          return route.fulfill({
            status: 202,
            json: { stage: "painting", steps: [3, 10], seconds_left: 1200 },
          });
        if (phase === "offline") return route.abort();
        if (phase === "failed")
          return route.fulfill({ status: 422, json: { error: "人物未画好" } });
      }
    }
    return route.continue();
  });
  const at = (i) =>
    page
      .locator("#quiz:not([hidden]) #num")
      .filter({ hasText: String(i + 1).padStart(2, "0") })
      .waitFor();
  const card = async () => {
    await page
      .locator("#result:not([hidden]) #poster:not([hidden])")
      .waitFor({ timeout: 60000 });
    const info = await $("poster").evaluate(async (img) => {
      await img.decode();
      return [
        img.naturalWidth,
        img.naturalHeight,
        img.alt.endsWith("自拍合照"),
        img.src.startsWith("blob:"),
      ];
    });
    assert.deepEqual(info, [1320, 1650, true, true]);
    const src = await $("poster").getAttribute("src");
    assert.equal(await $("save").getAttribute("href"), src);
    return src;
  };
  async function submit() {
    await $("file").setInputFiles({
      name: "虚构人物.webp",
      mimeType: "image/webp",
      buffer: sample,
    });
    await $("selfie").waitFor();
    assert(await $("drawingDemo").isHidden());
    if (!requests) {
      assert.equal(await $("range input:checked").count(), 0);
      await $("agree").tap();
      assert(await $("submit").isDisabled());
      await $("agree").tap();
    }
    await $('range input[value="F"]').tap();
    assert(await $("submit").isDisabled());
    assert.equal(requests, tickets.length);
    await $("agree").tap();
    await $("submit").tap();
  }
  try {
    if (measure) {
      // 在页面内计时，避免把测试程序检查页面的轮询间隔加进等待时间。
      await page.addInitScript(() => {
        const t = (window.timings = {});
        document.addEventListener(
          "click",
          (e) => {
            if (e.target.closest("#submit")) t.submit = performance.now();
            if (e.target.closest("#options button")) t.last = performance.now();
          },
          true,
        );
        const observer = new MutationObserver(() => {
          if (!t.first && document.querySelector("#quiz:not([hidden])"))
            t.first = performance.now();
          const card = document.querySelector(
            "#result:not([hidden]) #poster:not([hidden])",
          );
          if (card?.complete && card.naturalWidth) {
            observer.disconnect();
            requestAnimationFrame(() =>
              requestAnimationFrame(() => {
                t.poster = performance.now();
              }),
            );
          }
        });
        observer.observe(document, {
          attributes: true,
          childList: true,
          subtree: true,
        });
      });
    }
    const config = page.waitForResponse(url + "/book");
    await page.goto(url);
    const book = await (await config).json();
    assert.equal(
      book.selfie?.provider,
      "travel-local",
      "仅允许 --road-selfie 本机模式",
    );
    assert.equal(book.selfie.drawing, "3d-cartoon-vision-softedge-v1");
    const p = book.profiles.r27;
    const answers = [...p.signals.slice(0, 10), p.tones[0], "c"];
    const selected = match(book, answers, "F");
    await $("upload").tap();
    await $("drawingDemo").waitFor();
    assert(await $("range").isHidden());
    assert(await $("submit").isHidden());
    await $("cancel").tap();
    assert.equal(requests, 0);
    await $("upload").tap();
    await submit();
    if (refresh) {
      await Promise.race([
        receipt.promise,
        new Promise((_, reject) =>
          setTimeout(() => reject(new Error("缺少上传回执")), 8000).unref(),
        ),
      ]);
      const pending = await round();
      assert.equal(pending.pending.id, tickets[0]);
      assert(!JSON.stringify(pending).includes("base64"));
      await page.reload({ waitUntil: "domcontentloaded" });
    }
    await at(0);
    assert.equal(requests, 1);
    assert.equal((await round()).ticket, tickets[0]);
    for (let i = 0; i < answers.length; i++) {
      await at(i);
      if (i === 4 && !measure) {
        await page.reload();
        await at(i);
      }
      assert.equal(posters + thumbs + samples, 0);
      assert(await $("result").isHidden());
      if (pace && measure) await page.waitForTimeout(pace);
      await $("options button").nth("abc".indexOf(answers[i])).tap();
    }
    if (measure) {
      await card();
      await page.waitForFunction(() => window.timings.poster);
      const t = await page.evaluate(() => window.timings);
      assert.equal(requests, 1);
      assert.equal(displayed, 1);
      assert.deepEqual(error, []);
      console.log(
        engine.name(),
        mode,
        "确认至首题",
        Math.round(t.first - t.submit),
        "ms",
        "答题用时",
        Math.round(t.last - t.first),
        "ms",
        "末题至海报",
        Math.round(t.poster - t.last),
        "ms",
      );
      return;
    }
    await $("printNote").waitFor();
    await page.locator("#brush[value='3'][max='10']").waitFor();
    assert.equal(requests, 1);
    assert(posters > 0);
    assert(await $("result").isHidden());
    assert.equal(thumbs + samples, 0);
    phase = "offline";
    await $("again").waitFor();
    assert.equal((await round()).answers.length, 12);
    assert(await $("result").isHidden());
    phase = "ready";
    await $("again").tap();
    const original = await card();
    assert(await $("brush").isHidden());
    assert.equal((await round()).selected, selected.look);
    assert.equal(await $("name").textContent(), p.title);
    await page.waitForFunction(() =>
      [...document.querySelectorAll("#looks img")].every(
        (img) =>
          img.src.includes("/portraits/") &&
          img.complete &&
          img.naturalWidth > 0,
      ),
    );
    await $("poster").tap();
    await $("largeView").waitFor();
    await $("detail").evaluate((img) => img.decode());
    assert.equal(await $("detail").getAttribute("src"), original);
    assert(
      await $("viewFrame").evaluate(
        (el) => el.scrollWidth > el.clientWidth && el.scrollLeft > 0,
      ),
    );
    await $("shrink").tap();
    assert(
      await $("viewFrame").evaluate((el) => el.scrollWidth === el.clientWidth),
    );
    await $("closeView").tap();
    assert.equal(await $("detail").getAttribute("src"), null);
    await $("enlarge").tap();
    await $("largeView").waitFor();
    await page.keyboard.press("Escape");
    await $("largeView").waitFor({ state: "hidden" });
    assert.equal(await $("detail").getAttribute("src"), null);
    assert.equal(requests, 1);
    const [download] = await Promise.all([
      page.waitForEvent("download"),
      $("save").tap(),
    ]);
    assert(download.suggestedFilename().endsWith(".png"));
    assert.equal(await download.failure(), null);
    await download.delete();
    phase = "changing";
    await $("locations button").last().tap();
    await $("previousPrint").waitFor();
    assert.equal(await $("previousPrint").getAttribute("src"), original);
    assert(await $("enlarge").isDisabled());
    assert.equal(await $("save").getAttribute("href"), null);
    assert.equal(await $("mount").getAttribute("aria-busy"), "true");
    phase = "ready";
    await card();
    assert.equal(await $("previousPrint").getAttribute("src"), null);
    assert.equal(await $("mount").getAttribute("aria-busy"), "false");
    await $("looks button:not([aria-pressed=true])").last().tap();
    await card();
    assert.deepEqual((await round()).answers, answers);
    await $("original").tap();
    assert.equal(await card(), original);
    await $("revise").tap();
    await $("stops button").last().tap();
    await at(11);
    await $("options button").first().tap();
    await card();
    const edited = [...answers.slice(0, 11), "a"];
    assert.deepEqual((await round()).answers, edited);
    assert.equal(requests, 1);
    assert.equal(samples, 0);
    if (refresh) {
      // 服务端到期，刷新后不得沿用上一张图或擅自换为示例。
      await page.request.delete(root + "/" + tickets[0]);
      await page.reload();
      await $("newShot").waitFor();
      assert.equal(samples, 0);
      assert.deepEqual((await round()).answers, edited);
      await $("newShot").tap();
      await submit();
      await card();
      assert.equal(requests, 2);
      assert.deepEqual((await round()).answers, edited);
      assert.notEqual((await round()).ticket, tickets[0]);
      await $("restart").tap();
      await at(0);
      assert.equal(requests, 2);
      assert.deepEqual((await round()).answers, []);
      await $("help").tap();
      await $("forget").tap();
      await $("upload").waitFor();
      assert.equal(deletions, 2);
      assert(!(await round()).ticket);
      assert.equal(await $("looks img").count(), 0);
      assert.equal(await $("poster").getAttribute("src"), null);
      assert.equal(await $("previousPrint").getAttribute("src"), null);
    } else {
      phase = "failed";
      await $("swapPhoto").tap();
      await submit();
      await $("sampleInstead").waitFor();
      assert.equal(samples, 0);
      assert(await $("result").isHidden());
      assert.deepEqual((await round()).answers, edited);
      await $("sampleInstead").tap();
      await $("poster").waitFor();
      assert.equal(samples, 1);
      assert.equal(deletions, 2);
      assert.equal(requests, 2);
      assert(!(await round()).ticket);
      assert.deepEqual((await round()).answers, edited);
    }
    assert.deepEqual(error, []);
    console.log(
      engine.name(),
      "PASS",
      refresh
        ? "回执恢复、过期、换照、重测与清除"
        : "绘制失败、清除后自主切换示例",
      "两次授权，两次提交",
    );
  } finally {
    for (const id of tickets)
      await page.request.delete(root + "/" + id).catch(() => {});
    await browser.close();
  }
}
(async () => {
  for (const engine of [chromium, webkit]) {
    await test(engine);
    if (measure) await test(engine, "reduce");
  }
})().catch((e) => {
  console.error(e.stack.replace(/[a-f0-9]{32}/g, "[id]").slice(0, 950));
  process.exitCode = 1;
});
