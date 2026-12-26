(async () => {
  "use strict";
  const $ = (id) => document.getElementById(id);
  const book = window.tripBook || (await fetch("/road/book").then((r) => r.json()));
  const { profiles, pictures, questions, outfits } = book;
  const all = Object.keys(profiles);
  const brands = ["问界", "智界", "享界", "尊界", "尚界"];
  const number = (n) => String(n).padStart(2, "0");
  const { album, locations, actions } = book;
  const src = (key) =>
    pictures ? pictures[key] : (album ? "/road/issue/" : "/road/sample/") + key + ".png";
  const cue = (key) => (pictures ? pictures[key] : "/road/issue/" + key + ".webp");
  const place = (key) => (album ? locations[key].place + " · " + locations[key].subject : key);
  const cues = (p, frame) => [...p.signals.slice(0, 10), p.scenes[frame]];
  const label = (look) => (album ? actions[look] + " · " + outfits[look] : outfits[look]);
  if (album) {
    document.body.classList.add("album");
    $("volume").textContent = "VOL. 03";
    $("guideIntro").textContent =
      "五界的 22 位旅行搭档，12 处风景，12 套穿搭动作。点开海报，换一处取景试试。";
    $("outfitLabel").textContent = "入镜";
    $("exampleHelp").textContent =
      "这是一种能得到这张海报的答法。红色标出四项关键选择，最后两题会跟着取景和动作一起变。";
    $("previewNote").textContent =
      "年款及特别版单列。称号和故事为游戏创作，虚构人物与新场景仅供内部试装。";
    for (const code of all)
      $("lensModel").add(new Option(profiles[code].name + " · " + profiles[code].title, code));
    $("lensModel").value = "m06";
  }
  const chosen = (n, code) => questions[n - 1].options.find(([k]) => k === code);
  const el = (tag, label) => {
    const node = document.createElement(tag);
    node.textContent = label;
    return node;
  };
  function tabs(id, list, init, change, thumbs) {
    $(id).replaceChildren(
      ...list.map((label, i) => {
        const b = el("button", label);
        if (thumbs) {
          const img = new Image();
          img.src = cue(thumbs[i]);
          img.alt = "";
          b.prepend(img);
        }
        b.onclick = () => {
          for (const btn of $(id).children) btn.setAttribute("aria-pressed", btn === b);
          change(i);
        };
        return b;
      }),
    );
    $(id).children[init].click();
  }
  const featured = album
    ? Object.fromEntries(
        [
          ["m06", 0],
          ["r27", 0],
          ["g09", 0],
          ["s8d", 1],
          ["z7t", 0],
        ].map(([code, frame]) => [code, { frame, look: profiles[code].preferred[frame] }]),
      )
    : {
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
    current,
    spot = "B22",
    pose;
  // 同一车型在各个筛选条件下保持相同的代表取景和穿搭。
  function example(code) {
    if (mode === 3) return { frame: profiles[code].scenes.indexOf(spot), look: pose };
    if (featured[code]) return featured[code];
    const p = profiles[code],
      i = all.indexOf(code);
    if (album) return { frame: i % 2, look: p.preferred[i % 2] };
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
      $("view").alt = [p.title, p.name, place(p.scenes[frame]), label(look)].join(" · ");
      const answers = album ? [...cues(p, frame), look] : [...p.signals];
      $("route").replaceChildren(
        ...questions.map((_, i) => {
          const q = tripQuestion(book, answers, i);
          const n = i + 1;
          const opt =
            album || !q.axis
              ? q.options.find(([k]) => k === answers[i])
              : q.axis === "frame"
                ? q.options[frame]
                : q.options[Math.floor(p.pair.indexOf(look) / 2)];
          const item = document.createElement("li");
          if (p.keys.includes(n)) item.className = "key";
          item.append(el("b", number(n) + "   " + "ABCDE"[q.options.indexOf(opt)]), opt[1]);
          return item;
        }),
      );
    };
    tabs("places", p.scenes.map(place), frame, (i) => {
      frame = i;
      const options = album
        ? tripQuestion(book, cues(p, frame), 11).options.map((o) => o[0])
        : p.pair;
      tabs("outfits", options.map(label), Math.max(0, options.indexOf(look)), (j) => {
        look = options[j];
        update();
      });
    });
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
  let lensFrame = 0;
  $("lensModel").onchange = () => {
    lensFrame = 0;
    printQuestion(step);
  };
  function printQuestion(i) {
    const illustrate = album && !!questions[i].axis;
    const car = illustrate ? $("lensModel").value : "m06";
    const model = profiles[car];
    const q = illustrate ? tripQuestion(book, cues(model, lensFrame), i) : questions[i],
      n = i + 1;
    $("lens").hidden = !illustrate;
    $("lensFrame").hidden = q.axis !== "pose";
    if (q.axis === "pose") {
      tabs("lensFrame", model.scenes.map(place), lensFrame, (selected) => {
        if (lensFrame !== selected) {
          lensFrame = selected;
          printQuestion(i);
        }
      });
    }
    $("station").textContent = "第 " + number(n) + " 站   /   " + q.when;
    $("scene").textContent = q.question;
    $("rule").textContent = illustrate
      ? q.axis === "frame"
        ? "前十题选出「" + model.title + "」。这两处风景各有自己的车色和寄语，下面展示推荐造型。"
        : "来到" +
          place(model.scenes[lensFrame]) +
          "。点上方的另一处取景可换一组动作，称号和车型会保留。"
      : q.axis
        ? "这题只决定" +
          (q.axis === "frame" ? "取景和配色" : "穿搭风格") +
          "，称号和车型不变。下面以问界 M6 的「晴天调色师」为例。"
        : "关键选择加 3 分，其他契合项加 2 分。至少命中四项关键选择中的两项，再比较十道题总分。点开车型可看具体要求。";
    $("branches").classList.toggle("artwork", !!q.axis);
    $("branches").classList.toggle("pose", q.axis === "pose");
    $("branches").replaceChildren(
      ...q.options.map(([value, text, trait], index) => {
        const block = document.createElement("section");
        const top = el("div", "");
        top.append(el("b", "ABCDE"[index]), el("strong", trait));
        block.append(top, el("h3", text));
        if (q.axis) {
          const frame = q.axis === "frame" ? index : album ? lensFrame : 1;
          const look = album
            ? q.axis === "pose"
              ? value
              : model.preferred[frame]
            : model.pair[(q.axis === "style" ? index * 2 : 0) + 1];
          const img = new Image();
          img.src = src([car, frame, look].join("-"));
          img.alt =
            q.axis === "pose"
              ? outfits[look] + " · " + model.colors[frame]
              : model.colors[frame] + " · " + label(look);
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
  function showPlaces() {
    const ids = Object.keys(locations);
    tabs(
      "spots",
      ids.map((k) => locations[k].place),
      ids.indexOf(spot),
      (index) => {
        const next = ids[index];
        if (next !== spot) pose = null;
        spot = next;
        const loc = locations[spot];
        shown = all.filter((code) => profiles[code].scenes.includes(spot));
        $("spotName").textContent = place(spot) + "  /  " + shown.length + " 款";
        tabs(
          "poses",
          loc.looks.map((k) => actions[k]),
          Math.max(0, loc.looks.indexOf(pose)),
          (i) => {
            pose = loc.looks[i];
            cards();
            bookmark();
          },
          loc.looks,
        );
      },
      ids,
    );
  }
  function showWall() {
    $("cars").hidden = mode >= 2;
    $("wall").hidden = mode === 2;
    $("byPlace").hidden = mode !== 3;
    $("byQuestion").hidden = mode !== 2;
    $("guideIntro").textContent = [
      initialIntro,
      "按品牌对照车型定位与称号。点开任意一行，查看关键场景和答题示例。",
      "选一道题，看看每个回答与哪些车合拍。点车型可查看完整搭配。",
      "挑一处风景和一个动作，看看哪些车型能拍出这一张。点开海报，可以查看完整答法。",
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
    if (mode === 3) return showPlaces();
    shown = group === 0 && mode === 0 ? covers : groups[group];
    cards();
  }
  function cards() {
    $("wall").classList.toggle("table", mode === 1);
    $("wall").replaceChildren(
      ...shown.map((code, index) => {
        const p = profiles[code],
          b = document.createElement("button");
        const heading = el("strong", p.name),
          tags = p.keys.map((n) => chosen(n, p.signals[n - 1])[2]);
        b.setAttribute("aria-label", p.name + " · " + p.title);
        if (mode !== 1) {
          const { frame, look } = example(code);
          const img = new Image();
          img.loading = "lazy";
          img.decoding = "async";
          img.src = src([code, frame, look].join("-"));
          img.alt = p.title;
          b.append(
            img,
            heading,
            el(
              "span",
              album
                ? mode === 3
                  ? p.title
                  : locations[p.scenes[frame]].place + " · " + actions[look]
                : tags.join(" · "),
            ),
          );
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
    if (album && Object.hasOwn(locations, location.hash.slice(1))) {
      spot = location.hash.slice(1);
      pose = null;
      return 3;
    }
    const q = location.hash.match(/^#q(0?[1-9]|1[0-2])$/);
    if (q) step = Number(q[1]) - 1;
    return q ? 2 : location.hash === "#match" ? 1 : 0;
  }
  function bookmark() {
    const hash =
      mode === 3
        ? "#" + spot
        : mode === 2
          ? "#q" + (step + 1)
          : mode === 1
            ? "#match"
            : "#wall-top";
    try {
      history.replaceState(null, "", hash);
    } catch {
      /* 部分离线浏览器禁用历史记录 */
    }
  }
  tabs("mode", ["海报", "匹配表", "看题目", ...(album ? ["取景册"] : [])], fromHash(), (i) => {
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
