// 只启动无凭证的回归夹具。所有照片、任务、状态都在浏览器测试中拦截。
// 真实的 /road/print/ 对试装素材执行构图与 QA。网络请求仅限本机 GET。
const { chromium, webkit } = require("playwright");
const { spawn } = require("node:child_process");
const { createInterface } = require("node:readline");
const { once } = require("node:events");
const assert = require("node:assert/strict");
const path = require("node:path");
const input = path.join(__dirname, "../app/road/examples/portrait-source.webp");
async function play(engine, port) {
  const browser = await engine.launch();
  const base = "http://127.0.0.1:" + port + "/road";
  try {
    const mobile = engine === webkit;
    const page = await browser.newPage({
      viewport: mobile ? { width: 320, height: 568 } : { width: 390, height: 844 },
      hasTouch: true,
      isMobile: true,
      reducedMotion: "reduce",
    });
    page.setDefaultTimeout(12000);
    const errors = [],
      draws = [],
      uploads = [],
      prints = [],
      assets = [];
    let photo,
      failPrint = false,
      expire = false,
      progress = "drawing",
      dropped = false,
      completed = 0,
      offline = false,
      denyUpload = false;
    const pictures = {};
    const el = (sel) => page.locator(sel);
    const key = (id) => el("#" + id);
    const press = (id) => key(id).click();
    const size = async () =>
      assert(await page.evaluate(() => document.body.scrollWidth <= window.innerWidth));
    const visible = async (id) => key(id).waitFor({ state: "visible" });
    const closed = async (id) => key(id).waitFor({ state: "hidden" });
    const shot = () => ({ id: photo, shots: pictures, seconds_left: 1800, remaining: 5 - draws.length });
    page.on("pageerror", (e) => errors.push(e.message));
    await page.route("**/*", async (route) => {
      const req = route.request(),
        url = req.url(),
        method = req.method();
      if (url.startsWith("blob:") || url.startsWith("data:")) return route.continue();
      if (!url.startsWith(base)) {
        errors.push("非本机请求");
        return route.abort();
      }
      const rest = url.slice(base.length);
      const reply = (status, json) => route.fulfill({ status, json });
      if (method !== "GET") {
        if (req.headers()["x-road-action"] !== "studio") errors.push("缺少确认头");
        if (method === "POST" && rest === "/films") {
          const data = req.postDataJSON();
          assert.deepEqual(Object.keys(data).sort(), ["consent", "image", "request_id"]);
          assert(data.image.startsWith("data:image/jpeg;base64,"));
          assert(data.consent.endsWith("browser-fixture"));
          if (denyUpload) return reply(422, { error: "没看清你的脸" });
          uploads.push(data.request_id);
          photo = data.request_id;
          for (const key of Object.keys(pictures)) delete pictures[key];
          expire = false;
          return reply(201, shot());
        }
        if (method === "POST" && rest === "/films/" + photo + "/draw") {
          const data = req.postDataJSON();
          assert.deepEqual(Object.keys(data).sort(), ["consent", "look", "request_id"]);
          draws.push(data.look);
          pictures[data.look] = { stage: progress, id: data.request_id, error: "" };
          if (!dropped) {
            dropped = true;
            return route.abort("connectionreset");
          }
          return reply(202, shot());
        }
        if (method === "DELETE" && rest === "/films/" + photo) {
          completed++;
          expire = true;
          return reply(200, { removed: true });
        }
        errors.push("意外写操作");
        return route.abort();
      }
      if (rest.startsWith("/films/")) {
        if (expire) return reply(404, { error: "已到期" });
        if (offline) return route.abort("internetdisconnected");
        if (rest.endsWith(photo)) {
          for (const p of Object.values(pictures)) {
            if (p.stage === "drawing") {
              p.stage = progress;
              if (progress === "failed") p.error = "本次画面未通过检查";
            }
          }
          return reply(200, shot());
        }
        const name = rest.split("/").pop();
        if (name.endsWith(".png")) {
          prints.push(name);
          if (failPrint) {
            failPrint = false;
            return reply(503, { error: "测试中断" });
          }
          return route.fulfill({ response: await page.request.get(new URL("/fixture/" + name, base).href) });
        }
        assets.push(name);
        return route.fulfill({ response: await page.request.get(base + "/issue/" + name) });
      }
      if (/^\/issue\/[FM]/.test(rest) || /^\/print\//.test(rest)) assets.push(rest);
      return route.continue();
    });
    const open = async () => {
      await page.goto(base);
      await visible("home");
      await size();
    };
    async function upload(id, fail = false) {
      await press(id);
      await key("file").setInputFiles(input);
      await page.waitForFunction(
        () => !document.getElementById("range").hidden || !document.getElementById("warning").hidden,
      );
      if (!(await key("range").isVisible()))
        throw Error("未通过选照 " + (await key("warning").textContent()) + " " + JSON.stringify(errors));
      await visible("range");
      assert(await key("submit").isDisabled());
      await el("#range label:nth-child(2)").click();
      assert(await key("submit").isDisabled());
      await key("agree").check();
      if (fail) {
        denyUpload = true;
        await press("submit");
        await visible("warning");
        assert.equal(draws.length, 0);
        assert.equal(uploads.length, 0);
        denyUpload = false;
        await key("agree").check();
      }
      await press("submit");
      await closed("studio");
      assert(!(await key("selfie").getAttribute("src")));
    }
    async function select(i, code) {
      await page
        .waitForFunction((n) => Number(document.querySelector("#num").textContent) === n, i + 1)
        .catch(async () => {
          throw Error(
            "未进入第 " + (i + 1) + " 题。当前 " + (await key("num").textContent()) + " " + errors.join(),
          );
        });
      assert.equal(await el("#options img").count(), 0);
      if (i > 9) assert(!/裙|蹲拍|服装|场景|衣服|造型|穿搭|取景/.test(await key("options").innerText()));
      await size();
      await el(".answer").nth("abc".indexOf(code)).click();
    }
    const saved = async () => {
      await el("#save[href]:not([aria-disabled])").waitFor();
      await visible("poster");
      await page.waitForFunction(() => document.getElementById("poster").naturalWidth === 1320);
      await size();
    };
    const answer = "aababaaaaaaa";
    await open();
    await upload("upload", true);
    assert.equal(draws.length, 0);
    assert.equal(uploads.length, 1);
    for (let i = 0; i < 12; i++) {
      if (i === 2) assert.equal(draws.length, 0);
      if (i === 4) {
        assert.deepEqual(draws, ["F6"]);
        await page.waitForFunction(() => document.getElementById("num").textContent === "05");
        await press("back");
        await select(3, "a");
        await page.waitForFunction(() => document.getElementById("num").textContent === "05");
        await page.reload();
      }
      if (i === 7) {
        await page.waitForFunction(() => document.getElementById("num").textContent === "08");
        progress = "ready";
        await page.reload();
        await visible("quiz");
        assert(
          !JSON.stringify(await page.evaluate(() => Object.values(sessionStorage))).includes("base64"),
        );
      }
      assert.equal(prints.length + assets.length, 0);
      await select(i, answer[i]);
    }
    await saved();
    assert.equal(prints[0], "g09-B11-F6.png");
    const original = await key("poster").getAttribute("alt");
    await press("enlarge");
    await visible("largeView");
    await page.waitForFunction(() => document.getElementById("viewFrame").scrollLeft > 75);
    await press("shrink");
    await press("closeView");
    const download = page.waitForEvent("download");
    await press("save");
    assert((await download).suggestedFilename().endsWith(".png"));
    await press("background");
    failPrint = true;
    await el("#swatches [aria-pressed=false]").first().click();
    await visible("retrieve");
    assert(await key("poster").isVisible());
    await press("retrieve");
    await saved();
    assert.notEqual(await key("poster").getAttribute("alt"), original);
    await press("original");
    await saved();
    await page.reload();
    await saved();
    assert.equal(await key("poster").getAttribute("alt"), original);
    await press("revise");
    await el("#stops button").first().click();
    await select(0, "c");
    await saved();
    await press("stylist");
    await el("#swatches [data-code=F11]").click();
    await press("decline");
    assert.equal(draws.length, 1);
    await press("stylist");
    await el("#swatches [data-code=F11]").click();
    await press("accept");
    await page.waitForFunction(() => document.getElementById("poster").alt.includes("伸手开门"));
    await saved();
    await press("stylist");
    await el("#swatches [data-code=F6]").click();
    await saved();
    assert.deepEqual(draws, ["F6", "F11"]);
    await press("restart");
    await press("accept");
    await visible("home");
    assert.equal(completed, 1);
    await press("start");
    for (let i = 0; i < 12; i++) await select(i, answer[i]);
    await visible("later");
    assert.equal(uploads.length, 1);
    await press("guest");
    await saved();
    assert((await key("poster").getAttribute("alt")).startsWith("示例"));
    progress = "drawing";
    await upload("addPhoto");
    await visible("waiting");
    await page.waitForFunction(() => !document.querySelector("#drawState").hidden);
    offline = true;
    await page.reload();
    await visible("notice");
    offline = false;
    progress = "failed";
    await press("retrieve");
    await page.waitForFunction(
      () =>
        document.querySelector("#task").innerText.includes("没通过") ||
        document.querySelector("#task").innerText.includes("未通过"),
    );
    await page.reload();
    await visible("notice");
    assert.equal(draws.length, 3);
    progress = "ready";
    await press("retrieve");
    await press("accept");
    await saved();
    assert.equal(draws.length, 4);
    expire = true;
    await page.reload();
    await visible("later");
    assert(await key("poster").isHidden());
    assert.equal(draws.length, 4);
    assert.equal(await key("titleWait").textContent(), "旷野探路人");
    assert.deepEqual(errors, []);
    console.log(
      engine.name(),
      "确认、第三题绘制、丢回执、休眠恢复、揭晓、重印、换装、换景、改答、重测、后传、断网、到期通过",
    );
  } finally {
    await browser.close();
  }
}

(async () => {
  const env = { ...process.env };
  for (const k in env) if (/ARK|HIMA_|CLOUD|TOKEN|KEY/.test(k)) delete env[k];
  const fixture = spawn(
    process.env.PYTHON || "python",
    ["-B", path.join(__dirname, "road_ark_fixture.py")],
    {
      cwd: path.join(__dirname, ".."),
      env,
      stdio: ["ignore", "pipe", "inherit"],
    },
  );
  try {
    const line = createInterface({ input: fixture.stdout });
    const [port] = await once(line, "line", { signal: AbortSignal.timeout(15000) });
    line.close();
    assert(/^[0-9]+$/.test(port));
    for (const engine of [chromium, webkit]) await play(engine, port);
  } finally {
    fixture.kill();
  }
})();
