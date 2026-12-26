// 无凭证并发回归。浏览器使用固定回执，印件来自本机示例服务。所有写请求都被拦截。
// 故意允许被中止的旧请求送达浏览器，验证响应归属，而非只验证 AbortController。
const assert = require("node:assert/strict");
const { chromium, webkit } = require("playwright");
const { spawn } = require("node:child_process");
const { once } = require("node:events");
const { createInterface } = require("node:readline");
const { readFile, mkdir, writeFile } = require("node:fs/promises");
const path = require("node:path");
const plan = require("../app/road/itinerary.js");
const archive = require("../app/road/proof-index.json");
const input = path.join(__dirname, "../app/road/examples/portrait-source.webp");
const reportDir = process.env.ROAD_REPORT;
const baseAnswers = archive.cases[0].answers;
const waitFor = async (predicate, note) => {
  const until = Date.now() + 12000;
  while (!predicate()) {
    if (Date.now() > until) throw Error("没有等到 " + note);
    await new Promise((r) => setTimeout(r, 30));
  }
};
async function run(engine, url) {
  const browser = await engine.launch();
  const logs = [],
    errors = [],
    requests = [],
    prints = [],
    checks = [];
  const shots = {},
    book = await (await fetch(url + "/studio-book")).json();
  assert(book.studio.consent.endsWith("browser-fixture"));
  let id = "",
    holdStage = false,
    holdStatus = false,
    stageRelease,
    statusRelease;
  let behavior = "drawing",
    unavailable = false,
    deleted = false,
    failDelete = false;
  let stageCounter = 0,
    statusCounter = 0,
    rejected = 0,
    removals = 0,
    seconds = 1800;
  const page = await browser.newPage({
    viewport: { width: engine === webkit ? 320 : 390, height: engine === webkit ? 568 : 844 },
    isMobile: true,
    hasTouch: true,
    reducedMotion: "reduce",
  });
  page.setDefaultTimeout(10000);
  const log = (label, data = {}) => {
    checks.push({ label, ...data });
    console.log(engine.name(), label);
  };
  const view = (id) => page.locator("#" + id);
  const click = (id) => view(id).click();
  const show = (id) => view(id).waitFor({ state: "visible" });
  const hide = (id) => view(id).waitFor({ state: "hidden" });
  const size = () => page.evaluate(() => document.documentElement.scrollWidth <= innerWidth);
  const select = async (i, v) => {
    await page.waitForFunction((i) => Number(document.querySelector("#num").textContent) === i + 1, i);
    await page.locator("#options button").nth("abc".indexOf(v)).click();
  };
  const answer = async (start, stop, code = baseAnswers) => {
    for (let i = start; i < stop; i++) await select(i, code[i]);
  };
  const snap = async (label) => {
    const data = await page.evaluate(() => {
      const id = (s) => document.getElementById(s);
      return {
        name: id("name").innerText,
        vehicle: id("vehicle").innerText,
        story: id("story").innerText,
        meaning: id("meaning").innerText,
        moments: id("moments").innerText,
        tip: id("tip").innerText,
        alt: id("poster").alt,
        trip: id("poster").dataset.trip,
        src: id("poster").src,
        layout: id("poster").dataset.format,
        actual: [id("poster").naturalWidth, id("poster").naturalHeight],
        save: id("save").download,
        href: id("save").getAttribute("href"),
        share: !id("share").hidden,
        canSave: !id("save").hasAttribute("aria-disabled"),
        canZoom: !id("enlarge").disabled,
        status: id("result").dataset.status,
        task: id("task").innerText,
      };
    });
    if (label && reportDir) {
      await page.screenshot({
        path: path.join(reportDir, engine.name() + "-" + label + ".jpg"),
        quality: 88,
        fullPage: true,
      });
      const { src, href, ...safe } = data;
      logs.push({ label, ...safe });
    }
    return data;
  };
  const saved = async (trip, layout = "journal", label) => {
    await page.waitForFunction(
      ([key, format]) => {
        const p = document.getElementById("poster");
        return (
          document.getElementById("result").dataset.status === "ready" &&
          p.dataset.trip === key &&
          p.dataset.format === format &&
          !p.hidden &&
          p.naturalWidth > 0 &&
          document.querySelector("#save[href]:not([aria-disabled])")
        );
      },
      [trip, layout],
    );
    assert(await size());
    const r = await snap(label);
    const [code, scene, look] = trip.split("-");
    assert.equal(r.name, book.profiles[code].title);
    assert.equal(r.vehicle, book.profiles[code].name);
    assert.equal(r.story, book.profiles[code].story);
    assert.equal(r.meaning, book.profiles[code].line);
    for (const t of [
      r.name,
      r.vehicle,
      book.locations[scene].place,
      book.outfits[look],
      layout === "social" ? "社交方图" : "旅行刊物",
    ]) {
      assert(r.save.includes(t), r.save + " 缺少 " + t);
      assert(r.alt.includes(t), r.alt + " 缺少 " + t);
    }
    assert(r.canSave && r.canZoom && r.src === r.href);
    assert.deepEqual(r.actual, layout === "social" ? [1252, 1252] : [1320, 1650]);
    return r;
  };
  const unchanged = async (prev, label, failed = false) => {
    const r = await snap(label);
    for (const key of [
      "trip",
      "name",
      "vehicle",
      "story",
      "meaning",
      "moments",
      "alt",
      "src",
      "layout",
      "actual",
    ])
      assert.deepEqual(r[key], prev[key], key);
    assert(r.tip.includes("上一张") && r.tip.includes(prev.tip.replace("上一张 · ", "")));
    if (failed) {
      assert(r.canSave && r.canZoom && r.href === prev.src && r.save === prev.save && r.share === prev.share);
      assert.equal(r.status, "previous");
    } else {
      assert(!r.canSave && !r.canZoom && !r.share && !r.href && !r.save);
      assert.equal(r.status, "printing");
    }
  };
  const download = async (expected) => {
    const promise = page.waitForEvent("download");
    await click("save");
    const d = await promise;
    assert.equal(d.suggestedFilename(), expected.save);
    const payload = await readFile(await d.path());
    assert(
      payload.equals(
        prints.findLast(
          (p) => p.file === expected.trip + (expected.layout === "social" ? "-social" : "") + ".png",
        ).bytes,
      ),
    );
  };
  const hold = (name, outcome = "ok") =>
    page.evaluate(
      ([name, outcome]) => {
        window.delay[name] = outcome;
      },
      [name, outcome],
    );
  const paused = (name) => page.waitForFunction((name) => typeof window.finish[name] === "function", name);
  const free = async (name) => {
    await page.evaluate((name) => window.finish[name](), name);
    await page.waitForFunction((name) => window.done.includes(name), name);
    await page.evaluate(() => new Promise((r) => requestAnimationFrame(() => requestAnimationFrame(r))));
  };
  const scene = async (code) => {
    await click("background");
    await page.locator('#swatches button[data-code="' + code + '"]').click();
  };
  const revise = async (i, a) => {
    await click("revise");
    await page.locator("#stops button").nth(i).click();
    await select(i, a);
  };
  const clear = async () => {
    await click("help");
    await click("forget");
    await click("accept");
    await show("home");
  };
  const upload = async (trigger) => {
    await click(trigger);
    await view("file").setInputFiles(input);
    await show("range");
    await page.locator("#range label").nth(1).click();
    await view("agree").check();
    await click("submit");
  };
  const sync = async () => {
    const n = statusCounter;
    await page.evaluate(() => window.dispatchEvent(new Event("online")));
    await waitFor(() => statusCounter > n, "只读查询");
  };
  page.on("pageerror", (e) => errors.push(e.message));
  await page.addInitScript(() => {
    window.delay = {};
    window.finish = {};
    window.done = [];
    window.sent = [];
    window.shareTest = "ok";
    // 模拟平台的四种能力，包括能力探测本身抛错。
    Object.defineProperty(navigator, "canShare", {
      configurable: true,
      value: (obj) => {
        if (window.shareTest === "throw") throw Error("not allowed");
        return window.shareTest !== "none" && obj.files.length === 1;
      },
    });
    Object.defineProperty(navigator, "share", {
      configurable: true,
      value: async (obj) => {
        if (window.shareTest === "cancel") throw new DOMException("cancel", "AbortError");
        if (window.shareTest === "blocked") throw new DOMException("blocked", "NotAllowedError");
        window.sent.push([obj.files[0].name, obj.files[0].size, obj.files[0].type]);
      },
    });
    const native = window.fetch.bind(window),
      timer = window.setTimeout.bind(window);
    // 只缩短目标请求的看门狗，保留原生 AbortSignal 和真实的图片解码。
    window.setTimeout = (fn, time, ...a) => timer(fn, window.fastTimeout === time ? 120 : time, ...a);
    window.fetch = async (url, options = {}) => {
      const name = String(url).split("/").pop(),
        spec = window.delay[name];
      if (!spec) return native(url, options);
      delete window.delay[name];
      if (spec === "timeout")
        return new Promise((_, reject) => {
          const fail = () => reject(new DOMException("timeout", "AbortError"));
          if (options.signal.aborted) fail();
          else options.signal.addEventListener("abort", fail, { once: true });
        });
      const r = await native(url, { ...options, signal: undefined });
      const body = await r.blob();
      await new Promise((resolve) => (window.finish[name] = resolve));
      delete window.finish[name];
      window.done.push(name);
      if (spec === "sample") return native("/road/print/" + name);
      if (spec === "error") return new Response("busy", { status: 503 });
      if (spec === "gone") return new Response("", { status: 404 });
      return new Response(body, {
        status: r.status,
        headers: { "Content-Type": r.headers.get("Content-Type") },
      });
    };
  });
  await page.route("**/*", async (route) => {
    const req = route.request(),
      u = req.url(),
      method = req.method();
    if (/^(blob:|data:)/.test(u)) return route.continue();
    if (!u.startsWith(url)) {
      errors.push("外部请求");
      return route.abort();
    }
    const sub = u.slice(url.length);
    const reply = (status, json) => route.fulfill({ status, json }).catch(() => {});
    const receipt = () => ({ id, remaining: 7, seconds_left: seconds, shots: structuredClone(shots) });
    if (unavailable && sub === "/studio-book") return reply(503, { error: "unavailable" });
    if (method === "POST" && sub === "/films") {
      stageCounter++;
      id = req.postDataJSON().request_id;
      deleted = false;
      for (const code of Object.keys(shots)) delete shots[code];
      const response = receipt();
      if (holdStage) await new Promise((resolve) => (stageRelease = resolve));
      return reply(201, response);
    }
    if (method === "DELETE" && sub === "/films/" + id) {
      if (failDelete) {
        rejected++;
        return reply(503, { error: "delete failed" });
      }
      deleted = true;
      removals++;
      return reply(200, { removed: true });
    }
    if (method === "POST" && sub === "/films/" + id + "/draw") {
      const { look, request_id } = req.postDataJSON();
      requests.push(look);
      if (behavior === "unknown") return route.abort("connectionreset");
      shots[look] = { id: request_id, stage: behavior, error: "" };
      return reply(202, receipt());
    }
    if (method !== "GET") {
      errors.push("多余写操作");
      return route.abort();
    }
    if (sub.startsWith("/films/") && sub === "/films/" + id) {
      statusCounter++;
      const response = receipt();
      if (holdStatus) await new Promise((resolve) => (statusRelease = resolve));
      return reply(200, response);
    }
    if (sub.startsWith("/films/") && sub.endsWith(".webp"))
      return route.fulfill({ response: await page.request.get(url + "/issue/" + sub.split("/").pop()) });
    if ((sub.startsWith("/print/") || sub.startsWith("/films/")) && sub.endsWith(".png")) {
      const file = sub.split("/").pop();
      const source = sub.startsWith("/films/")
        ? new URL("/fixture/" + file, url).href
        : url + "/print/" + file;
      const r = await page.request.get(source);
      assert.equal(r.status(), 200);
      const bytes = await r.body();
      prints.push({ file, bytes });
      return route.fulfill({ response: r }).catch(() => {});
    }
    if (sub.startsWith("/films/")) {
      errors.push("异常状态查询");
      return route.abort();
    }
    return route.continue();
  });
  try {
    unavailable = true;
    await page.goto(url);
    await show("loading");
    await page.locator("#loading button").waitFor();
    assert.equal(requests.length, 0);
    unavailable = false;
    await page.locator("#loading button").click();
    await show("home");
    log("服务不可用，显式重新连接");

    holdStage = true;
    await upload("upload");
    await waitFor(() => stageRelease, "选照延迟");
    await click("cancel");
    await hide("studio");
    await waitFor(() => deleted, "不等待回执即可取消");
    holdStage = false;
    stageRelease();
    await waitFor(() => removals === 2, "迟到后补清");
    await show("home");
    assert.equal(requests.length, 0);
    assert.equal(await view("selfie").getAttribute("src"), null);
    log("取消选照，迟到的本机回执清除且不绘制");

    await upload("upload");
    await show("quiz");
    await answer(0, 3);
    await waitFor(() => requests.length === 1, "第 3 题固定回执");
    assert.deepEqual(requests, ["F6"]);
    for (const n of [4, 3, 2]) {
      await page.waitForFunction((n) => Number(document.getElementById("num").textContent) === n, n);
      await click("back");
    }
    await answer(0, 12, "b" + baseAnswers.slice(1));
    await show("waiting");
    assert.equal(prints.length, 0);
    assert.equal(await view("titleWait").innerText(), book.profiles.m08.title);
    assert.deepEqual(requests, ["F6"]);
    shots.F6.stage = "ready";
    await sync();
    const retained = await saved("m08-B18-F6", "journal", "01-retained");
    assert(!retained.save.includes("示例"));
    assert(retained.task.includes(book.outfits.F10) && retained.task.includes(book.outfits.F6));
    await click("retrieve");
    await show("confirm");
    assert((await view("confirmText").innerText()).includes("预留"));
    await click("decline");
    await click("retain");
    await hide("retain");
    assert((await view("task").innerText()).includes("免费沿用"));
    await page.reload();
    await saved("m08-B18-F6");
    assert.deepEqual(requests, ["F6"]);
    log("极速交卷，第三题 F6 后改第一题推荐 F10，拒绝补画可免费沿用并刷新", { requests: [...requests] });

    await hold("g09-B11-F6.png");
    const old = await snap();
    await revise(0, "a");
    await paused("g09-B11-F6.png");
    await unchanged(old, "02-old");
    await free("g09-B11-F6.png");
    const g9 = await saved("g09-B11-F6", "journal", "03-g9");
    assert(g9.share);
    await download(g9);
    log("改答切换车型和称号，冲印期间保留整套上张信息且无导出链接");

    await hold("g09-B15-F6.png", "error");
    await hold("g09-B20-F6.png");
    await scene("B15");
    await paused("g09-B15-F6.png");
    await unchanged(g9);
    await scene("B20");
    await paused("g09-B20-F6.png");
    await unchanged(g9, "04-rapid");
    await free("g09-B20-F6.png");
    const c = await saved("g09-B20-F6");
    await free("g09-B15-F6.png");
    await saved("g09-B20-F6");
    assert.equal((await snap()).src, c.src);
    await hold("g09-B18-F6.png");
    await scene("B18");
    await paused("g09-B18-F6.png");
    await scene("B22");
    const last = await saved("g09-B22-F6");
    await free("g09-B18-F6.png");
    assert.equal((await snap()).src, last.src);
    log("A→B→C，B 的成功与失败回包均不能覆盖 C");

    await hold("g09-B11-F6.png", "error");
    await scene("B11");
    await paused("g09-B11-F6.png");
    await free("g09-B11-F6.png");
    await show("retrieve");
    await unchanged(last, "05-failed", true);
    await download(last);
    await click("share");
    assert.equal((await page.evaluate(() => window.sent[0]))[0], last.save);
    await click("retrieve");
    await saved("g09-B11-F6");
    const beforeEdit = await snap();
    await hold("m08-B18-F6.png", "error");
    await revise(0, "b");
    await paused("m08-B18-F6.png");
    await unchanged(beforeEdit);
    await free("m08-B18-F6.png");
    await show("retrieve");
    await unchanged(beforeEdit, "06-car-failed", true);
    await click("retrieve");
    await saved("m08-B18-F6");
    log("换景和跨车型失败均回退，重印只合成；下载文件与回包逐字节一致");
    const prior = await snap();
    await hold("m08-B11-F6.png", "sample");
    await scene("B11");
    await paused("m08-B11-F6.png");
    await free("m08-B11-F6.png");
    await show("retrieve");
    await unchanged(prior, "06-guest-block", true);
    await scene("B18");
    await saved("m08-B18-F6");
    log("同尺寸、同车型和造型的示例图冒入本人通道被拒收");

    await page.evaluate(() => (window.fastTimeout = 25000));
    await hold("m08-B18-F6-social.png", "timeout");
    await click("social");
    await show("retrieve");
    assert((await view("task").innerText()).includes("超时"));
    assert.equal((await snap()).layout, "journal");
    await page.evaluate(() => {
      window.fastTimeout = 0;
      window.shareTest = "throw";
    });
    await click("retrieve");
    const square = await saved("m08-B18-F6", "social", "07-square");
    assert(!square.share);
    await show("fallback");
    await download(square);
    await click("fallback");
    await show("captureHint");
    const full = await view("detail").evaluate(async (e) => {
      await e.decode();
      const b = e.getBoundingClientRect();
      return {
        match: e.currentSrc === document.querySelector("#save").href,
        x: b.left,
        y: b.top,
        right: innerWidth - b.right,
        bottom: innerHeight - b.bottom,
      };
    });
    assert(full.match && Math.min(full.x, full.y, full.right, full.bottom) >= 0, JSON.stringify(full));
    await click("closeView");
    await click("enlarge");
    await show("largeView");
    await page.waitForFunction(() => document.getElementById("detail").naturalWidth === 1252);
    assert(await view("detail").evaluate((e) => Math.abs(e.width - e.height) < 2));
    await click("closeView");
    await page.evaluate(() => (window.shareTest = "none"));
    await click("journal");
    assert(!(await saved("m08-B18-F6")).share);
    await page.evaluate(() => (window.shareTest = "blocked"));
    await click("social");
    assert((await saved("m08-B18-F6", "social")).share);
    await click("share");
    await show("fallback");
    await show("toast");
    await page.evaluate(() => (window.shareTest = "ok"));
    await click("share");
    const sent = await page.evaluate(() => window.sent.at(-1));
    assert.deepEqual(sent, [square.save, prints.at(-1).bytes.length, "image/png"]);
    assert.deepEqual(requests, ["F6"]);
    log("超时手动重印，能力探测报错、无文件分享、系统拒绝和模拟成功，方图原尺寸下载");

    await hold("m08-B11-F6-social.png", "gone");
    await scene("B11");
    await paused("m08-B11-F6-social.png");
    holdStatus = true;
    await sync();
    await waitFor(() => statusRelease, "延迟状态");
    failDelete = true;
    await clear();
    await waitFor(() => rejected === 1, "故障清除");
    holdStatus = false;
    statusRelease();
    await free("m08-B11-F6-social.png");
    await show("home");
    assert.equal(await view("poster").getAttribute("src"), null);
    assert.equal(await view("save").getAttribute("href"), null);
    failDelete = false;
    await page.evaluate(() => window.dispatchEvent(new Event("online")));
    await waitFor(() => deleted, "联网补清");
    await page.reload();
    await show("home");
    assert.deepEqual(requests, ["F6"]);
    log("清除后旧状态及延迟 404 无效，删除失败联网仅补清");

    await click("start");
    await answer(0, 12);
    await show("later");
    const n = stageCounter;
    await click("later");
    await click("cancel");
    await show("later");
    assert.equal(n, stageCounter);
    assert(!(await view("poster").isVisible()));
    await click("guest");
    const example = await saved("g09-B11-F6");
    assert(example.alt.startsWith("示例") && example.save.includes("示例"));
    behavior = "unknown";
    await upload("addPhoto");
    await show("notice");
    await page.waitForFunction(() => document.querySelector("#task").textContent.includes("未找到"));
    assert((await view("poster").isHidden()) && !(await view("save").getAttribute("href")));
    const count = requests.length;
    await click("retrieve");
    await sync();
    await page.reload();
    await show("notice");
    assert.equal(requests.length, count);
    assert.equal(await view("retrieve").innerText(), "查询绘制进度");
    await page.evaluate(() => (window.fastTimeout = 22000));
    await hold(id, "timeout");
    await click("retrieve");
    await page.waitForFunction(() => document.querySelector("#task").textContent.includes("查不到"));
    await page.evaluate(() => (window.fastTimeout = 0));
    await sync();
    assert.equal(requests.length, count);
    await click("guest");
    await saved("g09-B11-F6");
    assert((await view("task").innerText()).includes("示例人物"));
    assert.equal(await view("retrieve").innerText(), "查询绘制进度");
    await click("retrieve");
    assert.equal(requests.length, count);
    log("后传空缺、用户主动看示例、未知提交、状态超时和刷新均无自动重画");

    await clear();
    await click("start");
    await answer(0, 12);
    await show("later");
    behavior = "ready";
    await upload("later");
    const mine = await saved("g09-B11-F6");
    assert(!mine.alt.includes("示例"));
    await hold("g09-B15-F6.png");
    await scene("B15");
    await paused("g09-B15-F6.png");
    await clear();
    await free("g09-B15-F6.png");
    await show("home");
    assert.equal(await view("poster").getAttribute("src"), null);
    assert.equal(await view("detail").getAttribute("src"), null);
    assert.equal(await view("save").getAttribute("download"), null);
    assert.deepEqual(requests, ["F6", "F6", "F6"]);
    log("后传完成，清除后迟到的成功印件不复现");
    await click("start");
    await answer(0, 12);
    await show("later");
    await upload("later");
    await saved("g09-B11-F6");
    await click("enlarge");
    await show("largeView");
    seconds = 0;
    await sync();
    await hide("largeView");
    await show("later");
    assert.equal(await view("poster").getAttribute("src"), null);
    assert.equal(await view("detail").getAttribute("src"), null);
    assert.equal(await view("save").getAttribute("href"), null);
    assert((await view("task").innerText()).includes("到期"));
    assert.equal(requests.length, 4);
    log("本机暂存到期，大图和保存链接同步清除，保留答卷");
    assert.deepEqual(errors, []);
    return {
      engine: engine.name(),
      checks,
      logs,
      stubbedReceipts: requests,
      modelCalls: 0,
      nonLocalRequests: 0,
    };
  } finally {
    await browser.close();
  }
}

(async () => {
  if (reportDir) await mkdir(reportDir, { recursive: true });
  for (const item of archive.cases) {
    assert(/^[abc]{12}$/.test(item.answers));
    assert(item.trip.endsWith(item.cut + item.trip.split("-")[2].slice(1)));
  }
  const env = { ...process.env };
  for (const k in env) if (/ARK|HIMA_|CLOUD|TOKEN|KEY/.test(k)) delete env[k];
  const fixture = spawn(process.env.PYTHON || "python", ["-B", path.join(__dirname, "road_ark_fixture.py")], {
    cwd: path.join(__dirname, ".."),
    env,
    stdio: ["ignore", "pipe", "inherit"],
  });
  try {
    const line = createInterface({ input: fixture.stdout });
    const [port] = await once(line, "line", { signal: AbortSignal.timeout(15000) });
    line.close();
    assert(/^[0-9]+$/.test(port));
    const url = "http://127.0.0.1:" + port + "/road";
    const book = await (await fetch(url + "/studio-book")).json();
    for (const item of archive.cases) {
      const m = plan.describe(book, [...item.answers], item.cut);
      assert.equal([m.rank.profile, m.rank.scene, m.rank.look].join("-"), item.trip);
      assert(m.hits.length >= 2 && m.evidence.every((v) => v.code === item.answers[v.n - 1]));
    }
    for (const e of [chromium, webkit]) {
      const results = await run(e, url);
      if (reportDir)
        await writeFile(path.join(reportDir, e.name() + ".json"), JSON.stringify(results, null, 2));
    }
  } finally {
    fixture.kill();
  }
})().catch((e) => {
  console.error(e);
  process.exitCode = 1;
});
