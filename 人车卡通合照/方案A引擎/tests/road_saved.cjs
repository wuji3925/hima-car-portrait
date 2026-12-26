// 只读实测，数据源只能是本机第四期的留存样片服务。保存文件与自然解码后呈现的 PNG 逐字节核对。
const { chromium, webkit } = require("playwright");
const assert = require("node:assert/strict");
const fs = require("node:fs/promises");
const path = require("node:path");
const { createHash } = require("node:crypto");
const cases = require("../app/road/proof-index.json").cases;
const port = Number(process.env.HIMA_ROAD_PORT || 8897);
const report = process.env.ROAD_REPORT;
assert(Number.isInteger(port) && port > 0 && port < 65536);
const base = "http://127.0.0.1:" + port + "/road";
async function run(engine) {
  const browser = await engine.launch();
  try {
    const kind = engine.name(),
      width = engine === webkit ? 320 : 390,
      height = width === 320 ? 568 : 844;
    const page = await browser.newPage({
      viewport: { width, height },
      isMobile: true,
      hasTouch: true,
      reducedMotion: "reduce",
    });
    page.setDefaultTimeout(12000);
    const fails = [],
      results = [],
      images = new Map();
    page.on("response", (response) => {
      if (response.ok() && response.url().endsWith(".png")) {
        images.set(
          response.url().split("/").pop(),
          response
            .body()
            .then((data) => createHash("sha256").update(data).digest("hex"))
            .catch(() => ""),
        );
      }
    });
    page.on("pageerror", (e) => fails.push(e.message));
    await page.route("**/*", (route) => {
      const req = route.request(),
        url = req.url();
      if (
        req.method() !== "GET" ||
        !(url.startsWith(base) || url.startsWith("blob:" + base.slice(0, -5))) ||
        /\/films|\/portraits/.test(url)
      ) {
        fails.push(req.method() + " " + url);
        return route.abort();
      }
      return route.continue();
    });
    const take = async (name) => {
      if (report) await page.screenshot({ path: path.join(report, kind + "-" + name + ".png") });
    };
    const ready = async (layout, trip) => {
      await page.waitForFunction(
        ([layout, trip]) => {
          const el = document.getElementById("poster");
          return (
            el.complete &&
            el.dataset.format === layout &&
            (!trip || el.dataset.trip === trip) &&
            document.querySelector("#save[href]") &&
            document.querySelector("#result").dataset.status === "ready"
          );
        },
        [layout, trip],
      );
      await page.evaluate(async () => {
        await document.fonts.ready;
        await document.querySelector("#poster").decode();
        window.scrollTo(0, 0);
        await new Promise((resolve) => requestAnimationFrame(() => requestAnimationFrame(resolve)));
      });
      assert(
        await page.evaluate(
          () =>
            document.documentElement.scrollWidth <= innerWidth &&
            !document.querySelector("#save").download.includes("undefined"),
        ),
      );
    };
    await page.goto(base);
    await page.waitForSelector("#caseLinks button");
    await take("home");
    assert(await page.locator("#start").isHidden());
    await page.click("#upload");
    for (const [i, a] of [...cases[0].answers].entries()) {
      await page.waitForFunction((i) => Number(document.querySelector("#num").textContent) === i + 1, i);
      if (i >= 10) await take("q" + (i + 1));
      await page.locator("#options button").nth("abc".indexOf(a)).click();
    }
    await ready("journal");
    await page.click("#background");
    await page.locator("#swatches button:not([aria-pressed=true]):not(:disabled)").last().click();
    await ready("journal");
    await page.click("#stylist");
    await page.locator("#swatches button:not([aria-pressed=true]):not(:disabled)").last().click();
    await ready("journal");
    for (const [i, c] of cases.entries()) {
      await page.goto(base + "?case=" + c.trip);
      const order = String(i + 1).padStart(2, "0");
      for (const layout of ["journal", "social"]) {
        if (layout === "social") await page.click("#social");
        await ready(layout, c.trip);
        const row = await page.evaluate(async () => {
          const img = document.getElementById("poster"),
            save = document.getElementById("save");
          await img.decode();
          return {
            src: img.src === save.href,
            name: save.download,
            alt: img.alt,
            w: img.naturalWidth,
            h: img.naturalHeight,
            trip: img.dataset.trip,
          };
        });
        assert(row.src && row.name.includes("示例") && row.alt.startsWith("示例"));
        const saveBox = await page.locator("#save").boundingBox();
        assert(saveBox.y + saveBox.height <= height, JSON.stringify({ kind, layout, saveBox }));
        assert.deepEqual([row.w, row.h], layout === "journal" ? [1320, 1650] : [1252, 1252]);
        const name = order + "-" + layout;
        await take(name);
        const pending = page.waitForEvent("download");
        await page.click("#save");
        const file = await pending;
        assert.equal(file.suggestedFilename(), row.name);
        const bytes = await fs.readFile(await file.path());
        assert.equal(row.trip, c.trip);
        row.hash = await images.get(c.trip + (layout === "social" ? "-social" : "") + ".png");
        assert.equal(row.hash, createHash("sha256").update(bytes).digest("hex"));
        if (report && kind === "chromium")
          await fs.writeFile(path.join(report, "print-" + name + ".png"), bytes);
        results.push({ trip: c.trip, layout, name: row.name, hash: row.hash, bytes: bytes.length });
        await page.click("#fallback");
        await page.locator("#captureHint").waitFor();
        assert(
          await page.locator("#detail").evaluate(async (img) => {
            await img.decode();
            const rect = img.getBoundingClientRect();
            return (
              rect.bottom <= innerHeight &&
              rect.right <= innerWidth &&
              rect.top >= 0 &&
              rect.left >= 0 &&
              img.src === document.querySelector("#poster").src &&
              getComputedStyle(img).objectFit === "contain"
            );
          }),
        );
        await page.click("#closeView");
      }
      await page.click("#why summary");
      await page.locator("#traces").waitFor();
      assert((await page.locator("#traces").innerText()).includes("第 "));
    }
    assert.deepEqual(fails, []);
    if (report)
      await fs.writeFile(
        path.join(report, kind + ".json"),
        JSON.stringify({ kind, width, height, results, fails }, null, 2),
      );
    console.log(
      kind,
      width + "×" + height,
      "12 题、换景试装、四例两版下载与留存",
      results.length,
      "次，本机只读",
    );
  } finally {
    await browser.close();
  }
}
(async () => {
  const book = await (await fetch(base + "/studio-book")).json();
  assert(book.studio.proof && book.studio.remaining === 0 && book.studio.consent === null);
  assert.deepEqual(book.studio.cases, cases);
  if (report) await fs.mkdir(report, { recursive: true });
  for (const engine of [chromium, webkit]) await run(engine);
})().catch((e) => {
  console.error(e);
  process.exitCode = 1;
});
