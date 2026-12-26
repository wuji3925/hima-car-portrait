(() => {
  "use strict";
  const { rows, actors, version, stats } = window.travelReview;
  const $ = (id) => document.getElementById(id);
  const panels = [
    [
      "blind",
      "看人物",
      "同一张照片，两种画法",
      "先按画面判断。每组都来自同一张虚构照片，车型、场景和动作相同。看完再揭晓画法。",
    ],
    [
      "matches",
      "看匹配",
      "这一站，为什么是你？",
      "四份实际答卷，沿着选项回到海报。车型定位查阅官方资料，称号和搭配是游戏里的联想。",
    ],
    [
      "prints",
      "看版式",
      "同一帧，有两种寄法",
      "原始交卷海报只换外框和文案。内页逐像素核对，保留人物、车景和 AI 标识。点图看原尺寸。",
    ],
    [
      "fit",
      "看构图",
      "人站在哪里，画面才舒服？",
      "用另一批留存的十二张整人图层，固定同一人物、车景和版式，单独比较站位与落影。",
    ],
    [
      "checks",
      "看验证",
      "改答、等待与保存",
      "在本机用固定回执模拟出错和乱序。核对海报、文字、保存、分享是否始终指向同一张图。",
    ],
  ];
  const dimensions = ["发型轮廓", "眼镜与配饰", "脸型", "年龄感", "衣领与动作", "手脚", "光影", "人车位置"];
  const choices = ["A 更好", "相近", "B 更好", "看不清"];
  const storage = "road-review-" + version;
  const office = location.protocol === "file:" ? "http://127.0.0.1:8897/road" : location.origin + "/road";
  $("open").href = office;
  const escape = (v) =>
    String(v).replace(
      /[&<>"']/g,
      (s) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[s],
    );
  const pct = (x, digits = 1) => (x * 100).toFixed(digits) + "%";
  const route = (panel, i) => "#" + panel + "/" + (i + 1);
  const article = (label, copy) => `<div class="block"><h3>${label}</h3><p>${copy}</p></div>`;
  const button = (label, key, on = false) =>
    `<button type="button" data-key="${key}" aria-pressed="${on}">${label}</button>`;
  const segment = (items, current) =>
    `<div class="segment">${items.map(([value, label]) => button(label, value, current === value)).join("")}</div>`;
  const tab = (where, i, label) => `<a class="accent" href="${route(where, i)}">${label} →</a>`;
  const img = (src, label, full = src, extra = "") =>
    `<button type="button" class="image ${extra}" data-zoom="${full}" aria-label="放大${escape(label)}"><img src="art/${src}" alt="${escape(label)}"></button>`;
  const download = (file, title, text = "保存 PNG ↓") =>
    location.protocol === "file:"
      ? `<a class="link" href="art/${file}.png" data-zoom="${file}.png" data-name="${escape(title)}.png">${text.startsWith("第四期") ? "第四期原海报 ↗" : "打开原图另存 ↗"}</a>`
      : `<a class="link" download="${escape(title)}.png" href="art/${file}.png">${text}</a>`;
  const figure = (label, image, sub = "") =>
    `<figure>${image}<figcaption><b>${label}</b>${sub}</figcaption></figure>`;
  const paper = (r, layout) =>
    img(
      r.order + "-" + layout + ".webp",
      r.profile.title + (layout === "social" ? "社交方图" : "旅行刊物"),
      r.order + "-" + layout + ".png",
    );
  const book = (r) => r.profile.name.replace(" 2027款", "");
  const notice = (r) => (r.result.accepted ? "沿用既有车色母版" : "新制车色待审");
  const read = () => {
    try {
      const v = JSON.parse(sessionStorage.getItem(storage));
      if (
        v?.length === 4 &&
        v.every(
          (r) =>
            Array.isArray(r.votes) &&
            r.votes.length === 8 &&
            typeof r.note === "string" &&
            typeof r.swap === "boolean",
        )
      )
        return v;
    } catch {}
    const order = [true, true, false, false];
    for (let k = 3; k > 0; k--) {
      const j = Math.floor(Math.random() * (k + 1));
      [order[k], order[j]] = [order[j], order[k]];
    }
    return order.map((swap) => ({ swap, show: false, votes: Array(8).fill(null), note: "" }));
  };
  let cards = read(),
    group,
    idx = 0,
    frame = "face",
    medium = "paper";
  const keep = () => {
    try {
      sessionStorage.setItem(storage, JSON.stringify(cards));
    } catch {}
  };
  keep();
  const artKey = (i) => (cards[i].swap ? ["two", "one"] : ["one", "two"]);
  const decode = (i) => (cards[i].swap ? ["整人版", "旧版"] : ["旧版", "整人版"]);
  const scoreCount = (i) => cards[i].votes.filter((v) => v !== null).length;
  const total = () => cards.reduce((sum, c, i) => sum + scoreCount(i), 0);
  function exportBallot() {
    const draft = rows.map((r, i) => ({
      组别: r.order,
      已揭晓: cards[i].show,
      A: decode(i)[0],
      B: decode(i)[1],
      评价: Object.fromEntries(dimensions.map((d, j) => [d, choices[cards[i].votes[j]] || "未评"])),
      评语: cards[i].note,
    }));
    const a = document.createElement("a");
    a.href = URL.createObjectURL(
      new Blob(
        [
          JSON.stringify(
            { version, 说明: "四组虚构样片，本人填写，未作真人相似度结论。", 评价: draft },
            null,
            2,
          ),
        ],
        { type: "application/json" },
      ),
    );
    a.download = "旅行人格-虚构样片-个人盲评.json";
    a.click();
    setTimeout(() => URL.revokeObjectURL(a.href), 5000);
  }
  function header() {
    const def = panels.find((x) => x[0] === group);
    const n = panels.indexOf(def);
    $("tabs").innerHTML = panels
      .map(
        ([key, label], i) =>
          `<a href="${route(key, idx)}" ${key === group ? 'aria-current="page"' : ""}><span>0${i + 1}</span>${label}</a>`,
      )
      .join("");
    $("kicker").textContent =
      ["PORTRAITS", "FIELD NOTES", "PRINTS", "COMPOSITION", "CHECKS"][n] + "　 /　 0" + (n + 1);
    $("title").textContent = def[2];
    $("intro").textContent = def[3];
    document.title = def[2] + " · 旅行人格审片室";
    $("tabsRight").innerHTML =
      group === "blind"
        ? `<button id="write" class="link">导出我的评语 ↓</button><p class="micro">本页暂存　<span id="voted">${total()}</span> / 32 项</p>`
        : group === "checks"
          ? `<span class="seal">0 次绘制</span>`
          : `<a class="cta" href="${office}?case=${rows[idx].trip}" target="_blank" rel="noopener">用留存图层重玩 ↗</a>`;
    if ($("write")) $("write").onclick = exportBallot;
    $("rail").hidden = group === "checks";
    $("rail").innerHTML =
      group === "checks"
        ? ""
        : rows
            .map((r, i) => {
              const neutral = group === "blind";
              return `<a href="${route(group, i)}" ${i === idx ? 'aria-current="true"' : ""}>
        <img src="art/${r.order}-${neutral ? "source" : "two"}.webp" alt="">
        <span><small>${neutral ? "样片 " + r.order : r.order + "　" + r.detail.place.place}</small>
        <b>${neutral ? `<span id="votes-${i}">${scoreCount(i)}</span> / 8 项` : book(r)}</b></span></a>`;
            })
            .join("");
  }
  const prompts = {
    face: "先对照发型、镜框和脸部轮廓，再单独看笑意与年龄感。",
    body: "把衣领、肩颈和手脚连起来看。动作和目光的方向是否自然？",
    wide: "看鞋底有没有踩实，人物和车镜、把手、车轮是否挤在一起。",
  };
  function blind(r) {
    const d = cards[idx],
      order = artKey(idx),
      labels = decode(idx);
    const pair = order
      .map((key, i) =>
        figure(
          ["A", "B"][i] + (d.show ? " · " + labels[i] : ""),
          img(r.order + "-" + key + ".webp", "样片 " + ["A", "B"][i], r.order + "-" + key + ".webp", "layer"),
          d.show
            ? `<a class="link" data-zoom="${r.order}-${key}.png" href="art/${r.order}-${key}.png">原始海报 ↗</a>`
            : "",
        ),
      )
      .join("");
    const ratings = dimensions
      .map(
        (title, i) => `<fieldset class="vote">
      <legend>${title}</legend><div>${choices.map((text, n) => `<button data-vote="${i}-${n}" aria-pressed="${n === d.votes[i]}" ${d.show ? "disabled" : ""}>${text}</button>`).join("")}</div></fieldset>`,
      )
      .join("");
    const discussion = d.show
      ? `<section class="findings"><p class="kicker">REVEAL　/　${r.order}</p>
      <h2>${r.stance} · ${book(r)}</h2>
      <p>本组 A 为${labels[0]}，B 为${labels[1]}。旧版取自已存的头像搭配预设身体，整人版取自第四期火山 Seedream 5.5 交卷原图。</p>
      <blockquote>${r.judgment}</blockquote><h3>逐项看原图</h3>
      <div class="observations">${dimensions.map((d, i) => article(d, r.observations[i])).join("")}</div>
      <div class="end">${tab("matches", idx, "这份答卷的依据")}${tab("blind", (idx + 1) % 4, "看下一组")}</div></section>`
      : "";
    $("sheet").innerHTML = `<div class="blind">
     <div class="visual">
       <div class="topline"><h2>第 ${r.order} 组</h2>${segment(
         [
           ["face", "看脸"],
           ["body", "看全身"],
           ["wide", "看全景"],
         ],
         frame,
       )}</div>
       <div id="pair" class="pairs ${frame} set${r.order}">
         ${figure("虚构输入", img(r.order + "-source.webp", "虚构输入照片", r.order + "-source.png", "source"), '<p id="focusTip">' + prompts[frame] + "</p>")}${pair}
       </div>
       <p class="micro">点图可放大。A、B 顺序按组打乱，前四项对照输入，其余项比较画面自然度。</p>
       <p class="note">只使用已留存的虚构样片。以下观察来自本次看图记录，尚无真人相似度结论。</p>
     </div>
     <div class="ballot">
       <div class="topline"><h3>逐项比较</h3><span id="completed">${scoreCount(idx)} / 8</span></div>
       ${ratings}
       <label for="remarks">补充观察 <small>选填</small></label>
       <textarea id="remarks" rows="2" maxlength="600" placeholder="哪一处最像？哪里还不自然？">${escape(d.note)}</textarea>
       <div class="end"><button id="resetVote" class="link">重评本组</button>
       ${d.show ? tab("blind", (idx + 1) % 4, "看下一组") : '<button id="reveal" class="cta">揭晓画法和观察 ↓</button>'}</div>
     </div>
    </div>${discussion}`;
    $("remarks").oninput = (e) => {
      d.note = e.target.value;
      keep();
    };
    if ($("reveal"))
      $("reveal").onclick = () => {
        d.show = true;
        keep();
        blind(r);
        document.querySelector(".findings").scrollIntoView({ block: "start" });
      };
    $("resetVote").onclick = () => {
      if ((d.note || scoreCount(idx)) && !confirm("只清空本组的选择和评语？")) return;
      d.show = false;
      d.note = "";
      d.votes.fill(null);
      keep();
      header();
      blind(r);
    };
  }
  function matches(r) {
    const p = r.profile,
      { hits, rank, opening, place, ending } = r.detail;
    const seq = (list) => list.map((t) => "第 " + t.n + " 题").join("、");
    const stage = (n, title, content) =>
      `<section class="stage"><i>0${n}</i><div><h3>${title}</h3>${content}</div></section>`;
    const link = `<a class="sourceLink" target="_blank" rel="noopener noreferrer" href="${p.source}">${book(r)} 官方资料 ↗</a>`;
    const rowsHTML = r.answers
      .map(
        (q) => `<li><span>Q${q.n}</span><div><small>${q.question}</small>
      <p>${q.option}　${q.text}</p><em>${[
        q.key ? (q.hit ? "关键命中" : "关键项未命中") : q.hit ? "普通命中" : q.n <= 10 ? "未命中此车型" : "",
        q.n <= 3 ? "参与造型" : "",
        q.clue ? "命中取景" : q.n > 10 ? "参与取景，未直接命中" : "",
      ]
        .filter(Boolean)
        .join(" · ")}</em></div></li>`,
      )
      .join("");
    $("sheet").innerHTML = `<div class="matches">
       <aside class="cover">${paper(r, "journal")}
         <p class="micro">交卷原画重排 · ${r.profile.name} · ${r.result.color}<br>${notice(r)}，人物和场景仍为内部校样。</p>
         <div class="end">${tab("prints", idx, "两种版式")}${tab("fit", idx, "同层对照")}</div>
       </aside>
       <div class="evidence">
         <p class="kicker">答卷　${r.order}　/　${place.place} · ${place.subject}</p>
         <h2 class="display">${p.title}</h2>
         <p class="sub">${r.lens}</p>
         <p class="description">${p.story}</p>
         <div class="tags">${rank.labels.map((t) => `<span>#${t}</span>`).join("")}</div>
         ${stage(1, "从选择看你", `<div class="clues">${hits.map((h) => `<p><b>Q${h.n}</b><span>${h.text}</span><em>${h.trait}</em></p>`).join("")}</div><small>四个关键项命中 ${hits.length} 项。普通项也计分，完整答卷见下方。</small>`)}
         ${stage(2, p.title === r.result.original ? "保留「" + p.title + "」" : "从「" + r.result.original + "」到「" + p.title + "」", `<p>${r.reason}</p>`)}
         ${stage(3, "为什么和 " + p.name + " 同行", `<p class="fact"><b>车型定位</b>　${p.fact} ${link}</p><p><b>游戏联想</b>　${p.line}</p><small>${p.scope || ""}趣味人格匹配，不构成购车建议。</small>`)}
         ${stage(4, place.place + " · " + place.subject, `<p>${r.sceneText}</p><small>${seq(ending)}命中收尾线索。两道收尾题均不影响车型。</small>`)}
         ${stage(5, r.clothing + " · " + r.action, `<p>${r.styleText}</p><small>前三题合看 · ${opening.map((x) => x.trait).join(" / ")} · ${r.look}。版型不参与车型计分。</small>`)}
         <details><summary>核对 12 个实际选项与素材出处</summary>
           <ol class="answerLog">${rowsHTML}</ol>
           <p class="micro">车型和车色按本地索引。已核对历史成片的车型 ID、车色与车辆母版摘要。未逐车核对实拍，不能据此确认车色还原度或具体年款配置。</p>
           <p class="code">车层 SHA-256　${r.result.sha}</p>
           <p class="micro">答卷留档　${r.timing.codes.toUpperCase()} · ${r.timing.browser} ${r.timing.width} × ${r.timing.height} · ${r.timing.late === "1" ? "答后选照" : "先选照"} · 上轮交卷到展示 ${(r.timing.wait / 1000).toFixed(2)} 秒。旧记录只代表该次样片。</p>
         </details>
         <div class="end">${tab("blind", idx, "比较人物")}${tab("matches", (idx + 1) % 4, "下一份答卷")}</div>
       </div>
     </div>
     <div class="explain"><h3>怎么读这份结果</h3><p>车型由前十题决定，命中普通项加 2 分，关键项加 3 分。至少命中两个关键项，设有主题的车型另有主题要求。同分依次比较命中数和题目优先序。前三题还确定穿搭和动作的候选，最后两题只参与风景匹配。车色取自该车型与取景的预设组合。</p>
     <p>对 59,049 种前十题选法等权计数，22 个结果各占 ${pct(Math.min(...Object.values(stats.matching.distribution)) / 59049, 2)} 到 ${pct(Math.max(...Object.values(stats.matching.distribution)) / 59049, 2)}。它能说明结果都能抵达，无法说明真人偏好或情绪共鸣。</p></div>`;
  }

  function prints(r) {
    const showPhone = medium !== "paper";
    const variants = [
      ["journal", "旅行刊物", "1320 × 1650", "一张有邮戳的旅行纪念页，留下车色、取景、穿搭和动作。"],
      ["social", "社交方图", "1252 × 1252", "把标题和一句自己的话放大。照片占方图的四分之三，保留完整车景。"],
    ];
    const panels = variants
      .map(([layout, name, px, note]) => {
        const key = r.order + "-" + layout;
        const filename = [
          r.profile.title,
          r.profile.name,
          r.detail.place.place,
          r.clothing,
          name,
          showPhone ? "图层复印" : "原画重排",
          "虚构示例",
        ].join("-");
        const image = showPhone
          ? img(medium + "-" + key + ".webp", name + " 视口记录", medium + "-" + key + ".webp", "screen")
          : paper(r, layout);
        return `<article><div class="printbar"><h3>${name}</h3><small>${px}</small></div>
        <div class="pageArt">${image}</div>
        <div class="printbar"><p>${layout === "journal" ? r.result.quote : r.profile.short}</p>
          ${download(key + (showPhone ? "-replay" : ""), filename)}</div>
        <p class="micro">${note}</p></article>`;
      })
      .join("");
    const caveat = showPhone
      ? "以下为浏览器视口实测，用独立留存图层按新站位冲印。下载的是截图里实际保存的海报，与交卷原图属于不同批次。"
      : "以下为交卷原图重排，两版共用一张 1252 × 939 原画。没有更换人物或重调站位。";
    $("sheet").innerHTML = `<div class="topline types"><h2>${r.profile.title} · ${r.detail.place.place}</h2>
      ${segment(
        [
          ["paper", "交卷原画"],
          ["chromium", "390 × 844"],
          ["webkit", "320 × 568"],
        ],
        medium,
      )}</div>
      <p class="note">${caveat} ${showPhone ? (medium === "webkit" ? "WebKit" : "Chromium") + " 开发视口，非真机。" : ""}</p>
      <div id="printPair" class="${showPhone ? "phones" : ""}">${panels}</div>
      <div class="explain"><h3>两张图都带什么？</h3>
      <p>可见的 AI 生成标识、虚构示例、内部校样和相应车色状态均保留。保存 PNG 还含 AIGC 元数据。截图和转发可能丢失文件元数据。</p>
      <div class="end">${tab("matches", idx, "为什么是这辆车")}${download(r.order + "-two", r.profile.name + "-第四期原始交卷-虚构示例", "第四期原海报 ↓")}${tab("prints", (idx + 1) % 4, "下一组")}</div></div>`;
  }

  function fit(r) {
    const b = r.before,
      a = r.after,
      g = r.look;
    const card = (id, name, d) =>
      figure(
        name,
        img(
          r.order + "-" + id + ".webp",
          name,
          r.order + (id === "before" ? "-before" : "-social-replay") + ".png",
        ),
        `<small>人物高 ${d.size[1]} px · 遮挡 ${pct(d.overlay_ratio, 2)}</small>`,
      );
    const text = {
      F6:
        "人物往右移了 " +
        (a.xy[0] - b.xy[0]) +
        " 像素，保持原来的身高和落脚线，给挡光的手肘与后视镜之间留出余地。发梢仍与车窗相叠。",
      F11:
        "保持原站位。指尖落在前门把手范围内，门把手还有 " +
        pct(a.handle) +
        " 可见。平面接触通过不等同于手指抓握完全自然。",
      M7: "保持原站位。视线与腕表位置是一组动作。移动整层不能恢复正视镜头的笑容，保留眼神变化供单独评估。",
      M10:
        "右移 " +
        (a.xy[0] - b.xy[0]) +
        " 像素，人物缩小 " +
        pct(1 - a.size[1] / b.size[1]) +
        "，前脚落地线不变，给后脚补脚底影。膝盖与轮圈分开，裤管仍有部分遮住车身。",
    };
    const metric = (name, key, fmt) =>
      `<tr><th>${name}</th><td>${fmt(b[key])}</td><td>${fmt(a[key])}</td></tr>`;
    $("sheet").innerHTML = `<div class="topline"><h2>${r.clothing} · ${r.action}</h2>
       <span class="smallLabel">${g}　/　${r.detail.place.place}　/　${book(r)}</span></div>
      <div class="comparison">${card("before", "原站位", b)}${card("after", g === "M7" || g === "F11" ? "保留原位" : "调整后", a)}</div>
      <div class="measure"><div><h3>只看这一层</h3><p>${text[g]}</p>
      <p class="micro">对照使用同一批试画图层，不是交卷原图。交卷原图的人物高度为 ${r.result.height} px，不套用此处的遮挡率。比例以 1252 × 939 内页为基准。</p>
      <div class="end">${tab("fit", g === "M10" ? 0 : 3, g === "M10" ? "看抬手对照" : "看低蹲对照")}${tab("prints", idx, "下载两版")}</div></div>
      <table><thead><tr><th>量法</th><th>原站位</th><th>当前</th></tr></thead><tbody>
      ${metric("左上坐标", "xy", (x) => x.join(", "))}
      ${metric("人物高 / 画高", "height_fraction", (v) => pct(v))}
      ${metric("人物轮廓 / 画面", "silhouette_fraction", (v) => pct(v, 2))}
      ${metric("遮挡车层 / 车层", "overlay_ratio", (v) => pct(v, 2))}
      ${metric("保护区像素差", "mismatched_pixels", (v) => v)}
      </tbody></table></div>
      <section class="explain"><h3>十二套留存的整人试画</h3>
      <p>同一虚构人物的造型放在一起，方便看姿势怎样影响发型、神态和脸部比例。这里展示未经车景调光的原层缩图。复印时仍执行第四期既有的人物比例与光色适配。</p>
      <div class="actors">${[
        ["F6", "F7", "F10"],
        ["F8", "F9", "F11"],
        ["M6", "M7", "M9"],
        ["M8", "M10", "M11"],
      ]
        .map(
          (names, i) =>
            `<div class="cast">${figure(
              "输入 " + rows[i].order,
              img(rows[i].order + "-source.webp", "虚构输入"),
            )}${names
              .map((k) => {
                const l = actors.find((z) => z.look === k);
                return figure(k + " · " + l.action, img(k.toLowerCase() + ".webp", l.clothing + l.action));
              })
              .join("")}</div>`,
        )
        .join("")}</div></section>
        <p class="note">四张交卷原照、十二张试画均为虚构人物。图层 M7 表示理袖姿态，车型与动作各有独立编号。</p>`;
  }
  function checks() {
    const n1 = stats.checks.length;
    const tiles = [
      [n1 + " × 2", "故障场景与流程检查", "固定回执 · 两个浏览器"],
      [stats.size.toLocaleString("en-US"), "整人站位组合", "保护区像素差为零"],
      [stats.phone.reduce((s, p) => s + p.saves, 0), "实际保存的 PNG", "下载与回包逐字节一致"],
      ["0", "本轮付费模型调用", "重排和复印均在本机"],
    ];
    const pair = (src, title) => figure(title, img(src + ".jpg", title));
    const view = (src, title) => figure(title, img("android-" + src + ".webp", title));
    $("sheet").innerHTML =
      `<div class="tiles">${tiles.map(([n, t, s]) => `<article><strong>${n}</strong><h3>${t}</h3><small>${s}</small></article>`).join("")}</div>
      <div class="explain"><h2>改答时，旧图不替新结果说话</h2>
      <p>用示例人物重现从享界 G9 改为问界新 M8 的过程，故意扣住第二次冲印。此前画面仍是 G9，标题和车型已跳到 M8。现在整页保留上一张并标明状态，导出暂时关闭。解码和校样检查都成功后，新图、标题、称号、场景、衣装、文件名与导出操作一起更新。</p>
      ${stats.previous ? `<div class="compare3">${pair("base-pending", "第四期原版 · 旧图配上新标题")}${pair("now-pending", "本次 · 上一张同时保留图和文")}${pair("now-b", "本次 · 新海报与文字一起换")}</div>` : ""}
      <p class="note">另一组模拟本人回执在第三题已锁定 F6，返回改答后推荐 F10。未授权新绘制时明确显示沿用的 F6，可免费保留，不能在后台补画。以上截图只用示例人物。</p></div>
      <div class="explain"><h2>逐项回归</h2><p>使用固定回执，写请求由本机测试拦截。每个浏览器均有 ${stats.receipts[0].length} 次模拟绘制请求，送达付费模型 0 次。测试标记只覆盖列出的路径。</p>
      <div class="testList">${stats.checks.map((text, i) => `<div><b>${String(i + 1).padStart(2, "0")}</b><p>${escape(text)}</p><span>Chromium ✓　WebKit ✓</span></div>`).join("")}</div>
      <p>另用只读试画入口从头走完 12 题、换景与试装，核对 ${stats.phone.map((x) => x.engine + " " + x.w + " × " + x.h).join(" 和 ")} 各 8 份下载。模拟分享只验证传入文件和接口返回，不能证明社交平台接收成功。</p></div>
      <div class="explain"><h2>容器收到文件，手机保存了吗？</h2>
      ${
        stats.probe
          ? `<p>Android 14 模拟器的独立 WebView 113 收到两次 PNG 下载请求。测试壳只记录下载，不提供写文件的桥接。下载目录前后都是 0 个文件。已增加全图留存入口，点开能看到完整 AI 角标。长按是否能另存取决于容器。</p>
      <div class="probe">${view("try-save2", "旅行刊物 · 保存入口")}${view("journal-full", "刊物 · 全图留存")}${view("square-v2", "社交方图 · 保存入口")}${view("square-full", "方图 · 全图留存")}</div>
      <p class="micro">记录到的两次 blob 大小分别为 ${stats.probe.map((x) => x.toLocaleString("en-US")).join("、")} 字节。此模拟器没有可用的系统文件分享入口。</p>`
          : ""
      }
      <blockquote>真机相册写入、系统分享目标和小红书容器均待验证。没有发布或向平台发送任何内容。截图可保留画面，但不能代替带有 AI 元数据的原始 PNG。</blockquote></div>
      <div class="explain"><h2>像素保护和身份是两件事</h2>
      <p>新站位、原站位和模板各测 ${stats.size.toLocaleString("en-US")} 组。F6 有 ${stats.touched.F6} 组移动，M10 有 ${stats.touched.M10} 组缩小并调整落影，其余 ${stats.size - stats.touched.F6 - stats.touched.M10} 组量测未变。M10 平均车层遮挡从 ${pct(stats.average[0], 2)} 降至 ${pct(stats.average[1], 2)}。F11 共 ${stats.handles} 组，指尖均在把手框内，可见把手比例最低 ${pct(stats.minHandle, 2)}。</p>
      <p>以上只验证边界、车辆受保护像素、接触与构图。四组虚构样例的表情、年龄感、身份和自然度仍需看图判断。素材库中的车型和车色名称不能代替实车核验。</p></div>
      <div class="explain"><h2>授权和清除</h2>
      <p>当前体验仅使用已留存的虚构人物，无选照和绘图接口。可选照版本的 30 分钟是本机侧的照片和作品有效期。本地清除不保证云端同时删除，已提交的绘制无法撤回。请求状态未知时只查询已有回执，删除失败仅补清，不重发绘制。已经保存到磁盘的文件需要另行管理。</p>
      <div class="end">${tab("blind", 0, "返回盲评")}${tab("fit", 3, "看低蹲的变化")}</div></div>`;
  }
  function draw() {
    const [p, index] = location.hash.slice(1).split("/");
    group = panels.some((x) => x[0] === p) ? p : "blind";
    idx = rows[Number(index) - 1] ? Number(index) - 1 : 0;
    header();
    ({ blind, matches, prints, fit, checks })[group](rows[idx]);
    $("review").dataset.mode = group;
    $("status").textContent = $("title").textContent + "，第 " + (idx + 1) + " 组";
    window.scrollTo(0, 0);
  }
  function scale(zoomed) {
    $("viewport").classList.toggle("actual", zoomed);
    $("scale").textContent = zoomed ? "看全图" : "看细节";
    const area = $("viewport");
    requestAnimationFrame(() => {
      area.scrollLeft = (area.scrollWidth - area.clientWidth) * 0.8;
      area.scrollTop = (area.scrollHeight - area.clientHeight) * 0.3;
    });
  }
  document.addEventListener("click", (e) => {
    const view = e.target.closest("[data-zoom]");
    if (view) {
      e.preventDefault();
      $("large").src = "art/" + view.dataset.zoom;
      $("caption").textContent = view.dataset.name
        ? "右键或长按可试着另存原图"
        : view.querySelector("img")?.alt || view.innerText;
      $("large").alt = $("caption").textContent;
      $("lightbox").showModal();
      scale(false);
      return;
    }
    const key = e.target.closest("[data-key]")?.dataset.key;
    if (key) {
      if (group === "blind") {
        frame = key;
        $("focusTip").textContent = prompts[frame];
        $("pair").className = "pairs " + frame + " set" + rows[idx].order;
        document
          .querySelectorAll("[data-key]")
          .forEach((n) => n.setAttribute("aria-pressed", n.dataset.key === key));
      } else if (group === "prints") {
        medium = key;
        prints(rows[idx]);
        document.querySelector('[data-key="' + key + '"]').focus({ preventScroll: true });
      }
    }
    const selected = e.target.closest("[data-vote]");
    if (selected && !cards[idx].show) {
      const [i, value] = selected.dataset.vote.split("-").map(Number),
        votes = cards[idx].votes;
      votes[i] = votes[i] === value ? null : value;
      keep();
      Array.from(selected.parentNode.children).forEach((n, k) =>
        n.setAttribute("aria-pressed", votes[i] === k),
      );
      $("votes-" + idx).textContent = scoreCount(idx);
      $("completed").textContent = scoreCount(idx) + " / 8";
      $("voted").textContent = total();
    }
  });
  $("scale").onclick = () => scale(!$("viewport").classList.contains("actual"));
  $("large").onclick = $("scale").onclick;
  $("exit").onclick = () => $("lightbox").close();
  $("lightbox").onclose = () => $("large").removeAttribute("src");
  window.addEventListener("hashchange", draw);
  draw();
})();
