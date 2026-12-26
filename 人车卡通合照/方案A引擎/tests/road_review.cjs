// 只读核对审片页，包括直接双击、浏览器下载和小屏可用性。不会跟随外部车型链接。
const assert = require("node:assert/strict");
const path = require("node:path");
const { pathToFileURL, fileURLToPath } = require("node:url");
const fs = require("node:fs/promises");
const { chromium, webkit } = require("playwright");
const archive = require("../app/road/proof-index.json").cases;
const port = Number(process.env.HIMA_ROAD_PORT || 8897);
assert(Number.isInteger(port) && port > 0 && port < 65536);
const home = "http://127.0.0.1:" + port + "/road";
const dir = process.env.ROAD_REVIEW;
const base = dir ? pathToFileURL(path.resolve(dir) + path.sep).href : home + "/review/";
const start = base + (dir ? "index.html" : "");
async function run(engine, width, height) {
  const browser = await engine.launch();
  try {
    const page = await browser.newPage({
      viewport: { width, height },
      isMobile: width < 600,
      hasTouch: width < 600,
    });
    page.setDefaultTimeout(8000);
    const bad = [];
    page.on("pageerror", (e) => bad.push(e.message));
    page.on("response", (r) => {
      if (!r.ok() && r.status() !== 304) bad.push(r.url() + " " + r.status());
    });
    page.on("console", (m) => {
      if (m.type() === "error") bad.push(m.text());
    });
    await page.route("**/*", (route) => {
      const r = route.request(),
        url = r.url();
      if (
        r.method() === "GET" &&
        (url.startsWith(base) || url.startsWith("blob:") || url.startsWith("data:"))
      )
        return route.continue();
      bad.push(r.method() + " " + url);
      return route.abort();
    });
    const v = (s) => page.locator(s);
    const click = async (s) => v(s).click();
    const shot = async (label) => {
      await page.evaluate(async () => {
        await document.fonts.ready;
        await Promise.all([...document.images].filter((i) => i.hasAttribute("src")).map((i) => i.decode()));
      });
      const check = await page.evaluate(() => ({
        overflow: document.documentElement.scrollWidth - innerWidth,
        missing: /undefined|NaN|\[object Object\]/.test(document.querySelector("#review").innerText),
      }));
      assert.deepEqual(check, { overflow: 0, missing: false }, label + JSON.stringify(check));
      // WebKit 的自动截图工具会临时注入样式，严格 CSP 会拒绝。通过 file: 截图，HTTP 单独验交互与 CSP。
      if (process.env.ROAD_SHOTS && label && (dir || engine !== webkit)) {
        await page.screenshot({
          path: path.join(process.env.ROAD_SHOTS, label + "-" + width + ".jpg"),
          quality: 90,
          fullPage: true,
        });
      }
    };
    const load = async (group, i) => {
      await page.goto(start + "#" + group + "/" + i);
      await v("#review[data-mode=" + group + "]").waitFor();
      if (group !== "checks") await v('#rail a[aria-current][href="#' + group + "/" + i + '"]').waitFor();
    };
    const save = async (s) => {
      if (dir && s !== "#write") {
        // file: 路径下浏览器不保证支持 <a download>。核对打开的真实文件及源 PNG。
        const name = await v(s).getAttribute("data-name");
        const target = await v(s).evaluate((a) => a.href);
        assert(target.startsWith(base + "art/"));
        await click(s);
        await v("#lightbox").waitFor();
        assert.equal(
          await v("#large").evaluate(async (i) => {
            await i.decode();
            return i.src;
          }),
          target,
        );
        await click("#exit");
        return { name, buffer: await fs.readFile(fileURLToPath(target)) };
      }
      const down = page.waitForEvent("download");
      await click(s);
      const d = await down;
      return { name: d.suggestedFilename(), buffer: await fs.readFile(await d.path()) };
    };
    await load("blind", 1);
    const order = [];
    for (let i = 1; i <= 4; i++) {
      await load("blind", i);
      assert.equal(await v(".vote").count(), 8);
      assert.equal(await v(".pairs figure").count(), 3);
      assert(!/整人版|头像拼接|旧版/.test(await v(".pairs").innerText()));
      order.push(await v(".pairs .layer").first().getAttribute("data-zoom"));
      await shot("blind-" + i);
      for (const step of ["body", "wide", "face"]) {
        await click('[data-key="' + step + '"]');
        await shot();
      }
      await v(".pairs .layer").first().click();
      await v("#lightbox").waitFor();
      await click("#scale");
      await click("#exit");
      const before = (i - 1) * 8;
      for (let j = 0; j < 8; j++) await click('[data-vote="' + j + "-" + (j % 4) + '"]');
      assert.equal(await v("#voted").innerText(), String(before + 8));
      await v("#remarks").fill("第" + i + "组 · 衣领 <b>与视线</b>");
      await page.reload();
      assert.equal(await v("#voted").innerText(), String(before + 8));
      assert.equal(await v(".pairs .layer").first().getAttribute("data-zoom"), order.at(-1));
      await click("#reveal");
      await v(".findings").waitFor();
      assert.equal(await v(".observations h3").count(), 8);
      assert.equal(await v(".vote button:not(:disabled)").count(), 0);
      await shot("reveal-" + i);
    }
    assert.equal(order.filter((k) => k.includes("two")).length, 2);
    const ballot = JSON.parse((await save("#write")).buffer.toString("utf8"));
    assert.equal(ballot.评价.length, 4);
    assert(ballot.评价.every((r) => r.已揭晓 && r.评语.includes("<b>") && Object.keys(r.评价).length === 8));
    page.once("dialog", (d) => d.accept());
    await click("#resetVote");
    assert.equal(await v("#voted").innerText(), "24");
    for (const [idx, c] of archive.entries()) {
      const i = idx + 1;
      await load("matches", i);
      assert.equal(await v(".stage").count(), 5);
      assert.equal(await v(".clues p").count(), [4, 2, 3, 3][idx]);
      assert((await v(".sourceLink").getAttribute("href")).startsWith("https://"));
      assert((await v("#tabsRight a").getAttribute("href")).endsWith("?case=" + c.trip));
      await shot("matches-" + i);
      await click("#sheet summary");
      assert.equal(await v(".answerLog li").count(), 12);
      assert((await v("#sheet details").innerText()).includes(c.answers.toUpperCase()));
      await load("prints", i);
      for (const medium of ["paper", "chromium", "webkit"]) {
        await click('[data-key="' + medium + '"]');
        await shot("prints-" + i + "-" + medium);
        if (medium === "paper" || i === 4) {
          for (const [index, w] of [1320, 1252].entries()) {
            const { buffer, name } = await save("#printPair article:nth-child(" + (index + 1) + ") a.link");
            assert(name.includes("虚构示例"));
            assert.equal(buffer.readUInt32BE(16), w);
            assert.equal(buffer.readUInt32BE(20), index === 0 ? 1650 : 1252);
            assert(buffer.includes(Buffer.from("AIGC_Label")) && buffer.includes(Buffer.from(c.trip)));
          }
        }
      }
      await load("fit", i);
      assert.equal(await v(".cast figure").count(), 16);
      await shot("fit-" + i);
    }
    await load("checks", 1);
    assert((await v(".testList>div").count()) >= 12);
    await shot("checks");
    assert.deepEqual(bad, []);
    console.log(
      engine.name(),
      width,
      height,
      dir ? "file" : "http",
      "四人八维盲评、导出、重评、四份匹配、两版原图与视口、十二层、故障页通过",
    );
  } finally {
    await browser.close();
  }
}
(async () => {
  if (process.env.ROAD_SHOTS) await fs.mkdir(process.env.ROAD_SHOTS, { recursive: true });
  if (!dir) {
    const data = await (await fetch(home + "/studio-book")).json();
    assert(data.studio.proof && data.studio.review);
    for (const suffix of [
      "/films",
      "/portraits",
      "/review/files.json",
      "/review/data.json",
      "/review/.env",
      "/review/art/%2fconfig.png",
      "/review/art/example.jpg",
    ]) {
      assert.equal((await fetch(home + suffix)).status, 404, suffix);
    }
  }
  await run(chromium, 1320, 960);
  await run(webkit, 320, 568);
})().catch((e) => {
  console.error(e);
  process.exitCode = 1;
});
