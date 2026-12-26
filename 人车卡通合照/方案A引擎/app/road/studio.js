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
    currentID = "";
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
      if (s.selected && !book.plan.spots[s.selected.look]?.includes(s.selected.scene)) s.selected = null;
      if (!s.film || s.authorized !== book.studio.consent || s.answers.length >= 3) s.authorized = "";
      editing = s.page === "quiz" && s.answers.length === 12 && s.editing === true;
      state = s;
    } catch {}
  }
  function page(name) {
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
      state.selected = { look: state.pending, scene: state.selected?.scene || "" };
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
    if (!state.guest) clearPicture();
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
    if (!state.film || submitting) return;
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
    if (!state.film || !look || submitting || inFlight() || ready(look)) return;
    submitting = true;
    missing = networkLost = false;
    state.authorized = "";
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
      if (!e.status || e.status === 409) return sync();
      issue = e.message;
      if (e.status === 429) refreshBalance();
    }
    schedule();
    bar();
    if (state.page === "result") result(false);
  }
  function autoDraw() {
    if (state.authorized === book.studio.consent && state.answers.length >= 3)
      draw(roadPlan.costume(book, state.answers, state.cut));
  }
  function redraw(look) {
    if (!state.film) return openPhoto();
    if (submitting || inFlight()) return toast("这套还在画，完成后可以再换。");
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
        " 元调试预算。已画好的造型仍可切回。",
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
    try {
      await removeFilm(state.film);
    } catch {
      return toast("暂时无法清除服务中的照片，请检查连接后重试。");
    }
    forgetLocal();
    clearPicture();
    state = initial();
    editing = false;
    issue = "";
    $("rules").close();
    page("home");
    bar();
    refreshBalance();
  }
  function leave() {
    if (!state.film && !state.answers.length) return reset();
    ask(
      "结束这趟旅行？",
      "将清除此轮答卷和本机暂存的照片、人物。请先保存喜欢的海报。已经发出的绘制无法撤回。",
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
    sending = false;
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
    if (!heic && !/^image\/(jpeg|png|webp)$/i.test(file.type))
      throw new Error("支持 JPG、PNG、WebP 或 HEIC");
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
            "本机暂存裁切照和作品，30 分钟后清除。试画 1 次，预留 " +
            (book.studio.unit / 100).toFixed(2) +
            " 元项目预算。"
        : "先在这里预览，确认前不会上传。" + timing + "也可以只用示例人物，不用传照片。",
    );
    submitState();
  }
  function submitState() {
    $("submit").disabled =
      sending || !photo || !$("agree").checked || !$("range").querySelector(":checked");
  }
  function openPhoto() {
    if (!book.studio.remaining) return toast("项目试画次数已用完，可以先看示例海报。");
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
  $("cancel").onclick = () => $("studio").close();
  $("studio").oncancel = (e) => {
    if (sending) e.preventDefault();
  };
  $("studio").onclose = () => {
    picking++;
    photo = "";
    $("selfie").removeAttribute("src");
    $("portrait").reset();
  };
  $("portrait").onsubmit = async (e) => {
    e.preventDefault();
    if ($("submit").disabled) return;
    const cut = $("range").querySelector(":checked").value;
    const previous = state.film;
    sending = true;
    for (const id of ["range", "cancel", "file", "submit", "agree"]) $(id).disabled = true;
    show("warning", false);
    set("submit", "正在检查照片…");
    try {
      const next = await api("/road/films", {
        request_id: uid(),
        image: photo,
        consent: book.studio.consent,
      });
      if (previous)
        try {
          await removeFilm(previous);
        } catch (e) {
          await removeFilm(next.id);
          throw e;
        }
      forgetLocal();
      clearPicture();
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
      set("warning", err.message);
      show("warning");
      $("agree").checked = false;
      set("submit", "重新确认");
      $("warning").scrollIntoView({ block: "nearest" });
    } finally {
      sending = false;
      for (const id of ["range", "cancel", "file", "agree"]) $(id).disabled = false;
      submitState();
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
          if (editing) state.selected = null;
          if (i === 2) autoDraw();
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
    state.selected = { look, scene };
    renderError = "";
    result(false);
  }
  function clearPicture() {
    printing++;
    currentID = "";
    lastPicture = null;
    if (photoURL) URL.revokeObjectURL(photoURL);
    photoURL = "";
    photoBlob = null;
    $("poster").removeAttribute("src");
    $("detail").removeAttribute("src");
    $("save").removeAttribute("href");
    $("save").setAttribute("aria-disabled", "true");
    show("poster", false);
    show("share", false);
    show("develop", false);
    renderError = "";
  }
  function shareFile() {
    return new File([photoBlob], $("save").download, { type: "image/png" });
  }
  async function printPhoto(pick) {
    const pathID = [matching().profile, pick.scene, pick.look].join("-");
    const ref = (pick.mine ? path() : "/road/print") + "/" + pathID + ".png";
    if (currentID === ref) return;
    currentID = ref;
    const n = ++printing;
    set("develop", "正在冲印你的旅行海报…");
    const viewer = $("poster");
    let tmp;
    show("develop");
    $("mount").setAttribute("aria-busy", "true");
    $("save").setAttribute("aria-disabled", "true");
    $("enlarge").disabled = true;
    show("share", false);
    renderError = "";
    const abort = new AbortController(),
      timer = setTimeout(() => abort.abort(), 25000);
    try {
      const r = await fetch(ref, { cache: "no-store", signal: abort.signal });
      if (n !== printing) return;
      if (r.status === 404 && pick.mine) return expired();
      if (!r.ok || r.headers.get("Content-Type") !== "image/png") throw new Error();
      const blob = await r.blob();
      const temp = new Image();
      temp.src = tmp = URL.createObjectURL(blob);
      await temp.decode();
      if (n !== printing) return;
      if (temp.naturalWidth !== 1320 || temp.naturalHeight !== 1650) throw new Error();
      if (photoURL) URL.revokeObjectURL(photoURL);
      photoBlob = blob;
      photoURL = tmp;
      tmp = null;
      viewer.src = photoURL;
      lastPicture = { ...pick, profile: matching().profile };
      const p = book.profiles[matching().profile];
      viewer.alt =
        (pick.mine ? "我的" : "示例人物") +
        "旅行海报，" +
        p.title +
        "和" +
        p.name +
        "在" +
        place(pick.scene) +
        "，" +
        book.outfits[pick.look] +
        "，" +
        book.actions[pick.look];
      viewer.classList.remove("arrive");
      void viewer.offsetWidth;
      viewer.classList.add("arrive");
      show("poster");
      $("enlarge").disabled = false;
      $("save").href = photoURL;
      $("save").download = p.title + "-" + p.name + (pick.mine ? "" : "-示例") + ".png";
      $("save").removeAttribute("aria-disabled");
      show("share", Boolean(navigator.share && navigator.canShare?.({ files: [shareFile()] })));
    } catch {
      if (n !== printing) return;
      renderError = "这次冲印没成功。可以再试，不会重新绘制人物。";
      if (lastPicture?.mine === pick.mine && lastPicture.profile === matching().profile) {
        // 只允许回到本轮同一人物的上一张，不能把示例图放到自拍结果中。
        $("enlarge").disabled = false;
        $("save").removeAttribute("aria-disabled");
        set(
          "tip",
          "仍显示上一张 · " +
            book.locations[lastPicture.scene].place +
            " · " +
            book.outfits[lastPicture.look],
        );
      } else show("poster", false);
      notice();
      set("develop", "海报暂时没有印出来");
      toast(renderError);
    } finally {
      clearTimeout(timer);
      if (tmp) URL.revokeObjectURL(tmp);
      if (n === printing) {
        $("mount").setAttribute("aria-busy", "false");
        show("develop", !!renderError);
        if (!renderError) set("develop", "正在冲印你的旅行海报…");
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
      if (state.film && state.pending && (missing || shot(state.pending)?.stage === "failed")) {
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
      text = msg + "，这张海报仍可保存。";
    } else if (mode?.mine && mode.look !== initialLook && !ready(initialLook)) {
      text = "保留了已经画好的造型。新的答案也很适合「" + book.outfits[initialLook] + "」。";
      if (book.studio.remaining) offer("看看新推荐", () => redraw(initialLook));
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
    if (resetPosition) page("result");
    if (state.page !== "result") return;
    const waiting = !pick,
      canDraw = book.studio.remaining > 0;
    const drawing = state.film && !issue && (state.pending || !status);
    $("result").classList.toggle("waiting", waiting);
    $("result").querySelector(".photo").hidden = waiting;
    show("waiting", waiting);
    show("addPhoto", !waiting && !pick.mine && canDraw);
    show("swapPhoto", Boolean(state.film && canDraw && !drawing && (!pick || pick.mine)));
    if (waiting) {
      set("titleWait", p.title);
      set("noteWait", p.story);
      const line = drawing
        ? (progressText() || "正在确认绘制进度") + "，完成后自动揭晓。"
        : state.film
          ? "答卷已保留。"
          : canDraw
            ? "你的旅行搭档已选好。留张自拍，一起入画吧。"
            : "本轮试画已用完，你还可以看示例海报。";
      set("drawState", line);
      $("drawState").classList.toggle("live", Boolean(drawing));
      show("later", !state.film && canDraw);
      show("guest", !drawing);
      $("guest").className = !canDraw ? "primary wide" : "sampleLink";
      if (resetPosition) $("titleWait").focus({ preventScroll: true });
    } else {
      state.selected = { look: pick.look, scene: pick.scene };
      show(
        "original",
        !inFlight() && (pick.scene !== m.scene || pick.look !== m.look) && (!pick.mine || ready(m.look)),
      );
      set(
        "tip",
        (pick.mine ? "本人 AI 合照" : "示例人物试装") +
          "　·　" +
          book.locations[pick.scene].place +
          "　·　" +
          book.outfits[pick.look],
      );
      printPhoto(pick);
      if (resetPosition) $("name").focus({ preventScroll: true });
    }
    set("issued", "你的旅行人格　/　NO. " + pad(Object.keys(book.profiles).indexOf(m.profile) + 1));
    set("name", p.title);
    set("story", p.story);
    $("labels").replaceChildren(...m.labels.map((l) => tag("span", "#" + l)));
    const lines = m.evidence
      .slice(0, 2)
      .sort((a, b) => a - b)
      .map((n) => option(n - 1)[4]);
    set("vehicle", p.name);
    set("meaning", p.line);
    set("moments", "你" + lines[0] + "，也" + lines[1] + "。");
    if (resetPosition) $("why").open = false;
    $("traces").replaceChildren(
      ...m.traces.map((t, i) => {
        const a = tag("p");
        a.append(tag("strong", m.labels[i]), t);
        return a;
      }),
    );
    if (pick) {
      const style = tag("p");
      style.append(
        tag("strong", "画面"),
        book.locations[pick.scene].prompt +
          "。" +
          book.outfits[pick.look] +
          " · " +
          book.actions[pick.look] +
          "。",
      );
      $("traces").append(style);
    }
    notice();
    bar();
    keep();
  }
  function collection(kind) {
    const pick = pickResult();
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
        b.disabled = !!(clothes && pick.mine && !mine && (inFlight() || !book.studio.remaining));
        b.onclick = () => {
          $("collection").close();
          if (current) return;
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
    issue = "";
    result();
  };
  $("restart").onclick = $("forget").onclick = leave;
  $("upload").onclick = () => (book.studio.remaining ? openPhoto() : question());
  $("start").onclick = () => question();
  $("help").onclick = () => {
    $("rules").showModal();
    bar();
    refreshBalance();
  };
  $("got").onclick = () => $("rules").close();

  function zoom(fit) {
    const frame = $("viewFrame");
    frame.classList.toggle("fit", fit);
    set("shrink", fit ? "看细节" : "查看全图");
    requestAnimationFrame(() => {
      frame.scrollLeft = Math.max(0, frame.scrollWidth * 0.74 - frame.clientWidth / 2);
      frame.scrollTop = Math.max(0, frame.scrollHeight * 0.37 - frame.clientHeight / 2);
    });
  }
  $("enlarge").onclick = $("poster").onclick = () => {
    if (!photoURL || $("enlarge").disabled) return;
    $("detail").src = photoURL;
    $("detail").alt = $("poster").alt;
    $("largeView").showModal();
    $("detail")
      .decode()
      .then(() => zoom(false))
      .catch(() => $("largeView").close());
  };
  $("closeView").onclick = () => $("largeView").close();
  $("shrink").onclick = () => zoom(!$("viewFrame").classList.contains("fit"));
  $("share").onclick = async () => {
    try {
      await navigator.share({ files: [shareFile()] });
    } catch (e) {
      if (e.name !== "AbortError") toast("可以先保存海报，再从相册分享。");
    }
  };
  $("save").onclick = (e) => {
    if ($("save").getAttribute("aria-disabled") === "true") e.preventDefault();
  };
  document.addEventListener("visibilitychange", () => {
    if (!document.hidden && state.film && !sending) sync();
  });
  window.addEventListener("online", () => {
    if (state.film && !sending) sync();
  });
  async function begin() {
    if (typeof roadPlan === "undefined" || typeof matchTrip === "undefined") throw new Error();
    book = await api("/road/studio-book");
    recover();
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
