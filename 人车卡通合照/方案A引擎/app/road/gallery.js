(async () => {
  "use strict";
  const $ = (id) => document.getElementById(id);
  const book = window.tripBook || (await fetch("/road/book").then((r) => r.json()));
  const { profiles, pictures, questions, outfits } = book;
  const all = Object.keys(profiles);
  const brands = ["问界", "智界", "享界", "尊界", "尚界"];
  const number = (n) => String(n).padStart(2, "0");
  const src = (key) => (pictures ? pictures[key] : "/road/sample/" + key + ".png");
  const chosen = (n, code) => questions[n - 1].options.find(([k]) => k === code);
  const el = (tag, label) => {
    const node = document.createElement(tag);
    node.textContent = label;
    return node;
  };
  function tabs(id, list, init, change) {
    $(id).replaceChildren(
      ...list.map((label, i) => {
        const b = el("button", label);
        b.onclick = () => {
          for (const btn of $(id).children) btn.setAttribute("aria-pressed", btn === b);
          change(i);
        };
        return b;
      }),
    );
    $(id).children[init].click();
  }
  const featured = {
    m06: { frame: 1, look: "F4" },
    lrx: { frame: 0, look: "M3" },
    g09: { frame: 0, look: "M1" },
    s80: { frame: 1, look: "F2" },
    z7t: { frame: 0, look: "M5" },
  };
  const covers = [...Object.keys(featured), ...all.filter((code) => !(code in featured))];
  let shown = [],
    mode = 0,
    group = 0,
    current;
  // 同一车型在各个筛选条件下保持相同的代表取景和穿搭。
  function example(code) {
    if (featured[code]) return featured[code];
    const p = profiles[code],
      i = all.indexOf(code);
    return { frame: i % 2 === 0 ? 1 : 0, look: p.pair[(i % 4 > 1 ? 2 : 0) + p.first] };
  }
  function openCard(index) {
    current = (index + shown.length) % shown.length;
    const code = shown[current],
      p = profiles[code];
    let { frame, look } = example(code);
    $("issue").textContent = "NO. " + number(all.indexOf(code) + 1) + "   /   " + p.brand;
    $("counter").textContent = number(current + 1) + " / " + number(shown.length);
    $("title").textContent = p.title;
    $("story").textContent = p.story;
    $("reason").textContent = p.line;
    $("source").href = p.source;
    $("sample").open = false;
    $("keyNote").textContent =
      "四项中至少选中两项" +
      (p.focus ? "，其中第 " + p.focus.map(number).join("、") + " 题至少选中一项。" : "。");
    $("clues").replaceChildren(
      ...p.keys.map((n) => {
        const item = document.createElement("li");
        const selection = chosen(n, p.signals[n - 1]);
        item.append(el("b", number(n) + "  " + selection[2]), selection[1]);
        return item;
      }),
    );
    const update = () => {
      $("car").replaceChildren(p.name, el("span", " · " + p.colors[frame]));
      $("view").src = src([code, frame, look].join("-"));
      $("view").alt = [p.title, p.name, p.scenes[frame], outfits[look]].join(" · ");
      $("route").replaceChildren(
        ...questions.map((q, i) => {
          const n = i + 1;
          const opt =
            q.axis === "frame"
              ? q.options[frame]
              : q.axis === "style"
                ? q.options[Math.floor(p.pair.indexOf(look) / 2)]
                : chosen(n, p.signals[i]);
          const item = document.createElement("li");
          if (p.keys.includes(n)) item.className = "key";
          item.append(el("b", number(n) + "   " + "ABC"[q.options.indexOf(opt)]), opt[1]);
          return item;
        }),
      );
    };
    tabs("places", p.scenes, frame, (i) => {
      frame = i;
      update();
    });
    tabs(
      "outfits",
      p.pair.map((k) => outfits[k]),
      p.pair.indexOf(look),
      (i) => {
        look = p.pair[i];
        update();
      },
    );
    if (!$("detail").open) $("detail").showModal();
    $("detail").scrollTop = 0;
  }
  function linkedCar(code) {
    const p = profiles[code];
    const link = el("button", "");
    link.append(el("strong", p.name), el("span", p.title));
    link.onclick = () => openCard(all.indexOf(code));
    return link;
  }
  function printQuestion(i) {
    const q = questions[i],
      n = i + 1;
    $("station").textContent = "第 " + number(n) + " 站   /   " + q.when;
    $("scene").textContent = q.question;
    $("rule").textContent = q.axis
      ? "这题只决定" +
        (q.axis === "frame" ? "取景和配色" : "穿搭风格") +
        "，称号和车型不变。下面以问界 M6 的「晴天调色师」为例。"
      : "关键选择加 3 分，其他契合项加 2 分。至少命中四项关键选择中的两项，再比较十道题总分。点开车型可看具体要求。";
    $("branches").classList.toggle("artwork", !!q.axis);
    $("branches").replaceChildren(
      ...q.options.map(([value, text, trait], index) => {
        const block = document.createElement("section");
        const top = el("div", "");
        top.append(el("b", "ABC"[index]), el("strong", trait));
        block.append(top, el("h3", text));
        if (q.axis) {
          const p = profiles.m06;
          const frame = q.axis === "frame" ? index : 1;
          const look = p.pair[(q.axis === "style" ? index * 2 : 0) + 1];
          const img = new Image();
          img.src = src(["m06", frame, look].join("-"));
          img.alt = p.scenes[frame] + " · " + p.colors[frame] + " · " + outfits[look];
          block.append(img, el("p", img.alt));
          return block;
        }
        const eligible = all.filter((code) => profiles[code].signals[i] === value);
        const key = eligible.filter((code) => profiles[code].keys.includes(n));
        const other = eligible.filter((code) => !key.includes(code));
        block.append(el("p", "关键选择  +3"), ...key.map(linkedCar));
        if (other.length) {
          const more = document.createElement("details");
          more.append(
            el("summary", "其他契合车型  +2  （" + other.length + "）"),
            ...other.map(linkedCar),
          );
          block.append(more);
        }
        return block;
      }),
    );
  }
  const initialIntro = $("guideIntro").textContent;
  let step = 0;
  function showWall() {
    $("cars").hidden = $("wall").hidden = mode === 2;
    $("byQuestion").hidden = mode !== 2;
    $("guideIntro").textContent = [
      initialIntro,
      "按品牌对照车型定位与称号。点开任意一行，查看关键场景和答题示例。",
      "选一道题，看看每个回答与哪些车合拍。点车型可查看完整搭配。",
    ][mode];
    if (mode === 2) {
      shown = all;
      $("wall").replaceChildren();
      tabs(
        "steps",
        questions.map((_, i) => number(i + 1)),
        step,
        (i) => {
          step = i;
          printQuestion(i);
          bookmark();
        },
      );
      return;
    }
    shown = group === 0 && mode === 0 ? covers : groups[group];
    $("wall").classList.toggle("table", !!mode);
    $("wall").replaceChildren(
      ...shown.map((code, index) => {
        const p = profiles[code],
          b = document.createElement("button");
        const heading = el("strong", p.name),
          tags = p.keys.map((n) => chosen(n, p.signals[n - 1])[2]);
        b.setAttribute("aria-label", p.name + " · " + p.title);
        if (mode === 0) {
          const { frame, look } = example(code);
          const img = new Image();
          img.loading = "lazy";
          img.decoding = "async";
          img.src = src([code, frame, look].join("-"));
          img.alt = p.title;
          b.append(img, heading, el("span", tags.join(" · ")));
        } else {
          heading.append(el("em", p.title));
          const traits = document.createElement("span");
          traits.className = "traits";
          traits.append(...tags.map((t) => el("b", t)));
          b.append(heading, traits, el("span", p.line));
        }
        b.onclick = () => openCard(index);
        return b;
      }),
    );
  }
  $("close").onclick = () => $("detail").close();
  $("next").onclick = () => openCard(current + 1);
  $("prev").onclick = () => openCard(current - 1);
  $("detail").onkeydown = (e) => {
    if (e.key === "ArrowRight") openCard(current + 1);
    if (e.key === "ArrowLeft") openCard(current - 1);
  };
  const groups = [
    all,
    ...brands.map((brand) => all.filter((code) => profiles[code].brand === brand)),
  ];
  function fromHash() {
    const q = location.hash.match(/^#q(0?[1-9]|1[0-2])$/);
    if (q) step = Number(q[1]) - 1;
    return q ? 2 : location.hash === "#match" ? 1 : 0;
  }
  function bookmark() {
    const hash = mode === 2 ? "#q" + (step + 1) : mode === 1 ? "#match" : "#wall-top";
    try {
      history.replaceState(null, "", hash);
    } catch {
      /* 部分离线浏览器禁用历史记录 */
    }
  }
  tabs("mode", ["海报", "匹配表", "看题目"], fromHash(), (i) => {
    mode = i;
    if (shown.length) {
      showWall();
      bookmark();
    }
  });
  tabs(
    "cars",
    ["全部", ...brands].map((title, i) => title + "  " + groups[i].length),
    0,
    (i) => {
      group = i;
      showWall();
    },
  );
  window.addEventListener("hashchange", () => {
    if ($("detail").open) $("detail").close();
    $("mode").children[fromHash()].click();
  });
})().catch(() => {
  document.getElementById("wall").textContent = "图鉴暂时无法打开，请刷新后再试。";
});
