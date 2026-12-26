(() => {
  "use strict";
  const $ = (id) => document.getElementById(id);
  let storageKey;
  let book,
    round,
    match,
    timer,
    painting = 0,
    locked = false,
    fileData,
    sendBusy = false;
  const empty = () => ({
    page: "home",
    answers: [],
    step: 0,
    selected: null,
    job: null,
  });
  const pad = (n) => String(n).padStart(2, "0");
  function keep() {
    try {
      sessionStorage.setItem(storageKey, JSON.stringify(round));
    } catch {
      /* 无痕浏览仍可体验 */
    }
  }
  function recover() {
    try {
      const r = JSON.parse(sessionStorage.getItem(storageKey));
      if (
        !r ||
        !["quiz", "result"].includes(r.page) ||
        !Array.isArray(r.answers) ||
        !Number.isInteger(r.step) ||
        r.step < 0 ||
        r.step >= book.questions.length ||
        r.step > r.answers.length ||
        r.answers.length > book.questions.length ||
        r.answers.some(
          (v, i) =>
            !tripQuestion(book, r.answers, i)?.options.some((o) => o[0] === v),
        )
      )
        return empty();
      if (r.page === "result" && !matchTrip(book, r.answers)) return empty();
      return r;
    } catch {
      return empty();
    }
  }
  function picture(id) {
    return book.pictures
      ? book.pictures[id]
      : (book.album ? "/road/issue/" : "/road/") + id + ".webp";
  }
  function scene(index) {
    const id = tripQuestion(book, round.answers, index)?.scene;
    return id ? picture(book.album ? id : book.scenery.indexOf(id)) : null;
  }
  function warm(src) {
    if (!src) return;
    const next = new Image();
    next.src = src;
  }
  function page(id) {
    round.page = id;
    for (const part of ["home", "quiz", "result"]) $(part).hidden = part !== id;
    window.scrollTo(0, 0);
    keep();
  }
  function enter() {
    page("home");
    $("cover").src = picture("cover");
    warm(scene(0));
  }
  function bounce(el) {
    el.classList.remove("arrive");
    void el.offsetWidth;
    el.classList.add("arrive");
  }
  function setIssue() {
    if (!book.album) return;
    document.body.classList.add("album");
    const [code, frame, look] = book.cover.split("-");
    const p = book.profiles[code],
      loc = book.locations[p.scenes[frame]];
    $("volume").textContent = "VOL. 03";
    $("cover").alt = [
      loc.place,
      loc.subject,
      p.name,
      book.outfits[look],
      book.actions[look],
    ].join("，");
    $("coverPlace").textContent = loc.place + " · " + loc.subject;
    $("coverIssue").textContent = "ON THE ROAD";
    $("lead").replaceChildren(
      "翻过十张旅行明信片，遇见和你合拍的车。",
      document.createElement("br"),
      "最后两站，选好风景和造型，拍张合影。",
    );
    $("guideRules").textContent =
      "跟着直觉走过十站，遇见五界里的旅行搭档。最后从两处风景中选一处，再挑一个入镜动作。换景、换动作都能保留你的称号。";
    $("privacyRules").textContent =
      "本次使用旅行新刊的虚构人物和插画。答案只在当前标签页暂存，重测会清空。保存海报不包含逐题答案。新刊仅供内部试装。";
    $("editHint").textContent =
      "点一站就能改。若新路线不再包含原来的场景或动作，会请你重新选一下。";
    $("classicVersion").hidden = !!book.pictures;
  }
  function imageOption(button, q, key, label, title, index) {
    const thumb = new Image();
    thumb.alt = "";
    thumb.src = picture(key);
    thumb.dataset.asset = key;
    const words = document.createElement("span");
    const head = document.createElement("strong");
    head.textContent = title;
    const desc = document.createElement("small");
    desc.textContent = label;
    words.append(head, desc);
    button.append(thumb, words);
    if (q.axis !== "pose") return;
    const outfit = document.createElement("span");
    outfit.className = "outfit";
    outfit.textContent = " · " + book.outfits[key];
    head.append(outfit);
    if (index === 0) {
      const tag = document.createElement("em");
      tag.textContent = "推荐";
      head.append(tag);
    }
  }
  function trimTrip() {
    if (!book.album) return;
    for (let i = 10; i < round.answers.length; i++) {
      if (
        !tripQuestion(book, round.answers, i)?.options.some(
          ([key]) => key === round.answers[i],
        )
      ) {
        round.answers.length = i;
        break;
      }
    }
  }

  function question() {
    const i = round.step,
      q = tripQuestion(book, round.answers, i);
    page("quiz");
    $("back").querySelector("span").textContent = round.editing
      ? "返回结果"
      : i
        ? "上一题"
        : "返回";
    $("num").textContent = pad(i + 1);
    $("progress").value = i + 1;
    const visual = book.album && q.axis;
    $("turn").dataset.axis = visual || "";
    $("scenePrint").hidden = visual === "frame";
    if (q.scene) {
      const caption = book.album
        ? book.locations[q.scene].place +
          " · " +
          book.locations[q.scene].subject
        : q.scene;
      $("scene").src = scene(i);
      $("scene").dataset.asset = q.scene;
      $("scene").alt = caption + "风景";
      $("where").textContent = caption;
    }
    $("hint").hidden = !visual;
    $("hint").textContent =
      visual === "frame"
        ? "从你喜欢的片段里，挑了两处风景。"
        : "选一套喜欢的穿搭和动作，拍好后还可以换。";
    $("stop").textContent = "STOP  " + pad(i + 1);
    $("chapter").textContent = "第 " + pad(i + 1) + " 站  /  " + q.when;
    if (visual === "pose") {
      const compact = document.createElement("span");
      compact.className = "compactPlace";
      compact.textContent = " · " + $("where").textContent;
      $("chapter").append(compact);
    }
    $("question").textContent = q.question;
    $("options").replaceChildren(
      ...q.options.map(([code, label, title], index) => {
        const button = document.createElement("button");
        button.className = "answer";
        if (visual) imageOption(button, q, code, label, title, index);
        else {
          const letter = document.createElement("b");
          letter.textContent = "ABC"[index];
          button.append(letter, label);
        }
        button.setAttribute("aria-pressed", round.answers[i] === code);
        button.onclick = () => {
          if (locked || i !== round.step) return;
          locked = true;
          for (const opt of $("options").children)
            opt.setAttribute("aria-pressed", opt === button);
          round.answers[i] = code;
          trimTrip();
          if (!round.editing) keep();
          setTimeout(() => {
            locked = false;
            if (round.editing && round.answers.length < book.questions.length) {
              round.editing = false;
              round.step = round.answers.length;
              question();
              return;
            }
            if (round.editing || i === book.questions.length - 1) {
              if (round.editing && round.before !== code) {
                round.job = null;
                round.selected = null;
              }
              result();
            } else {
              round.step++;
              question();
            }
          }, 260);
        };
        return button;
      }),
    );
    bounce($("turn"));
    $("question").focus({ preventScroll: true });
    if (i + 1 < book.questions.length && book.questions[i + 1].scene)
      warm(scene(i + 1));
  }

  const profile = () => book.profiles[match.profile];
  const released = () => book.released?.includes(match.profile);
  const canDraw = () => !!(book.consent && released());
  const sceneOnly = () => !book.proof && !released();
  const proofOnly = () => book.proof && !released();
  const looks = () =>
    book.album
      ? tripQuestion(book, round.answers, 11).options.map((o) => o[0])
      : profile().pair.slice(match.style * 2, match.style * 2 + 2);
  const key = () => [match.profile, match.frame, round.selected].join("-");
  function result() {
    round.editing = false;
    match = matchTrip(book, round.answers);
    if (!match) return question();
    const p = profile();
    if (!released() || book.pictures) round.job = null;
    if (book.album) round.selected = match.look;
    else if (!looks().includes(round.selected))
      round.selected = looks()[p.first];
    page("result");
    $("issued").textContent =
      "你的旅行人格   /   NO. " +
      pad(Object.keys(book.profiles).indexOf(match.profile) + 1);
    $("name").textContent = p.title;
    $("labels").replaceChildren(
      ...match.labels.map((label) => {
        const tag = document.createElement("span");
        tag.textContent = "#" + label;
        return tag;
      }),
    );
    $("story").textContent = p.story;
    const moments = match.evidence
      .slice(0, 2)
      .sort((a, b) => a - b)
      .map(
        (n) =>
          book.questions[n - 1].options.find(
            ([code]) => code === round.answers[n - 1],
          )[4],
      );
    $("moments").textContent = "你" + moments[0] + "，也" + moments[1] + "。";
    $("meaning").textContent = p.line;
    $("why").open = false;
    $("traces").replaceChildren(
      ...match.traces.map((trace, i) => {
        const line = document.createElement("p"),
          label = document.createElement("strong");
        label.textContent = match.labels[i];
        line.append(label, trace);
        return line;
      }),
    );
    const styling = document.createElement("p");
    styling.id = "styling";
    $("traces").append(styling);
    controls();
    $("revise").disabled = $("restart").disabled = false;
    $("task").hidden = true;
    $("recover").hidden = true;
    $("openPhoto").hidden = !canDraw();
    $("name").focus({ preventScroll: true });
    paint();
    if (round.job) {
      status("正在恢复创作进度…", true);
      if (round.job.id) poll();
      else pending("上次提交还没有收到回执，可以用同一编号继续查询。");
    }
  }
  function controls() {
    const p = profile();
    $("vehicle").textContent = p.name;
    if (!sceneOnly()) {
      const color = document.createElement("span");
      color.textContent = " · " + p.colors[match.frame];
      $("vehicle").append(color);
    }
    $("locations").hidden = !book.album;
    if (book.album) {
      $("locations").replaceChildren(
        ...p.scenes.map((code, index) => {
          const b = document.createElement("button");
          const loc = book.locations[code];
          b.textContent = loc.place + " · " + loc.subject;
          b.setAttribute("aria-pressed", index === match.frame);
          b.onclick = () => {
            if (index === match.frame) return;
            round.answers[10] = code;
            const remembered = round.poses?.[code] || round.selected;
            round.answers[11] = loc.looks.includes(remembered)
              ? remembered
              : p.preferred[index];
            match = matchTrip(book, round.answers);
            round.selected = match.look;
            controls();
            keep();
            paint();
          };
          return b;
        }),
      );
      (round.poses ||= {})[round.answers[10]] = round.selected;
    }
    $("looks").hidden = sceneOnly();
    $("looks").replaceChildren(
      ...looks().map((look) => {
        const b = document.createElement("button");
        b.value = look;
        if (book.album) {
          const img = new Image();
          img.alt = "";
          img.src = picture(look);
          b.append(img, book.actions[look]);
          b.title = book.outfits[look] + " · " + book.actions[look];
          b.setAttribute("aria-label", b.title);
        } else {
          b.textContent =
            (look.startsWith("M") ? "男款 · " : "女款 · ") + book.outfits[look];
        }
        b.onclick = () => {
          if (look === round.selected || round.job) return;
          round.selected = look;
          if (book.album) {
            round.answers[11] = look;
            round.poses[round.answers[10]] = look;
            match = matchTrip(book, round.answers);
          }
          keep();
          paint();
        };
        return b;
      }),
    );
  }
  function paint(url) {
    const turn = ++painting,
      id = key(),
      poster = $("poster"),
      save = $("save");
    const src =
      url ||
      (book.pictures
        ? picture(id)
        : (book.album ? "/road/issue/" : "/road/sample/") + id + ".png");
    const setting = profile().scenes[match.frame],
      outfit = book.outfits[round.selected];
    const loc = book.locations?.[setting];
    if (book.album) {
      $("styling").textContent =
        "你选了" +
        loc.place +
        "的「" +
        loc.subject +
        "」，想" +
        book.phrases[round.selected] +
        "。这张照片里，你穿的是" +
        outfit +
        "。";
    } else if (sceneOnly()) {
      $("styling").textContent =
        "为你选了" +
        setting +
        "作背景，搭配" +
        outfit +
        "。这款车型的合照还在准备，先送你一张风景版。";
    } else {
      $("styling").textContent =
        (match.frame
          ? "你想看近处的细节，画面就停在"
          : "你想给想象留点天空，于是选了") +
        setting +
        "。" +
        (match.style
          ? "你想认真赴约，给你搭了"
          : "你喜欢风里抓拍的自在，给你搭了") +
        outfit +
        "。";
    }
    for (const b of $("looks").children)
      b.setAttribute("aria-pressed", b.value === round.selected);
    poster.hidden = true;
    $("mount").setAttribute("aria-busy", "true");
    $("develop").hidden = false;
    $("develop").textContent = "正在冲印「" + profile().title + "」…";
    $("reloadPic").hidden = true;
    $("share").hidden = true;
    save.removeAttribute("href");
    save.setAttribute("aria-disabled", "true");
    const image = new Image();
    image.onload = () => {
      if (turn !== painting) return;
      poster.src = src;
      poster.alt = [
        profile().title,
        (book.album ? profile().quotes[match.frame] : profile().quote).replace(
          /。$/,
          "",
        ),
        profile().name,
        ...(book.album
          ? [loc.place, loc.subject, book.actions[round.selected]]
          : [setting]),
        ...(sceneOnly()
          ? ["风景海报"]
          : [book.outfits[round.selected], url ? "自拍合照" : "示例人物"]),
      ].join("，");
      $("develop").hidden = true;
      $("mount").setAttribute("aria-busy", "false");
      poster.hidden = false;
      save.href = src;
      save.download =
        "我的旅行人格-" +
        profile().title +
        (book.album
          ? "-" + loc.place + "-" + book.actions[round.selected]
          : "") +
        (book.pictures ? ".webp" : ".png");
      save.setAttribute("aria-disabled", "false");
      $("share").hidden =
        proofOnly() || !navigator.canShare || !navigator.share;
      $("tip").textContent = url
        ? "合照保留 24 小时，记得及时保存"
        : book.album
          ? "旅行新刊 · 虚构人物，仅供内部试装"
          : sceneOnly()
            ? "这款车的合照还在准备，先收下这张风景版吧"
            : proofOnly()
              ? "本地试样 · 车色待审，仅供内部体验"
              : "这是示例人物，长按海报也能保存";
      bounce(poster);
    };
    image.onerror = () => {
      if (turn !== painting) return;
      $("develop").textContent = "海报暂时没能加载，称号已经保留";
      $("mount").setAttribute("aria-busy", "false");
      $("reloadPic").hidden = false;
      $("reloadPic").onclick = () => paint(url);
    };
    image.src = src;
  }

  $("help").onclick = () => $("rules").showModal();
  $("got").onclick = () => $("rules").close();
  $("start").onclick = question;
  $("back").onclick = () => {
    if (locked) return;
    if (round.editing) return result();
    if (round.step === 0) return enter();
    round.step--;
    question();
  };
  $("revise").onclick = () => {
    $("stops").replaceChildren(
      ...book.questions.map((_, i) => {
        const q = tripQuestion(book, round.answers, i);
        const opt = q.options.find(([code]) => code === round.answers[i]);
        const stop = document.createElement("button");
        const label = document.createElement("strong");
        label.textContent = pad(i + 1) + "  " + q.when;
        stop.append(label, opt[1]);
        stop.onclick = () => {
          if (round.job && !confirm("改选后会离开当前合照，请先保存。继续吗？"))
            return;
          $("answers").close();
          round.editing = true;
          round.before = round.answers[i];
          round.step = i;
          question();
        };
        return stop;
      }),
    );
    $("answers").showModal();
    $("answers").scrollTop = 0;
  };
  $("keepTrip").onclick = () => $("answers").close();
  $("restart").onclick = () => {
    if (
      round.job &&
      !confirm(
        round.job.id
          ? "重新测试会离开当前合照，保存好了吗？"
          : "上次创作可能仍在进行。重新测试将不再跟踪这次提交，确定离开吗？",
      )
    )
      return;
    clearTimeout(timer);
    round = empty();
    question();
  };
  $("share").onclick = async () => {
    try {
      const blob = await (await fetch($("save").href)).blob();
      const files = [new File([blob], $("save").download, { type: blob.type })];
      if (!navigator.canShare({ files })) throw new Error();
      await navigator.share({
        files,
        title: "我的旅行人格 · " + profile().title,
      });
    } catch (e) {
      if (e.name !== "AbortError")
        $("tip").textContent = "当前浏览器不支持分享图片，保存后发给朋友吧";
    }
  };

  // 确认前只读本机照片，不落浏览器存储。任务恢复只依赖编号。
  function ready() {
    $("submit").disabled = !fileData || !$("agree").checked || sendBusy;
  }
  function resetFile() {
    fileData = null;
    $("selfie").removeAttribute("src");
    $("selfie").hidden = true;
    $("agree").checked = false;
    $("pickLabel").textContent = "选择一张本人正面单人照";
    ready();
  }
  $("openPhoto").onclick = () => {
    if (!canDraw()) return;
    $("portrait").reset();
    resetFile();
    $("warning").hidden = true;
    $("lookNote").textContent =
      "将按当前" +
      $("looks").querySelector("[aria-pressed=true]").textContent +
      "绘制人物，保留你的称号、车色和风景。";
    $("studio").showModal();
  };
  $("agree").onchange = ready;
  $("cancel").onclick = () => $("studio").close();
  $("studio").oncancel = (e) => {
    if (sendBusy) e.preventDefault();
  };
  $("studio").onclose = () => {
    $("portrait").reset();
    resetFile();
  };
  $("file").onchange = async () => {
    resetFile();
    const file = $("file").files[0];
    if (!file) return;
    const url = URL.createObjectURL(file);
    try {
      $("warning").hidden = true;
      const img = new Image();
      img.src = url;
      await img.decode();
      if ($("file").files[0] !== file || !$("studio").open) return;
      const scale = Math.min(1, 1600 / Math.max(img.width, img.height));
      const canvas = document.createElement("canvas");
      canvas.width = Math.round(img.width * scale);
      canvas.height = Math.round(img.height * scale);
      canvas.getContext("2d").drawImage(img, 0, 0, canvas.width, canvas.height);
      fileData = canvas.toDataURL("image/jpeg", 0.92);
      $("selfie").src = fileData;
      $("selfie").hidden = false;
      $("pickLabel").textContent = "更换照片";
      ready();
    } catch {
      $("warning").hidden = false;
      $("warning").textContent = "照片读取失败，请选择 JPG、PNG 或 WebP";
    } finally {
      URL.revokeObjectURL(url);
    }
  };
  async function api(path, data) {
    const response = await fetch(path, {
      signal: globalThis.AbortSignal?.timeout?.(20000),
      ...(data
        ? {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify(data),
          }
        : {}),
    });
    const json = await response.json();
    if (!response.ok)
      throw Object.assign(new Error(json.error), { status: response.status });
    return json;
  }
  function status(text, busy) {
    $("task").hidden = false;
    $("task").textContent = text;
    $("openPhoto").hidden = busy || !canDraw();
    $("revise").disabled = $("restart").disabled = busy;
    for (const b of $("looks").children) b.disabled = busy;
  }
  function pending(text) {
    status(text, true);
    $("recover").hidden = false;
    $("restart").disabled = false;
    $("recover").disabled = false;
  }
  function failed(text) {
    round.job = null;
    keep();
    status(text, false);
    $("recover").hidden = true;
  }
  async function poll() {
    clearTimeout(timer);
    const job = round.job;
    try {
      const task = await api("/api/tasks/" + job.id);
      if (job !== round.job) return;
      if (task.trip !== key())
        return failed("作品与当前搭配不一致，请重新确认。");
      if (task.stage === "failed")
        return failed("这次合照没能完成。你的称号和示例海报还在。");
      if (task.stage === "done") {
        status("你的 AI 合照已完成", true);
        $("revise").disabled = $("restart").disabled = false;
        paint(task.result_url);
        return;
      }
      status(
        task.ahead && task.stage === "queued"
          ? "前面还有 " + task.ahead + " 份创作"
          : task.message,
        true,
      );
      timer = setTimeout(poll, 2400);
    } catch (e) {
      if (job !== round.job) return;
      if (e.status === 404) return failed("合照已过期或不在当前浏览器。");
      status("暂时连不上，正在恢复进度…", true);
      timer = setTimeout(poll, 5000);
    }
  }
  async function create() {
    $("recover").hidden = true;
    status("正在确认创作任务…", true);
    const job = round.job;
    try {
      const reply = await api("/road/tasks", job.request);
      job.id = reply.task_id;
      delete job.request;
      keep();
      poll();
    } catch (e) {
      if (e.status && e.status < 500) return failed(e.message);
      pending("暂时没有收到回执，请用同一编号继续，避免重复创作。");
    }
  }
  $("recover").onclick = create;
  $("portrait").onsubmit = async (e) => {
    e.preventDefault();
    if (!canDraw() || sendBusy || !fileData || !$("agree").checked || round.job)
      return;
    sendBusy = true;
    $("submit").textContent = "正在上传…";
    $("file").disabled = $("cancel").disabled = $("agree").disabled = true;
    ready();
    try {
      const request_id = Array.from(
        crypto.getRandomValues(new Uint8Array(16)),
        (v) => v.toString(16).padStart(2, "0"),
      ).join("");
      const consent = book.consent;
      const { photo_id } = await api("/road/photos", {
        image: fileData,
        consent,
      });
      round.job = { request: { request_id, photo_id, consent, trip: key() } };
      keep();
      $("studio").close();
      await create();
    } catch (err) {
      $("warning").hidden = false;
      $("warning").textContent = err.status
        ? err.message
        : "上传未完成，请检查网络再试。";
    } finally {
      sendBusy = false;
      $("submit").textContent = "确认上传并生成";
      $("file").disabled = $("cancel").disabled = $("agree").disabled = false;
      ready();
    }
  };
  async function begin() {
    try {
      const classic =
        new URLSearchParams(location.search).get("classic") === "1";
      book =
        window.tripBook ||
        (await api(classic ? "/road/classic-book" : "/road/book"));
      storageKey = book.album ? "hima.trip.3" : "hima.trip.2";
      setIssue();
      round = recover();
      $("loading").hidden = true;
      if (round.page === "result") result();
      else if (round.page === "quiz") question();
      else enter();
    } catch {
      $("loading").hidden = false;
      $("loading").textContent = "车票没能加载。";
      const retry = document.createElement("button");
      retry.textContent = "重新连接";
      retry.onclick = begin;
      $("loading").append(retry);
    }
  }
  begin();
})();
