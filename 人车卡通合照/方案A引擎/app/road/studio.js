// 旅行新刊 · 选照与交卷可以互换。唯一能发起绘制的是初次授权或明确确认另一张。
// 答案留在本页。sessionStorage 不保存图片、预览地址或绘图服务凭证。
(() => {
  "use strict";
  const $ = (id) => document.getElementById(id);
  const set = (id, txt) => ($(id).textContent = txt);
  const show = (id, yes = true) => ($(id).hidden = !yes);
  const tag = (kind, text = "") => Object.assign(document.createElement(kind), { textContent: text });
  const pad = (n) => String(n).padStart(2, "0");
  const uid = () =>
    Array.from(crypto.getRandomValues(new Uint8Array(16)), (n) => n.toString(16).padStart(2, "0")).join("");
  const key = "road-studio-4";
  const initial = () => ({
    page: "home",
    answers: [],
    step: 0,
    cut: "",
    film: "",
    authorized: "",
    pending: "",
    selected: null,
    layout: "journal",
    retained: "",
    guest: false,
  });
  let book,
    state = initial(),
    status,
    editing = false;
  let printing = 0,
    polling = 0,
    retryTimer,
    expiresTimer,
    toastTimer,
    renderError = "",
    issue = "",
    photoBlob,
    photoURL = "",
    currentID = "",
    printController,
    target = null,
    clearing = false;
  let submitting = false,
    missing = false,
    networkLost = false,
    receiptDeadline = 0,
    lastPicture = null;
  const busy = (stage) => ["drawing", "finishing", "queued"].includes(stage);
  const cue = (id) => "/road/issue/" + id + ".webp";
  const path = (id = state.film) => "/road/films/" + id;
  const api = async (url, data, method = data ? "POST" : "GET") => {
    const abort = new AbortController(),
      timer = setTimeout(() => abort.abort(), 22000);
    try {
      const r = await fetch(url, {
        method,
        headers: method === "GET" ? {} : { "X-Road-Action": "studio", "Content-Type": "application/json" },
        body: data ? JSON.stringify(data) : undefined,
        signal: abort.signal,
        cache: "no-store",
      });
      const json = await r.json();
      if (!r.ok) throw Object.assign(new Error(json.error || "未能处理本次请求"), { status: r.status });
      return json;
    } catch (e) {
      if (e.status) throw e;
      throw new Error("暂时连不上照相馆，请检查本机服务");
    } finally {
      clearTimeout(timer);
    }
  };
  function toast(text) {
    set("toast", text);
    show("toast");
    clearTimeout(toastTimer);
    toastTimer = setTimeout(() => show("toast", false), 4300);
  }
  function keep() {
    try {
      sessionStorage.setItem(key, JSON.stringify({ ...state, editing, version: book.plan.version }));
    } catch {}
  }
  function recover() {
    try {
      const s = JSON.parse(sessionStorage.getItem(key));
      if (
        !s ||
        s.version !== book.plan.version ||
        !["home", "quiz", "result"].includes(s.page) ||
        !Array.isArray(s.answers) ||
        s.answers.length > 12 ||
        s.answers.some((a) => !["a", "b", "c"].includes(a)) ||
        !Number.isInteger(s.step) ||
        s.step < 0 ||
        s.step >= 12 ||
        s.step > s.answers.length ||
        (s.page === "result" && s.answers.length !== 12) ||
        !["M", "F", ""].includes(s.cut) ||
        (s.film && !/^[0-9a-f]{32}$/.test(s.film))
      )
        return;
      if (s.pending && !book.plan.spots[s.pending]) s.pending = "";
      if (!["journal", "social"].includes(s.layout)) s.layout = "journal";
      if (book.studio.proof && s.film) return;
      if (s.selected && !book.plan.spots[s.selected.look]?.includes(s.selected.scene)) s.selected = null;
      if (!s.film || s.authorized !== book.studio.consent || s.answers.length >= 3) s.authorized = "";
      editing = s.page === "quiz" && s.answers.length === 12 && s.editing === true;
      state = s;
    } catch {}
  }
  function page(name) {
    if (name !== "result") stopPrinting();
    for (const view of ["home", "quiz", "result", "loading"]) show(view, view === name);
    state.page = name;
    keep();
    window.scrollTo(0, 0);
  }
  function ask(title, text, label, action) {
    set("confirmTitle", title);
    set("confirmText", text);
    set("accept", label);
    $("accept").onclick = () => {
      $("confirm").close();
      action();
    };
    $("decline").onclick = () => $("confirm").close();
    $("confirm").showModal();
  }

  // 所有刷新、恢复与轮询都只查状态。补画也必须先看到确认弹窗。
  const shot = (look) => status?.shots?.[look];
  const ready = (look) => shot(look)?.stage === "ready";
  const inFlight = () => Object.values(status?.shots || {}).some((s) => busy(s.stage));
  const active = () => Boolean(state.pending && (!status || busy(shot(state.pending)?.stage)));
  function updateStatus(next) {
    if (!state.film || next.id !== state.film) throw new Error("照片编号不符，请重新查询");
    status = next;
    networkLost = false;
    missing = false;
    book.studio.remaining = next.remaining;
    clearTimeout(expiresTimer);
    receiptDeadline = Date.now() + Math.max(1, next.seconds_left + 1) * 1000;
    expiresTimer = setTimeout(expired, receiptDeadline - Date.now());
    const paint = shot(state.pending);
    if (!state.pending) {
      const latest = Object.keys(next.shots).find((l) => busy(shot(l).stage));
      if (latest) state.pending = latest;
    }
    if (ready(state.pending)) {
      // 新造型成功后再替换原成片。场景能沿用就保留。
      if (!state.guest) state.selected = { look: state.pending, scene: state.selected?.scene || "" };
      state.pending = "";
      if (!state.guest) issue = "";
    } else if (paint?.stage === "failed") issue = paint.error;
    keep();
    bar();
  }
  function schedule() {
    clearTimeout(retryTimer);
    if (state.film && (inFlight() || networkLost || !status))
      retryTimer = setTimeout(() => sync(), document.hidden || networkLost ? 5000 : 1400);
  }
  function forgetLocal() {
    polling++;
    clearTimeout(retryTimer);
    clearTimeout(expiresTimer);
    state.film = state.authorized = state.pending = "";
    missing = networkLost = submitting = false;
    receiptDeadline = 0;
    status = null;
    state.retained = "";
    $("swatches").replaceChildren();
    $("accept").onclick = $("retain").onclick = $("retrieve").onclick = null;
    clearPicture();
    state.selected = null;
    keep();
  }
  function expired() {
    $("collection").close();
    $("largeView").close();
    $("confirm").close();
    forgetLocal();
    issue = "照片已到期或已清除。答卷还在，可以重新选照。";
    if (state.page === "result") result();
    else bar();
  }
  async function sync() {
    if (!state.film || submitting || clearing) return;
    if (receiptDeadline && Date.now() >= receiptDeadline) return expired();
    const serial = ++polling;
    try {
      const next = await api(path());
      if (serial !== polling) return;
      issue = "";
      updateStatus(next);
      if (state.pending && !shot(state.pending)) {
        missing = true;
        issue = "未找到这次绘制。照片和答卷都在，没有自动重画。";
      }
    } catch (e) {
      if (serial !== polling) return;
      if (e.status === 404) return expired();
      networkLost = true;
      issue = "暂时查不到绘制进度。恢复连接后自动查询，不会自动重画。";
    }
    schedule();
    bar();
    if (state.page === "result") result(false);
  }
  async function draw(look) {
    if (book.studio.proof || !state.film || !look || submitting || clearing || inFlight() || ready(look))
      return;
    submitting = true;
    missing = networkLost = false;
    state.authorized = "";
    state.retained = "";
    state.pending = look;
    state.guest = false;
    const serial = ++polling;
    clearTimeout(retryTimer);
    issue = "";
    keep();
    bar();
    if (state.page === "result") result(false);
    try {
      const next = await api(path() + "/draw", { look, request_id: uid(), consent: book.studio.consent });
      if (serial !== polling) return;
      submitting = false;
      updateStatus(next);
    } catch (e) {
      if (serial !== polling) return;
      if (e.status === 404) return expired();
      submitting = false;
      if (!e.status || e.status === 409 || e.status >= 500) return sync();
      issue = e.message;
      if (e.status === 429) refreshBalance();
    }
    schedule();
    bar();
    if (state.page === "result") result(false);
  }
  function autoDraw() {
    if (state.authorized && state.authorized === book.studio.consent && state.answers.length >= 3)
      draw(roadPlan.costume(book, state.answers, state.cut));
  }
  function redraw(look) {
    if (!state.film) return openPhoto();
    if (submitting || inFlight()) return toast("这套还在画，完成后可以再换。");
    if (networkLost || missing) return sync();
    if (ready(look)) return apply(look);
    if (!book.studio.remaining) return toast("试画次数已用完，还能换场景和使用已有造型。");
    const title = "画一张「" + book.outfits[look] + "」？";
    const spot = sceneFor(look);
    const change =
      state.selected?.scene && spot !== state.selected.scene
        ? "这套更适合" + book.locations[spot].place + "，会一起换景。"
        : "";
    ask(
      title,
      change +
        "将本次头像裁切和服装参考发送给火山方舟。使用 1 次试画，预留 " +
        (book.studio.unit / 100).toFixed(2) +
        " 元调试预算。已画好的造型仍可切回。本机清除不代表云端删除。",
      "确认绘制一张",
      () => draw(look),
    );
  }
  async function removeFilm(id) {
    if (!id) return;
    try {
      await api(path(id), null, "DELETE");
    } catch (e) {
      if (e.status !== 404) throw e;
    }
  }
  async function reset() {
    if (clearing) return;
    // 先切断界面的请求归属。在 DELETE 回执之前，迟到的状态和图片都不能重新出现。
    clearing = true;
    const previous = state.film;
    forgetLocal();
    state = initial();
    moving = false;
    for (const id of [
      "stops",
      "labels",
      "name",
      "vehicle",
      "traces",
      "story",
      "moments",
      "meaning",
      "titleWait",
      "noteWait",
      "options",
      "easel",
      "drawState",
    ])
      $(id).replaceChildren();
    editing = false;
    issue = "";
    $("rules").close();
    page("home");
    bar();
    try {
      await removeFilm(previous);
    } catch {
      queueRemoval(previous);
    } finally {
      clearing = false;
    }
    refreshBalance();
  }
  const removalKey = key + "-delete";
  function removals() {
    try {
      const list = JSON.parse(sessionStorage.getItem(removalKey));
      return Array.isArray(list) ? list.filter((v) => /^[0-9a-f]{32}$/.test(v)) : [];
    } catch {
      return [];
    }
  }
  function queueRemoval(id) {
    if (!id) return;
    try {
      sessionStorage.setItem(removalKey, JSON.stringify([...new Set([...removals(), id])]));
    } catch {}
    toast("此页已清空，暂未确认本机服务删除。联网后会重试清除，服务端暂存最长 30 分钟。");
  }
  async function retryRemovals() {
    if (book?.studio.proof) return;
    for (const id of removals()) {
      try {
        await removeFilm(id);
        sessionStorage.setItem(removalKey, JSON.stringify(removals().filter((v) => v !== id)));
      } catch {}
    }
  }
  function leave() {
    if (!state.film && !state.answers.length) return reset();
    ask(
      "结束这趟旅行？",
      book.studio.proof
        ? "清除本次答卷并回到首页。已保存的样片不受影响。"
        : "将清除此轮答卷和本机暂存的照片、人物。请先保存喜欢的海报。已发送的云端绘制无法撤回，本机清除不代表云端删除。",
      "清除并返回首页",
      reset,
    );
  }
  function progressText() {
    if (issue) return issue;
    if (!state.film) return "";
    if (state.authorized) return "照片已就绪 · 答完第 3 题开始画";
    if (state.pending) {
      return (
        { queued: "正在准备画纸", drawing: "正在绘制你的全身像", finishing: "正在调整人物和画面的比例" }[
          shot(state.pending)?.stage
        ] || "正在确认绘制进度"
      );
    }
    if (Object.keys(status?.shots || {}).some(ready)) return "人物已画好 · 最后一站揭晓";
    return "照片已就绪";
  }
  function bar() {
    const msg = progressText();
    set("easel", issue ? "照片需要稍后处理 · 可继续答题" : msg);
    show("easel", Boolean(msg));
    $("easel").classList.toggle("live", active() || inFlight());
    show("forget", Boolean(state.film || state.answers.length));
    set(
      "balance",
      "项目试画还可用 " +
        book.studio.remaining +
        " 次。每次绘制预留 " +
        (book.studio.unit / 100).toFixed(2) +
        " 元调试预算。",
    );
    if (book.studio.proof) {
      set("balance", "本机离线校样，仅复用虚构人物。已关闭上传和云端绘制。");
      return;
    }
    if (!book.studio.remaining) {
      set("upload", "出发，去测试");
      show("start", false);
      set("pace", "试画次数已用完 · 仍可免费体验示例海报");
    }
  }
  async function refreshBalance() {
    try {
      book.studio.remaining = (await api("/road/studio-book")).studio.remaining;
      bar();
    } catch {}
  }

  // 预览先在浏览器完成，转成去除 EXIF 的 JPG。浏览器不支持的 HEIC 在本机解码。
  let photo = "",
    picking = 0,
    sending = false,
    staging = "";
  const read = (file) =>
    new Promise((resolve, reject) => {
      const f = new FileReader();
      f.onload = () => resolve(f.result);
      f.onerror = () => reject(new Error("请重新选择照片"));
      f.readAsDataURL(file);
    });
  async function preview(file) {
    if (!file || file.size > 35 * 1024 * 1024) throw new Error("请选择 35 MB 以内的单人照");
    const heic = /\.(heic|heif)$/i.test(file.name) || /image\/hei[cf]/.test(file.type);
    if (!heic && !/^image\/(jpeg|png|webp)$/i.test(file.type)) throw new Error("支持 JPG、PNG、WebP 或 HEIC");
    const img = new Image();
    img.src = URL.createObjectURL(file);
    try {
      await img.decode();
    } catch {
      if (!heic) throw new Error("没能打开这张照片，换张清晰的单人照试试");
      if (file.size > 3 * 1024 * 1024) throw new Error("当前浏览器请用 3 MB 以内的 HEIC 或 JPG");
      return "data:image/heic;base64," + (await read(file)).split(",")[1];
    } finally {
      URL.revokeObjectURL(img.src);
    }
    const scale = Math.min(1, 1600 / Math.max(img.naturalWidth, img.naturalHeight)),
      canvas = tag("canvas");
    canvas.width = Math.max(1, Math.round(img.naturalWidth * scale));
    canvas.height = Math.max(1, Math.round(img.naturalHeight * scale));
    const ctx = canvas.getContext("2d");
    ctx.fillStyle = "white";
    ctx.fillRect(0, 0, canvas.width, canvas.height);
    ctx.imageSmoothingQuality = "high";
    ctx.drawImage(img, 0, 0, canvas.width, canvas.height);
    const jpeg = canvas.toDataURL("image/jpeg", 0.95);
    return jpeg.length < 4800000 ? jpeg : canvas.toDataURL("image/jpeg", 0.85);
  }
  function picked() {
    const yes = Boolean(photo),
      heic = photo.startsWith("data:image/heic");
    $("portrait").classList.toggle("selected", yes);
    show("drawingDemo", !yes);
    show("selfie", yes && !heic);
    if (yes && !heic) $("selfie").src = photo;
    else $("selfie").removeAttribute("src");
    for (const id of ["range", "agreement", "submit"]) show(id, yes);
    set("pickLabel", yes ? (heic ? "HEIC 已选择 · 换一张" : "换一张照片") : "选择我的照片");
    const late = state.answers.length === 12;
    set("submit", late ? "确认并绘制海报" : "确认，出发答题");
    const timing = late ? "确认后开始绘制。" : "答完第 3 题开始绘制。";
    const replacement = state.film ? "更换后将清除本机的上一组人物。" : "";
    set(
      "policy",
      yes
        ? timing +
            replacement +
            "本机暂存裁切照和作品 30 分钟。云端留存按服务方规则执行，本机清除不代表云端删除。试画 1 次，预留 " +
            (book.studio.unit / 100).toFixed(2) +
            " 元项目预算。"
        : "先在这里预览，确认前不会上传。" + timing + "也可以只用示例人物，不用传照片。",
    );
    submitState();
  }
  function submitState() {
    $("submit").disabled = sending || !photo || !$("agree").checked || !$("range").querySelector(":checked");
  }
  function openPhoto() {
    if (book.studio.proof || clearing || !book.studio.remaining)
      return toast("暂时无法选照，可以先看示例海报。");
    photo = "";
    $("portrait").reset();
    if (state.cut) $("range").querySelector('[value="' + state.cut + '"]').checked = true;
    set("lookNote", "请选本人清晰的正面单人照，露出发型和五官。");
    show("warning", false);
    picked();
    $("studio").showModal();
    $("studio").scrollTop = 0;
  }
  $("file").onchange = async (e) => {
    if (!e.target.files?.length) return;
    const id = ++picking;
    const f = e.target.files[0];
    e.target.value = "";
    photo = "";
    $("agree").checked = false;
    submitState();
    show("warning", false);
    try {
      const data = await preview(f);
      if (id !== picking) return;
      photo = data;
    } catch (err) {
      if (id !== picking) return;
      set("warning", err.message);
      show("warning");
    }
    picked();
  };
  $("range").onchange = $("agree").onchange = submitState;
  function releaseForm() {
    sending = false;
    for (const id of ["range", "file", "agree"]) $(id).disabled = false;
    submitState();
  }
  function cancelStage() {
    ++picking;
    const cancelled = staging;
    staging = "";
    if (cancelled && cancelled !== state.film) {
      // 选照可能仍在服务端解码。立即取消，成功回包更晚到时还要按原编号复核清除。
      removeFilm(cancelled).catch(() => queueRemoval(cancelled));
    }
    releaseForm();
  }
  $("cancel").onclick = () => {
    cancelStage();
    $("studio").close();
  };
  $("studio").oncancel = cancelStage;
  $("studio").onclose = () => {
    if ($("studio").open) return;
    cancelStage();
    photo = "";
    $("selfie").removeAttribute("src");
    $("portrait").reset();
  };
  $("portrait").onsubmit = async (e) => {
    e.preventDefault();
    if ($("submit").disabled || book.studio.proof || clearing) return;
    const cut = $("range").querySelector(":checked").value;
    const previous = state.film,
      receipt = uid();
    staging = receipt;
    const valid = () => staging === receipt && $("studio").open;
    sending = true;
    for (const id of ["range", "file", "submit", "agree"]) $(id).disabled = true;
    show("warning", false);
    set("submit", "正在检查照片…");
    try {
      const next = await api("/road/films", {
        request_id: receipt,
        image: photo,
        consent: book.studio.consent,
      });
      if (next.id !== receipt) throw new Error("照片编号不符，请重新确认");
      if (!valid()) return await removeFilm(receipt);
      if (previous)
        try {
          await removeFilm(previous);
        } catch (e) {
          await removeFilm(next.id);
          throw e;
        }
      if (!valid()) {
        if (previous && previous === state.film) expired();
        return await removeFilm(receipt);
      }
      forgetLocal();
      issue = "";
      state.selected = null;
      state.guest = false;
      state.film = next.id;
      state.cut = cut;
      state.authorized = book.studio.consent;
      updateStatus(next);
      $("studio").close();
      if (state.answers.length === 12) {
        state.page = "result";
        autoDraw();
        result();
      } else {
        question();
        autoDraw();
      }
    } catch (err) {
      if (!err.status || err.status >= 500) removeFilm(receipt).catch(() => queueRemoval(receipt));
      if (!valid()) return;
      set("warning", err.message);
      show("warning");
      $("agree").checked = false;
      set("submit", "重新确认");
      $("warning").scrollIntoView({ block: "nearest" });
    } finally {
      if (staging === receipt) {
        staging = "";
        releaseForm();
      }
    }
  };

  // 12 道题用固定的站点图。交卷前不取人物预览，不请求最终构图。
  let moving = false;
  const place = (id) => book.locations[id].place + " · " + book.locations[id].subject;
  const option = (i) => book.questions[i].options.find(([code]) => state.answers[i] === code);
  function question() {
    const i = state.step,
      q = book.questions[i];
    page("quiz");
    bar();
    $("back").querySelector("span").textContent = editing ? "返回结果" : i ? "上一题" : "返回";
    set("num", pad(i + 1));
    $("progress").value = i + 1;
    $("scene").src = cue(q.scene);
    $("scene").alt = place(q.scene);
    set("where", place(q.scene));
    set("stop", "STOP " + pad(i + 1));
    set("chapter", "第 " + pad(i + 1) + " 站　/　" + q.when);
    if (i >= 10)
      $("question").replaceChildren(...q.question.match(/[^，。？]+[，。？]?/g).map((t) => tag("span", t)));
    else set("question", q.question);
    $("options").replaceChildren(
      ...q.options.map(([code, text]) => {
        const item = tag("button");
        item.className = "answer";
        item.append(tag("b", code.toUpperCase()), tag("span", text));
        item.setAttribute("aria-pressed", String(code === state.answers[i]));
        item.onclick = () => {
          if (moving) return;
          moving = true;
          for (const b of $("options").children) b.setAttribute("aria-pressed", String(item === b));
          state.answers[i] = code;
          const done = editing || i === 11;
          if (!done) state.step++;
          if (editing) {
            state.selected = null;
            state.retained = "";
          }
          if (!editing && i === 2) autoDraw();
          keep();
          setTimeout(
            () => {
              moving = false;
              if (state.page !== "quiz") return;
              if (done) {
                editing = false;
                result();
                if (inFlight()) sync();
              } else question();
            },
            matchMedia("(prefers-reduced-motion: reduce)").matches ? 40 : 150,
          );
        };
        return item;
      }),
    );
    $("question").focus({ preventScroll: true });
    const next = book.questions[i + 1];
    if (next) {
      const preload = new Image();
      preload.src = cue(next.scene);
    }
  }
  $("back").onclick = () => {
    if (moving) return;
    if (editing) {
      editing = false;
      return result();
    }
    if (!state.step) return leave();
    state.step--;
    question();
  };
  $("revise").onclick = () => {
    $("stops").replaceChildren(
      ...book.questions.map((q, i) => {
        const button = tag("button");
        button.append(tag("strong", pad(i + 1) + "　" + q.when), tag("span", option(i)[1]));
        button.onclick = () => {
          $("answers").close();
          state.step = i;
          editing = true;
          question();
        };
        return button;
      }),
    );
    $("answers").showModal();
    $("answers").scrollTop = 0;
  };
  $("keepTrip").onclick = () => $("answers").close();

  function matching() {
    return roadPlan.predict(book, state.answers, state.cut);
  }
  function sceneFor(look) {
    const s = state.selected?.scene;
    if (book.plan.spots[look].includes(s)) return s;
    return roadPlan.rankScenes(book, state.answers, matching().profile, look)[0];
  }
  function pickResult() {
    const m = matching();
    if (!m) return null;
    const mine = Boolean(state.film && !state.guest);
    const use = (l) => l && (mine ? ready(l) : state.guest);
    const look = [state.selected?.look, m.look, ...Object.keys(status?.shots || {})].find(use);
    if (!look) return null;
    return { look, scene: sceneFor(look), mine };
  }
  function apply(look, scene = sceneFor(look)) {
    if (state.selected?.look !== look) state.retained = "";
    state.selected = { look, scene };
    renderError = "";
    result(false);
  }
  function stopPrinting() {
    ++printing;
    printController?.abort();
    printController = null;
    currentID = "";
    target = null;
    renderError = "";
    $("mount").setAttribute("aria-busy", "false");
    show("develop", false);
  }
  function lockExport() {
    $("save").removeAttribute("href");
    $("save").removeAttribute("download");
    $("save").setAttribute("aria-disabled", "true");
    $("enlarge").disabled = true;
    $("share").disabled = true;
    show("share", false);
    show("fallback", false);
    $("largeView").close();
    $("detail").removeAttribute("src");
    $("detail").alt = "";
  }
  function clearPicture() {
    stopPrinting();
    lockExport();
    lastPicture = null;
    if (photoURL) URL.revokeObjectURL(photoURL);
    photoURL = "";
    photoBlob = null;
    $("poster").removeAttribute("src");
    $("poster").alt = "";
    $("poster").removeAttribute("data-trip");
    $("poster").removeAttribute("data-format");
    show("poster", false);
    set("tip", "");
    set("task", "");
    $("summary").hidden = true;
    show("notice", false);
    $("mount").removeAttribute("data-format");
    $("result").removeAttribute("data-displayed");
    $("result").removeAttribute("data-status");
  }
  function shareFile() {
    return new File([photoBlob], lastPicture.filename, { type: "image/png" });
  }
  function enableExport() {
    $("save").href = photoURL;
    $("save").download = lastPicture.filename;
    $("save").removeAttribute("aria-disabled");
    $("enlarge").disabled = false;
    let supported = false;
    try {
      supported = Boolean(navigator.share && navigator.canShare?.({ files: [shareFile()] }));
    } catch {} // 有些内置浏览器暴露 API 但拒绝文件分享探测。
    $("share").disabled = !supported;
    show("share", supported);
    show("fallback", !supported);
  }
  const formats = { journal: "旅行刊物", social: "社交方图" };
  function snapshot(pick) {
    const layout = state.layout;
    const answers = state.answers.slice();
    const detail = roadPlan.describe(book, answers, state.cut, pick);
    const { profile } = detail.rank,
      p = book.profiles[profile];
    const trip = [profile, pick.scene, pick.look].join("-");
    const base = pick.mine ? path() : "/road/print";
    const ref = base + "/" + trip + (layout === "social" ? "-social" : "") + ".png";
    const file = [p.title, p.name, detail.place.place, book.outfits[pick.look], formats[layout]];
    if (!pick.mine) file.push("示例");
    return {
      ...pick,
      answers,
      cut: state.cut,
      detail,
      profile,
      layout,
      ref,
      trip,
      base,
      id: [ref, answers.join(""), state.cut].join("|"),
      filename: file.join("-") + ".png",
      caption: [
        pick.mine ? "本人 AI 合照" : "虚构人物示例",
        detail.place.place,
        book.outfits[pick.look],
      ].join(" · "),
      alt:
        (pick.mine ? "我的" : "示例人物") +
        formats[layout] +
        "，" +
        p.title +
        "和" +
        p.name +
        "在" +
        place(pick.scene) +
        "，" +
        book.outfits[pick.look] +
        "，" +
        book.actions[pick.look],
    };
  }
  function renderStory(detail, view = null) {
    const m = detail.rank,
      p = book.profiles[m.profile];
    show("summary");
    set("issued", "你的旅行人格　/　NO. " + pad(Object.keys(book.profiles).indexOf(m.profile) + 1));
    set("name", p.title);
    set("story", p.story);
    $("labels").replaceChildren(...m.labels.map((l) => tag("span", "#" + l)));
    const lines = detail.moments.map((v) => v.clause);
    set("vehicle", p.name);
    set("meaning", p.line);
    set("moments", "你" + lines[0] + "，也" + lines[1] + "。");
    set("vehicleNote", (p.scope || "") + "趣味匹配，不构成购车建议。");
    const traces = $("traces");
    traces.replaceChildren();
    const row = (caption, words) => {
      const a = tag("p");
      a.append(tag("strong", caption), words);
      traces.append(a);
    };
    for (const t of detail.evidence) row("第 " + t.n + " 题 · " + t.trait, t.text);
    row("车型线索", p.fact);
    if (!view) return;
    const spot = detail.place;
    const clues = detail.locationCues;
    let lead;
    if (view.scene !== detail.recommendedScene) lead = "你后来选了这里。";
    else if (clues.length) lead = "你" + clues.map((v) => v.clause).join("，也") + "。";
    else lead = "从适合这套造型的取景中，选了这处风景。";
    row(spot.place + " · " + spot.subject, lead + spot.prompt + "。");
    const style =
      view.look === m.look
        ? "前三站的关键词是" + detail.opening.map((v) => v.trait).join("、") + "。"
        : view.mine && !ready(m.look)
          ? "画面沿用已画造型。"
          : "这是后来换上的造型。";
    row(book.outfits[view.look] + " · " + book.actions[view.look], style + detail.lookNote);
  }
  function markFormat(layout, loading = false) {
    for (const id of Object.keys(formats)) {
      $(id).setAttribute("aria-pressed", String(id === layout));
      $(id).classList.toggle("pending", loading && state.layout === id && layout !== id);
    }
  }
  // 同步提交一份完整快照。异步边界之后绝不从当前答卷重新拼出标题或文件名。
  function publish(view, previous = false) {
    lastPicture = view;
    const m = view.detail.rank;
    $("mount").dataset.format = view.layout;
    $("result").dataset.displayed = view.trip;
    $("result").dataset.status = previous ? "previous" : "ready";
    $("poster").alt = view.alt;
    $("poster").dataset.trip = view.trip;
    $("poster").dataset.format = view.layout;
    show("poster");
    markFormat(view.layout);
    set("tip", (previous ? "上一张 · " : "") + view.caption);
    renderStory(view.detail, view);
    show(
      "original",
      !previous &&
        !inFlight() &&
        (view.scene !== m.scene || view.look !== m.look) &&
        (!view.mine || ready(m.look)),
    );
    enableExport();
    set("fallback", previous ? "打开上一张全图留存" : "没存到？打开全图留存");
    notice();
  }
  async function validPrint(blob, view) {
    // 本服务用 Pillow 在 IDAT 前写入未压缩 iTXt。只接受契约内的 PNG。
    // 这只是错图与丢标检查，不论证图片来源的真实性。
    const bytes = new Uint8Array(await blob.slice(0, 65536).arrayBuffer());
    const data = new DataView(bytes.buffer),
      utf8 = new TextDecoder();
    const meta = {};
    for (let pos = 8; pos + 12 <= bytes.length; ) {
      const length = data.getUint32(pos),
        end = pos + 8 + length;
      const type = utf8.decode(bytes.subarray(pos + 4, pos + 8));
      if (type === "IDAT" || end + 4 > bytes.length) break;
      if (type === "iTXt" || type === "tEXt") {
        const field = bytes.subarray(pos + 8, end),
          sep = field.indexOf(0);
        if (sep < 0) return false;
        const key = utf8.decode(field.subarray(0, sep));
        if (key.startsWith("AIGC")) {
          if (type === "iTXt" && field.subarray(sep + 1, sep + 5).some(Boolean)) return false;
          meta[key] = utf8.decode(field.subarray(sep + (type === "iTXt" ? 5 : 1)));
        }
      }
      pos = end + 4;
    }
    if (
      meta.AIGC !== "1" ||
      meta.AIGC_Preview !== "1" ||
      !meta.AIGC_Disclaimer ||
      meta.AIGC_TemplateVersion !== book.plan.version ||
      !meta.AIGC_Label
    )
      return false;
    const stamp = JSON.parse(meta.AIGC_Combination),
      p = book.profiles[view.profile];
    return (
      stamp.trip === view.trip &&
      stamp.layout === view.layout &&
      stamp.title === p.title &&
      stamp.model_id === p.id &&
      stamp.look === view.look &&
      stamp.background === view.scene &&
      stamp.color === view.detail.color &&
      stamp.portrait === (view.mine ? "selfie" : book.studio.proof ? "fictional" : "template")
    );
  }
  async function printPhoto(view) {
    if (currentID === view.id) {
      if (!printController) notice();
      return;
    }
    stopPrinting();
    // 不允许跨自拍、跨人物来源（示例 / 本人）回滚。
    if (lastPicture && lastPicture.base !== view.base) clearPicture();
    target = view;
    currentID = view.id;
    if (lastPicture?.ref === view.ref && photoBlob) {
      publish(view);
      return;
    }
    const n = printing;
    lockExport();
    const old = lastPicture;
    show("summary", Boolean(old));
    show("original", false);
    show("notice", false);
    markFormat(old?.layout, true);
    $("result").dataset.status = "printing";
    $("mount").setAttribute("aria-busy", "true");
    if (!old) $("mount").dataset.format = view.layout;
    set("develop", old ? "当前为上一张 · 正在冲印新海报" : "正在冲印" + formats[view.layout] + "…");
    set("tip", old ? "上一张 · " + old.caption : "冲印完成后就能保存");
    show("develop");
    const abort = new AbortController();
    printController = abort;
    const timer = setTimeout(() => abort.abort(), 25000);
    const live = () => n === printing && state.page === "result" && target === view;
    let tmp;
    try {
      const r = await fetch(view.ref, { cache: "no-store", signal: abort.signal });
      if (!live()) return;
      if (r.status === 404 && view.mine) return expired();
      if (r.status !== 200 || r.headers.get("Content-Type") !== "image/png") throw new Error();
      const blob = await r.blob();
      if (!live()) return;
      if (!(await validPrint(blob, view))) throw new Error("印件信息不符");
      if (!live()) return;
      const temp = new Image();
      temp.src = tmp = URL.createObjectURL(blob);
      await temp.decode();
      if (!live()) return;
      const size = view.layout === "social" ? [1252, 1252] : [1320, 1650];
      if (abort.signal.aborted || temp.naturalWidth !== size[0] || temp.naturalHeight !== size[1])
        throw new Error();
      const obsolete = photoURL;
      photoURL = tmp;
      photoBlob = blob;
      tmp = null;
      // 直接挂入已经 decode 的节点，避免 img.src 在下一帧仍绘制旧位图。
      temp.id = "poster";
      temp.className = "arrive";
      $("poster").replaceWith(temp);
      publish(view);
      if (obsolete) URL.revokeObjectURL(obsolete);
    } catch {
      if (!live()) return;
      renderError =
        (abort.signal.aborted ? "冲印超时。" : "这次冲印没成功。") +
        (old ? "下面仍是上一张的内容，保存和分享也只用上一张。" : "可以再次冲印，不会重新绘制。");
      if (old) publish(old, true);
      else {
        $("result").dataset.status = "failed";
        set("develop", "暂时没有印出来");
        set("tip", "再次冲印不会重画人物");
        show("summary");
        renderStory(view.detail);
        notice();
      }
    } finally {
      clearTimeout(timer);
      if (tmp) URL.revokeObjectURL(tmp);
      if (live()) {
        printController = null;
        $("mount").setAttribute("aria-busy", "false");
        show("develop", Boolean(renderError && !old));
      }
    }
  }
  function notice() {
    const retry = $("retrieve"),
      msg = progressText(),
      initialLook = matching().look;
    const mode = pickResult();
    const offer = (label, fn) => {
      show("retrieve");
      retry.textContent = label;
      retry.onclick = fn;
    };
    show("retrieve", false);
    show("retain", false);
    show("notice", false);
    let text = "";
    if (renderError) {
      text = renderError;
      offer("再次冲印", () => {
        currentID = "";
        renderError = "";
        result(false);
      });
    } else if (issue) {
      text = issue;
      if (mode && !mode.mine) text = "当前为示例人物。" + text;
      if (
        state.film &&
        state.pending &&
        !missing &&
        !networkLost &&
        !submitting &&
        shot(state.pending)?.stage === "failed"
      ) {
        if (book.studio.remaining) offer("重新绘制这套造型", () => redraw(state.pending));
      } else if (state.film) {
        offer("查询绘制进度", sync);
      }
    } else if (mode && !mode.mine && state.film && Object.keys(status?.shots || {}).some(ready)) {
      text = "你的肖像还在，可以直接返回。";
      offer("返回我的海报", () => {
        state.guest = false;
        state.selected = null;
        clearPicture();
        result();
      });
    } else if (state.pending && mode) {
      text = msg + (mode.mine ? "，当前这张仍可保存。" : "，当前展示的是示例人物。");
    } else if (mode?.mine && mode.look !== initialLook && !ready(initialLook)) {
      const pair = [mode.look, initialLook].join("-");
      const kept = state.retained === pair;
      text =
        "这次推荐「" +
        book.outfits[initialLook] +
        "」，" +
        (kept ? "你选择免费沿用「" : "画面保留已画的「") +
        book.outfits[mode.look] +
        "」，没有重画。";
      show("retain", !kept);
      $("retain").onclick = () => {
        state.retained = pair;
        keep();
        notice();
      };
      if (!kept && book.studio.remaining) offer("查看新造型与费用", () => redraw(initialLook));
    } else if (!mode && state.film && !state.pending && status) {
      text = "照片已就绪。确认后再开始绘制。";
      if (book.studio.remaining) offer("用这张照片绘制", () => redraw(initialLook));
    }
    if (!mode) $("waiting").insertBefore($("notice"), $("guest"));
    else $("result").querySelector(".photo").insertBefore($("notice"), $("tune"));
    show("notice", Boolean(text));
    set("task", text);
  }
  function result(resetPosition = true) {
    const m = matching();
    if (!m) return question();
    const p = book.profiles[m.profile],
      pick = pickResult();
    if (resetPosition) {
      page("result");
      $("why").open = false;
    }
    if (state.page !== "result") return;
    const waiting = !pick,
      canDraw = book.studio.remaining > 0 && !book.studio.proof;
    const drawing = state.film && !issue && (state.pending || !status);
    $("result").classList.toggle("waiting", waiting);
    $("result").querySelector(".photo").hidden = waiting;
    show("waiting", waiting);
    show("addPhoto", !waiting && !pick.mine && canDraw);
    show("swapPhoto", Boolean(state.film && canDraw && !drawing && (!pick || pick.mine)));
    if (waiting) {
      clearPicture();
      show("original", false);
      set("titleWait", p.title);
      set("noteWait", p.story);
      const line = drawing
        ? (progressText() || "正在确认绘制进度") + "，完成后自动揭晓。"
        : state.film
          ? "答卷已保留。"
          : canDraw
            ? "你的旅行搭档已选好。留张自拍，一起入画吧。"
            : "本轮试画已用完，你还可以看示例海报。";
      set("drawState", book.studio.proof ? "答卷已保留，可以查看示例。" : line);
      $("drawState").classList.toggle("live", Boolean(drawing));
      show("later", !state.film && canDraw);
      show("guest", !drawing);
      $("guest").className = !canDraw ? "primary wide" : "sampleLink";
      renderStory(roadPlan.describe(book, state.answers, state.cut));
      notice();
      if (resetPosition) $("titleWait").focus({ preventScroll: true });
    } else {
      state.selected = { look: pick.look, scene: pick.scene };
      printPhoto(snapshot(pick));
      if (resetPosition) $("result").focus({ preventScroll: true });
    }
    bar();
    keep();
  }
  function collection(kind) {
    const pick = lastPicture || pickResult();
    if (!pick) return;
    const clothes = kind === "clothes";
    set("choiceTitle", clothes ? "试试另一套造型" : "换个地方拍一张");
    set(
      "introChoice",
      clothes
        ? pick.mine
          ? "标有「我的」的可以直接切换。其余是示例，使用新造型前会请你确认。"
          : "示例人物可自由试装，部分造型会一起换景。"
        : "保留人物和旅伴，以下场景都可以直接切换。",
    );
    const looks = Object.keys(book.outfits).sort(
      (a, b) =>
        Number(ready(b)) - Number(ready(a)) ||
        Number(b.startsWith(state.cut)) - Number(a.startsWith(state.cut)),
    );
    const options = clothes ? looks : book.plan.spots[pick.look];
    if (printController) set("introChoice", "正在冲印。当前标记是上一张的选择，可直接改选。");
    const grid = $("swatches");
    grid.classList.toggle("dresses", clothes);
    grid.replaceChildren(
      ...options.map((code) => {
        const b = tag("button"),
          img = tag("img"),
          current = code === (clothes ? pick.look : pick.scene);
        const mine = pick.mine && clothes && ready(code);
        b.setAttribute("aria-pressed", String(current));
        b.dataset.code = code;
        img.alt = "";
        img.onload = () => img.classList.add("loaded");
        img.src = mine ? path() + "/" + code + ".webp" : cue(code);
        const label = clothes ? book.outfits[code] : book.locations[code].place;
        const description = clothes ? book.actions[code] : book.locations[code].subject;
        b.append(img, tag("strong", label), tag("span", description));
        if (current || mine) b.append(tag("small", current ? "当前" : "我的"));
        b.disabled = !!(
          clothes &&
          pick.mine &&
          !mine &&
          (submitting || inFlight() || missing || networkLost || !book.studio.remaining)
        );
        b.onclick = () => {
          $("collection").close();
          if (current && !renderError && !printController) return;
          if (current) return apply(pick.look, pick.scene);
          if (!clothes) return apply(pick.look, code);
          if (!pick.mine || mine) return apply(code);
          redraw(code);
        };
        return b;
      }),
    );
    $("collection").showModal();
    $("collection").scrollTop = 0;
  }
  for (const id of Object.keys(formats)) {
    $(id).onclick = () => {
      if (state.layout === id && !renderError) return;
      state.layout = id;
      if (renderError) currentID = "";
      result(false);
    };
  }
  $("background").onclick = () => collection("scenes");
  $("stylist").onclick = () => collection("clothes");
  $("collection").querySelector(".dismiss").onclick = () => $("collection").close();
  $("original").onclick = () => {
    const m = matching();
    apply(m.look, m.scene);
  };
  $("addPhoto").onclick = $("later").onclick = $("swapPhoto").onclick = openPhoto;
  $("guest").onclick = () => {
    state.guest = true;
    state.selected = null;
    if (!missing && !networkLost) issue = "";
    result();
  };
  $("restart").onclick = $("forget").onclick = leave;
  $("upload").onclick = () => {
    if (book.studio.proof) state.guest = true;
    return book.studio.remaining ? openPhoto() : question();
  };
  $("start").onclick = () => question();
  $("help").onclick = () => {
    $("rules").showModal();
    retryRemovals();
    bar();
    refreshBalance();
  };
  $("got").onclick = () => $("rules").close();

  function zoom(fit) {
    const frame = $("viewFrame");
    frame.classList.toggle("fit", fit);
    show("captureHint", fit);
    set("shrink", fit ? "看细节" : "查看全图");
    requestAnimationFrame(() => {
      frame.scrollLeft = Math.max(0, frame.scrollWidth * 0.74 - frame.clientWidth / 2);
      frame.scrollTop = Math.max(0, frame.scrollHeight * 0.37 - frame.clientHeight / 2);
    });
  }
  $("mount").onclick = (e) => {
    if (e.target === $("poster")) $("enlarge").click();
  };
  function openPhotoView(fit) {
    if (!photoURL || $("enlarge").disabled) return;
    const image = photoURL;
    zoom(fit);
    $("detail").src = image;
    $("detail").alt = $("poster").alt;
    $("largeView").showModal();
    $("detail")
      .decode()
      .then(() => {
        if (image === photoURL && $("largeView").open) zoom($("viewFrame").classList.contains("fit"));
      })
      .catch(() => {
        if (image === photoURL) $("largeView").close();
      });
  }
  $("enlarge").onclick = () => openPhotoView(false);
  $("fallback").onclick = () => openPhotoView(true);
  $("closeView").onclick = () => $("largeView").close();
  $("shrink").onclick = () => zoom(!$("viewFrame").classList.contains("fit"));
  $("share").onclick = async () => {
    if ($("share").disabled || !lastPicture) return;
    const shown = lastPicture;
    try {
      await navigator.share({ files: [shareFile()] });
    } catch (e) {
      if (e.name !== "AbortError" && shown === lastPicture && !$("share").disabled) {
        show("fallback");
        toast("这里暂时无法分享。请保存海报，或在大图中长按。");
      }
    }
  };
  $("save").onclick = (e) => {
    if ($("save").getAttribute("aria-disabled") === "true") return e.preventDefault();
    // 内置 WebView 接收下载请求后可能没有落盘。不要把点击当成保存成功。
    show("fallback");
  };
  document.addEventListener("visibilitychange", () => {
    if (!document.hidden && state.film && !sending) sync();
  });
  window.addEventListener("online", () => {
    retryRemovals();
    if (state.film && !sending) sync();
  });
  // 校样入口是独立、只读的回环进程，不实例化绘图服务或接收照片。
  function proofHome() {
    set("volume", "VOL. 04 · 校样");
    set("footnote", "虚构人物 · 本机校样");
    set("lead", "12 个选择，找一位合拍的旅行搭档。用留存的虚构人物试试两种海报。");
    set("pace", "仅限离线体验 · 不上传照片 · 不消耗试画次数");
    set("upload", "出发，去答题");
    show("start", false);
    set(
      "privacyRules",
      "当前仅使用 12 套留存的虚构人物试画，与四张原始交卷图属于不同批次。答卷留在此标签页，可随时清除。所有版式和取景均在本机合成。",
    );
    set("editHint", "改答后会重新匹配，示例人物可自由换景和试装。");
    set("forget", "清除这份答卷");
    for (const [i, item] of book.studio.cases.entries()) {
      const profile = book.profiles[item.trip.split("-")[0]];
      const btn = tag("button");
      btn.append(tag("i", pad(i + 1)), tag("span", profile.name.replace(" 2027款", "")));
      btn.onclick = () => replay(item);
      $("caseLinks").append(btn);
    }
    show("replays");
    show("reviewLink", Boolean(book.studio.review));
    function replay(item) {
      clearPicture();
      editing = false;
      state = {
        ...initial(),
        page: "result",
        answers: [...item.answers],
        step: 11,
        cut: item.cut,
        guest: true,
      };
      const m = matching();
      if (!m || [m.profile, m.scene, m.look].join("-") !== item.trip) throw new Error("样片已过期");
      result();
    }
    const test = new URL(location.href).searchParams.get("case");
    const item = book.studio.cases.find((x) => x.trip === test);
    if (item) {
      history.replaceState(null, "", "/road");
      replay(item);
    }
  }
  async function begin() {
    if (typeof roadPlan === "undefined" || typeof matchTrip === "undefined") throw new Error();
    book = await api("/road/studio-book");
    recover();
    retryRemovals();
    if (book.studio.proof) proofHome();
    if (state.page === "home") page("home");
    else if (state.page === "quiz") question();
    else result();
    if (state.film) await sync();
    bar();
  }
  begin().catch(() => {
    set("loading", "照相馆暂时没有连上，请确认服务已启动。");
    const button = tag("button", "重新连接");
    button.className = "sampleLink";
    button.onclick = () => location.reload();
    $("loading").append(button);
  });
})();
