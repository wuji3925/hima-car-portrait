(() => {
  "use strict";
  const $ = (id) => document.getElementById(id);
  let storageKey, studio, uploadId, slowTimer;
  const own = () => Boolean(studio && round.ticket);
  const localArt = () => book.selfie?.provider === "travel-local";
  const requestId = () =>
    Array.from(crypto.getRandomValues(new Uint8Array(16)), (v) =>
      v.toString(16).padStart(2, "0"),
    ).join("");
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
        !["home", "quiz", "darkroom", "result"].includes(r.page) ||
        (r.page === "home" && !r.ticket && !r.pending) ||
        (r.pending &&
          (!studio ||
            !/^[a-f0-9]{32}$/.test(r.pending.id) ||
            !["", "M", "F"].includes(r.pending.cut))) ||
        (r.ticket &&
          (!studio ||
            !/^[a-f0-9]{32}$/.test(r.ticket) ||
            !["", "M", "F"].includes(r.cut))) ||
        (book.album && r.job) ||
        (r.page === "darkroom" && !book.album) ||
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
      if (
        (["darkroom", "result"].includes(r.page) || r.editing) &&
        !matchTrip(book, r.answers, r.cut)
      )
        return empty();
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
    clearTimeout(slowTimer);
    round.page = id;
    if (studio) {
      document.body.classList.toggle("personal", own());
      $("forget").hidden = !own();
      $("swapPhoto").hidden = !own();
      $("restart").textContent = own() ? "用这张重测" : "再测一次";
      $("upload").querySelector("span").textContent = own()
        ? "继续答题"
        : "用自拍出发";
      $("start").textContent = own() ? "换一张自拍" : "用示例人物体验";
      $("footnote").hidden = id === "darkroom";
    }
    for (const part of ["home", "quiz", "darkroom", "result"])
      $(part).hidden = part !== id;
    window.scrollTo(0, 0);
    keep();
  }
  function enter() {
    page("home");
    $("cover").src = localArt() ? "/road/journey.webp" : picture("cover");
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
      "跟着直觉，走过十二个旅行瞬间。",
      document.createElement("br"),
      "最后一站，揭晓你的称号和人车合影。",
    );
    $("guideRules").textContent =
      "每一站，选一个最像你的回答。答完十二题，一起揭晓你的旅行称号、五界搭档和专属海报。没有标准答案，跟着第一感觉走就好。";
    $("privacyRules").textContent =
      "本次使用旅行新刊的虚构人物和插画。答案只在当前标签页暂存，重测会清空。保存海报不包含逐题答案。新刊仅供内部试装。";
    $("editHint").textContent =
      "点一站就能改。改选后会重新匹配海报，其他答案都会保留。";
    $("classicVersion").hidden = !!book.pictures;
    if (!book.selfie) return;
    studio = new TripPortrait(book.selfie, api, showStage);
    document.body.classList.add("has-studio");
    $("upload").hidden = false;
    $("start").className = "sampleLink";
    $("lead").replaceChildren(
      "用一张自拍，走进这趟旅行。",
      document.createElement("br"),
      "你答题时，我们把你画进故事里。",
    );
    $("pace").textContent = "12 道情境题  ·  约 1 分钟  ·  答完揭晓";
    $("guideRules").textContent =
      "确认上传后就能开始答题，人物会同时绘制。答完一起揭晓你的称号、五界搭档和旅行海报。换景、换造型和改答案都能沿用这次的人物。";
    const cloud = book.selfie.provider === "seedream55-travel";
    $("policy").textContent = cloud
      ? "确认后，本站将单人照裁切发送至火山方舟绘制人物，服务商按其规则处理。每次新上传预占一次额度，失败不自动重试。本站不保存原照，人物暂存 30 分钟。"
      : "仅在本机绘制，不保存原照。人物保留半小时，可在「玩法」里提前清除。";
    $("privacyRules").textContent =
      $("policy").textContent + " 答案只在本标签页暂存。试装海报仅供内部体验。";
    $("photoTitle").textContent = "把你画进旅途";
    $("rollHeader").hidden = false;
    if (localArt()) {
      $("examplePhoto").src = "/road/original.webp";
      $("exampleDrawing").src = "/road/portrait.webp";
      $("coverIssue").textContent = "AI 画像示例";
    }
    // 支持能在本机解码 HEIC 的系统相册，发送前一律转换为 JPEG。
    $("file").accept = "image/jpeg,image/png,image/webp,image/heic,image/heif";
    $("lookNote").textContent = "用清晰的正面单人照，尽量拍全头发。";
    $("cameraIcon").removeAttribute("hidden");
    $("submit").textContent = "上传并开始答题";
    $("cancel").setAttribute("aria-label", "关闭自拍窗口");
    $("cancel").textContent = "×";
    $("range").onchange = ready;
  }

  // 放大使用已经画好的原图，绝不为了看细节再次上传或重画。
  function closeView() {
    $("largeView").close();
    $("detail").removeAttribute("src");
    $("detail").alt = "";
  }
  function zoom(large, x = 0.745, y = 0.39) {
    const view = $("viewFrame");
    view.classList.toggle("fit", !large);
    $("shrink").textContent = large ? "查看全图" : "放大";
    view.scrollLeft = view.scrollWidth * x - view.clientWidth / 2;
    view.scrollTop = view.scrollHeight * y - view.clientHeight / 2;
  }
  function inspectPoster(event) {
    const poster = $("poster");
    if (!own() || poster.hidden || !poster.naturalWidth) return;
    const rect = poster.getBoundingClientRect();
    const tapped = event.target === poster;
    $("detail").alt = poster.alt;
    $("detail").src = poster.src;
    $("largeView").showModal();
    zoom(
      true,
      tapped ? (event.clientX - rect.left) / rect.width : undefined,
      tapped ? (event.clientY - rect.top) / rect.height : undefined,
    );
  }
  $("enlarge").onclick = inspectPoster;
  $("shrink").onclick = () => zoom($("viewFrame").classList.contains("fit"));
  $("closeView").onclick = closeView;
  $("largeView").oncancel = closeView;
  $("largeView").onclick = (e) => {
    if (e.target === $("largeView")) closeView();
  };

  function forgetPrevious() {
    $("previousPrint").hidden = true;
    $("previousPrint").removeAttribute("src");
  }

  function clearArtwork() {
    closeView();
    $("enlarge").hidden = true;
    forgetPrevious();
    $("poster").removeAttribute("src");
    $("poster").alt = "";
    $("poster").hidden = true;
    $("looks").replaceChildren();
    $("save").removeAttribute("href");
    $("save").setAttribute("aria-disabled", "true");
    $("share").hidden = true;
  }

  function unavailable(stage) {
    painting++;
    page("darkroom");
    $("darkroom").classList.remove("waiting");
    $("brush").hidden = true;
    $("printTitle").textContent = "答卷已保留";
    $("printNote").textContent =
      stage === "expired"
        ? "这次的人物已清除。选一张自拍，直接取回你的专属海报。"
        : "这张照片没能画好。换张清楚的正面照，就能直接揭晓。";
    $("printNote").hidden = $("late").hidden = false;
    $("again").hidden = true;
  }

  function showStage(stage) {
    const text = {
      queued: "照片已收到",
      painting: "正在画你的肖像",
      finishing: "正在调整人物光影",
      ready: "人物已就绪",
      failed: "请更换自拍",
      expired: "人物已过期",
      offline: "正在恢复连接",
    };
    $("footnote").textContent = text[stage] || "正在绘制人物";
    if (round.page === "darkroom" && ($("late").hidden || $("again").hidden)) {
      const steps = studio.ticket?.steps;
      $("brush").hidden = stage !== "painting" || !steps;
      if (!$("brush").hidden) {
        $("brush").max = steps[1];
        $("brush").value = steps[0];
      }
      if (["queued", "painting", "finishing", "ready"].includes(stage))
        $("printTitle").textContent =
          stage === "ready" ? "正在冲印你的旅行海报" : text[stage];
    }
    $("footnote").className = stage === "ready" ? "finished" : "ongoing";
    const lost = stage === "expired" || stage === "failed";
    $("reshoot").hidden = !lost;
    if (lost) {
      clearArtwork();
      if (round.page === "result" || round.page === "darkroom")
        unavailable(stage);
    }
  }

  function openRoll() {
    if (sendBusy || locked) return;
    if (round.pending) return resumeUpload();
    $("portrait").reset();
    resetFile();
    $("warning").hidden = true;
    $("submit").textContent =
      round.answers.length === 12
        ? "上传并揭晓海报"
        : round.answers.length
          ? "上传并继续答题"
          : "上传并开始答题";
    if (own()) $("portrait").elements.namedItem("cut").value = round.cut;
    $("studio").showModal();
    $("studio").scrollTop = 0;
    // 选照片时只让本机载入模型，空请求不带照片、版型、答卷或绘制编号。
    if (localArt() && book.selfie.preload)
      api("/road/preload", {}).catch(() => {});
  }

  async function leavePortrait(sample = false) {
    if (!own() || sendBusy || locked) return;
    sendBusy = true;
    const note = sample ? $("printNote") : $("privacyRules");
    try {
      await studio.remove();
      painting++;
      $("rules").close();
      $("answers").close();
      clearArtwork();
      $("reshoot").hidden = true;
      $("footnote").className = "";
      $("footnote").textContent = "鸿蒙智行";
      const answers = round.answers;
      round = empty();
      if (sample) {
        round.answers = answers;
        round.step = 11;
        result(true);
      } else enter();
    } catch {
      note.hidden = false;
      note.textContent =
        "还没有收到删除回执。请检查连接后重试，人物也会自动过期。";
    } finally {
      sendBusy = false;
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
    const caption = book.album
      ? book.locations[q.scene].place + " · " + book.locations[q.scene].subject
      : q.scene;
    $("scene").src = scene(i);
    $("scene").alt = caption + "风景";
    $("where").textContent = caption;
    $("stop").textContent = "STOP  " + pad(i + 1);
    $("chapter").textContent = "第 " + pad(i + 1) + " 站  /  " + q.when;
    // 让短引文在小屏上保持完整，仍按文本渲染题库。
    $("question").replaceChildren(
      ...(book.album && i >= 10
        ? q.question.match(/[^，。？]+[，。？]?/g)
        : [q.question]
      ).map((part) => {
        if (!book.album || i < 10) return part;
        const phrase = document.createElement("span");
        phrase.textContent = part;
        return phrase;
      }),
    );
    $("options").replaceChildren(
      ...q.options.map(([code, label], index) => {
        const button = document.createElement("button");
        button.className = "answer";
        const letter = document.createElement("b");
        letter.textContent = "ABC"[index];
        button.append(letter, label);
        button.setAttribute("aria-pressed", round.answers[i] === code);
        button.onclick = () => {
          if (locked || i !== round.step) return;
          locked = true;
          for (const opt of $("options").children)
            opt.setAttribute("aria-pressed", opt === button);
          round.answers[i] = code;
          if (
            own() &&
            ((!round.editing && i === 11) ||
              (round.editing && round.before !== code))
          ) {
            // 按下最后一个答案立即合成，复用选项反馈及盖章动画的这段时间。
            const next = matchTrip(book, round.answers, round.cut);
            if (!["expired", "failed"].includes(studio.ticket.stage))
              studio
                .print([next.profile, next.frame, next.look].join("-"))
                .catch(() => {});
            round.page = "darkroom";
            delete round.frame;
            delete round.poses;
            round.selected = null;
            keep();
          } else if (!round.editing) keep();
          setTimeout(
            () => {
              locked = false;
              if (round.editing || i === book.questions.length - 1) {
                const changed = round.editing && round.before !== code;
                if (changed) {
                  round.job = null;
                  round.selected = null;
                  delete round.frame;
                  delete round.poses;
                }
                result(!round.editing || changed);
              } else {
                round.step++;
                question();
              }
            },
            own() && (i === 11 || round.editing) ? 65 : 260,
          );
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
  // 试装仅改变显示中的海报。原始匹配与十二个回答始终保持独立。
  const activeFrame = () => (book.album ? round.frame : match.frame);
  const locationId = () => profile().scenes[activeFrame()];
  const looks = () => {
    if (!book.album)
      return profile().pair.slice(match.style * 2, match.style * 2 + 2);
    const first =
      activeFrame() === match.frame
        ? match.look
        : profile().preferred[activeFrame()];
    const list = [...new Set([first, ...book.locations[locationId()].looks])];
    if (own() && round.cut)
      return [
        ...list.filter((k) => k.startsWith(round.cut)),
        ...list.filter((k) => !k.startsWith(round.cut)),
      ];
    return list;
  };
  const key = () => [match.profile, activeFrame(), round.selected].join("-");
  const customized = () =>
    book.album &&
    (activeFrame() !== match.frame || round.selected !== match.look);
  function result(reveal = false) {
    if (own() && ["expired", "failed"].includes(studio.ticket.stage)) {
      unavailable(studio.ticket.stage);
      return;
    }
    round.editing = false;
    match = matchTrip(book, round.answers, round.cut);
    if (!match) return question();
    const p = profile();
    if (!released() || book.pictures) round.job = null;
    if (book.album) {
      if (![0, 1].includes(round.frame)) round.frame = match.frame;
      if (!looks().includes(round.selected)) round.selected = looks()[0];
      if (
        !round.poses ||
        typeof round.poses !== "object" ||
        Array.isArray(round.poses)
      )
        round.poses = {};
    } else if (!looks().includes(round.selected))
      round.selected = looks()[p.first];
    const intro = book.album && reveal;
    page(intro ? "darkroom" : "result");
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
    if (!intro) $("name").focus({ preventScroll: true });
    paint(undefined, intro);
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
      color.textContent = " · " + p.colors[activeFrame()];
      $("vehicle").append(color);
    }
    $("locations").hidden = !book.album;
    if (book.album)
      $("looks").setAttribute(
        "aria-label",
        own() ? "切换我的造型" : "切换示例造型",
      );
    if (book.album) {
      $("locations").replaceChildren(
        ...p.scenes.map((code, index) => {
          const b = document.createElement("button");
          const loc = book.locations[code];
          b.textContent = loc.place + " · " + loc.subject;
          b.setAttribute("aria-pressed", index === activeFrame());
          b.onclick = () => {
            if (index === activeFrame()) return;
            round.frame = index;
            const remembered = round.poses[code] || round.selected;
            round.selected = loc.looks.includes(remembered)
              ? remembered
              : looks()[0];
            controls();
            keep();
            paint();
          };
          return b;
        }),
      );
      round.poses[locationId()] = round.selected;
    }
    $("looks").hidden = sceneOnly();
    $("looks").replaceChildren(
      ...looks().map((look) => {
        const b = document.createElement("button");
        b.value = look;
        if (book.album) {
          const img = new Image();
          img.alt = "";
          if (!own()) img.src = picture(look);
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
          if (book.album) round.poses[locationId()] = look;
          keep();
          paint();
        };
        return b;
      }),
    );
  }
  $("original").onclick = () => {
    if (!customized()) return;
    round.frame = match.frame;
    round.selected = match.look;
    round.poses = {};
    controls();
    keep();
    paint();
    $("looks")
      .querySelector('[aria-pressed="true"]')
      ?.focus({ preventScroll: true });
  };
  function showLookPreviews() {
    if (!own()) return;
    for (const button of $("looks").children) {
      const thumb = button.querySelector("img");
      if (!thumb.hasAttribute("src"))
        thumb.src = studio.thumbnail(button.value);
    }
  }

  function paint(url, intro = false) {
    const turn = ++painting,
      id = key(),
      poster = $("poster"),
      save = $("save");
    let src =
      url ||
      (book.pictures
        ? picture(id)
        : (book.album ? "/road/issue/" : "/road/sample/") + id + ".png");
    const setting = locationId(),
      outfit = book.outfits[round.selected];
    const loc = book.locations?.[setting];
    $("original").hidden = !customized();
    if (book.album) {
      const initial = book.locations[profile().scenes[match.frame]];
      const moment = (i) =>
        book.questions[i].options.find(([v]) => v === round.answers[i])[4];
      // 解释原始匹配的那一帧。试装后仍能读到最初的故事。
      const memory = document.createElement("span");
      memory.textContent =
        "一年后，你" +
        moment(11) +
        "。那天的你" +
        book.phrases[match.look] +
        "。";
      $("styling").replaceChildren(
        "告别前，你" + moment(10) + "。镜头跟着你" + initial.prompt + "。",
        memory,
      );
      const describe = (title, location, look) => {
        const row = document.createElement("span");
        row.className = "setting";
        const label = document.createElement("strong");
        label.textContent = title;
        const names = document.createElement("span");
        names.append(
          location.place + " · " + location.subject,
          document.createElement("br"),
          book.outfits[look] + " · " + book.actions[look],
        );
        row.append(label, names);
        $("styling").append(row);
      };
      describe("初次匹配", initial, match.look);
      if (customized()) describe("当前试装", loc, round.selected);
    } else if (sceneOnly()) {
      $("styling").textContent =
        "为你选了" +
        setting +
        "作背景，搭配" +
        outfit +
        "。这款车型的合照还在准备，先送你一张风景版。";
    } else {
      $("styling").textContent =
        (activeFrame()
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
    // 在同一次揭晓内换景/试装时，保留已经看过的画面。换照片或重新揭晓不得露出旧结果。
    const changing =
      own() && !intro && poster.src.startsWith("blob:") && poster.naturalWidth;
    if (changing) {
      $("previousPrint").src = poster.src;
      $("previousPrint").hidden = false;
      showLookPreviews();
      if ($("mount").getBoundingClientRect().top < -48)
        $("mount").scrollIntoView({ block: "start", behavior: "instant" });
    } else forgetPrevious();
    poster.hidden = true;
    $("enlarge").hidden = !own();
    $("enlarge").disabled = true;
    $("mount").setAttribute("aria-busy", "true");
    $("develop").hidden = false;
    $("develop").textContent = changing
      ? "正在冲印新画面…"
      : "正在冲印「" + profile().title + "」…";
    $("reloadPic").hidden = true;
    $("share").hidden = true;
    save.removeAttribute("href");
    save.setAttribute("aria-disabled", "true");
    // 印章和海报下载同时开始。首次揭晓前隐藏标题、车型和换装按钮。
    $("late").hidden = true;
    $("brush").hidden = true;
    $("darkroom").classList.remove("waiting");
    $("printNote").hidden = true;
    $("printTitle").textContent = "正在冲印你的旅行海报";
    if (own() && intro) {
      if (["queued", "painting", "finishing"].includes(studio.ticket.stage))
        showStage(studio.ticket.stage);
      slowTimer = setTimeout(() => {
        if (turn !== painting || round.page !== "darkroom") return;
        showStage(studio.ticket.stage);
        $("darkroom").classList.add("waiting");
        $("printNote").textContent = "答卷已收好，画完就自动揭晓。";
        $("printNote").hidden = false;
        slowTimer = setTimeout(() => {
          if (turn !== painting || round.page !== "darkroom") return;
          $("printNote").textContent =
            "人物还在绘制，你可以继续等。改用示例人物会清除这次的自拍任务。";
          $("again").hidden = true;
          $("late").hidden = false;
        }, 8500);
      }, 1600);
    }
    const printed =
      intro && $("darkroom").getAnimations
        ? Promise.all(
            $("darkroom")
              .getAnimations({ subtree: true })
              .filter((a) => a.effect?.getTiming().iterations !== Infinity)
              .map((animation) => animation.finished.catch(() => {})),
          )
        : null;
    const uncover = () => {
      if (!intro) return;
      intro = false;
      page("result");
      $("name").focus({ preventScroll: true });
    };
    const image = new Image();
    // 网络慢时也可以回看结果和手动重试。迟到的旧图不得覆盖新选择。
    const failed = (err) => {
      if (turn !== painting) return;
      clearTimeout(slowTimer);
      $("darkroom").classList.remove("waiting");
      $("brush").hidden = true;
      if (own() && intro) {
        $("printTitle").textContent = "答卷已保留";
        $("printNote").textContent = err?.status
          ? err.message
          : "暂时没能取到海报，可用同一份答卷继续。";
        $("printNote").hidden = false;
        $("again").hidden = [404, 422].includes(err?.status);
        $("late").hidden = false;
        return;
      }
      uncover();
      forgetPrevious();
      $("develop").textContent = "海报暂时没能加载，称号已经保留";
      $("mount").setAttribute("aria-busy", "false");
      $("reloadPic").hidden = false;
      $("reloadPic").onclick = () => paint(url);
    };
    const timeout = intro && !own() ? setTimeout(failed, 10000) : null;
    image.onload = async () => {
      clearTimeout(timeout);
      if (printed) await printed;
      if (turn !== painting) return;
      image.id = "poster";
      image.alt = [
        profile().title,
        (book.album
          ? profile().quotes[activeFrame()]
          : profile().quote
        ).replace(/。$/, ""),
        profile().name,
        ...(book.album
          ? [loc.place, loc.subject, book.actions[round.selected]]
          : [setting]),
        ...(sceneOnly()
          ? ["风景海报"]
          : [
              book.outfits[round.selected],
              own() || url ? "自拍合照" : "示例人物",
            ]),
      ].join("，");
      $("develop").hidden = true;
      $("mount").setAttribute("aria-busy", "false");
      $("reloadPic").hidden = true;
      image.onload = image.onerror = null;
      if (own()) {
        image.onclick = inspectPoster;
        $("enlarge").disabled = false;
      }
      poster.replaceWith(image);
      forgetPrevious();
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
      $("tip").textContent = own()
        ? "自拍合照 · 仅供内部试装，请及时保存"
        : url
          ? "合照保留 24 小时，记得及时保存"
          : book.album
            ? "旅行新刊 · 虚构人物，仅供内部试装"
            : sceneOnly()
              ? "这款车的合照还在准备，先收下这张风景版吧"
              : proofOnly()
                ? "本地试样 · 车色待审，仅供内部体验"
                : "这是示例人物，长按海报也能保存";
      uncover();
      showLookPreviews();
      if (!changing) bounce(image);
    };
    image.onerror = () => {
      clearTimeout(timeout);
      failed();
    };
    if (own()) {
      studio.print(id).then((address) => {
        if (turn !== painting) return;
        src = address;
        image.src = address;
      }, failed);
    } else image.src = src;
  }

  $("upload").onclick = () => (own() ? question() : openRoll());
  $("swapPhoto").onclick =
    $("newShot").onclick =
    $("reshoot").onclick =
      openRoll;
  $("forget").onclick = () => leavePortrait();
  $("sampleInstead").onclick = () => leavePortrait(true);
  $("again").onclick = () => result(true);
  $("help").onclick = () => $("rules").showModal();
  $("got").onclick = () => $("rules").close();
  $("start").onclick = () => (own() ? openRoll() : question());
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
    painting++;
    round = own()
      ? { ...empty(), ticket: round.ticket, cut: round.cut }
      : empty();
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
    if (studio) {
      const chosen = Boolean(fileData);
      $("portrait").classList.toggle("selected", chosen);
      $("photoTitle").textContent = chosen ? "就用这张出发" : "把你画进旅途";
      $("lookNote").textContent = chosen
        ? "只选版型，具体造型等答完再揭晓。"
        : "用清晰的正面单人照，尽量拍全头发。";
      $("drawingDemo").hidden = chosen || !localArt();
      $("range").hidden = $("agreement").hidden = $("submit").hidden = !chosen;
    }
    const needCut = studio && !$("range").querySelector("input:checked");
    $("submit").disabled =
      !fileData || Boolean(needCut) || !$("agree").checked || sendBusy;
  }
  function resetFile() {
    fileData = null;
    uploadId = null;
    $("selfie").removeAttribute("src");
    $("selfie").hidden = true;
    $("agree").checked = false;
    $("pickLabel").textContent = studio
      ? "选择一张自拍"
      : "选择一张本人正面单人照";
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
    if ($("studio").open) return;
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
      const scale = Math.min(
        1,
        1600 / Math.max(img.naturalWidth, img.naturalHeight),
      );
      const canvas = document.createElement("canvas");
      canvas.width = Math.max(1, Math.round(img.naturalWidth * scale));
      canvas.height = Math.max(1, Math.round(img.naturalHeight * scale));
      canvas.getContext("2d").drawImage(img, 0, 0, canvas.width, canvas.height);
      fileData = canvas.toDataURL("image/jpeg", 0.92);
      canvas.width = canvas.height = 0;
      uploadId = requestId();
      $("selfie").src = fileData;
      $("selfie").hidden = false;
      $("pickLabel").textContent = "更换照片";
      ready();
    } catch {
      if ($("file").files[0] !== file || !$("studio").open) return;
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
  async function adopt(ticket, cut) {
    if (ticket.id !== round.pending.id) throw new Error("上传回执不匹配");
    if (own() && round.ticket !== ticket.id) await studio.remove(round.ticket);
    painting++;
    clearArtwork();
    const { answers, step } = round;
    round = { ...empty(), answers, step, ticket: ticket.id, cut };
    studio.use(ticket);
    $("studio").close();
    $("loading").hidden = true;
    if (answers.length === 12) result(true);
    else question();
  }

  // 浏览器在确认和回执之间刷新时，继续查原编号。照片不进入 sessionStorage。
  async function resumeUpload() {
    if (sendBusy) return;
    sendBusy = true;
    const pending = round.pending;
    const loading = $("loading");
    loading.hidden = false;
    loading.textContent = "正在找回这次上传…";
    try {
      const lookup = () => studio.lookup(pending.id);
      const ticket = await lookup().catch(async (err) => {
        if (err.status !== 404) throw err;
        await new Promise((resolve) => setTimeout(resolve, 750));
        return lookup();
      });
      await adopt(ticket, pending.cut);
    } catch (err) {
      if (err.status === 404) {
        delete round.pending;
        keep();
        restorePage();
        sendBusy = false;
        openRoll();
        $("warning").textContent = "没有找到这次上传，请重新选择照片。";
        $("warning").hidden = false;
        return;
      }
      loading.textContent = "这次上传的回执还没到。";
      const retry = document.createElement("button");
      retry.textContent = "查询进度";
      retry.onclick = resumeUpload;
      loading.append(retry);
    } finally {
      sendBusy = false;
    }
  }

  $("portrait").onsubmit = async (e) => {
    e.preventDefault();
    if (
      (!studio && !canDraw()) ||
      sendBusy ||
      !fileData ||
      (studio && !$("range").querySelector("input:checked")) ||
      !$("agree").checked ||
      round.job
    )
      return;
    sendBusy = true;
    const label = $("submit").textContent;
    $("warning").hidden = true;
    $("range").disabled = true;
    $("submit").textContent = "正在检查照片…";
    $("file").disabled = $("cancel").disabled = $("agree").disabled = true;
    ready();
    try {
      const request_id = uploadId;
      if (studio) {
        const cut = $("portrait").elements.namedItem("cut").value;
        round.pending = { id: request_id, cut };
        keep();
        const ticket = await studio.submit(fileData, request_id);
        await adopt(ticket, cut);
        return;
      }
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
      if (studio && round.pending) {
        if (!err.status || err.status >= 500) {
          $("studio").close();
          for (const part of ["home", "quiz", "darkroom", "result"])
            $(part).hidden = true;
          // 延后一帧。刷新时旧文档会停止，不会跟新文档同时查询回执。
          requestAnimationFrame(resumeUpload);
          return;
        }
        delete round.pending;
        keep();
      }
      $("warning").hidden = false;
      $("warning").textContent = err.status
        ? err.message
        : "上传未完成，请检查网络再试。";
    } finally {
      sendBusy = false;
      $("range").disabled = false;
      $("submit").textContent = label;
      $("file").disabled = $("cancel").disabled = $("agree").disabled = false;
      ready();
    }
  };
  function restorePage() {
    if (own()) studio.use({ id: round.ticket });
    $("loading").hidden = true;
    if (round.page === "darkroom") result(true);
    else if (round.page === "result") result(own());
    else if (round.page === "quiz") question();
    else enter();
  }
  async function begin() {
    try {
      const classic =
        new URLSearchParams(location.search).get("classic") === "1";
      book =
        window.tripBook ||
        (await api(classic ? "/road/classic-book" : "/road/book"));
      storageKey = book.selfie
        ? "hima.trip.selfie.1"
        : book.album
          ? "hima.trip.3.1"
          : "hima.trip.2";
      setIssue();
      round = recover();
      if (round.pending) await resumeUpload();
      else restorePage();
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
