// 服装用前三站的偏好。车型独立使用原版十题评分，不参考照片或版型。
(function (root) {
  "use strict";
  const trip = typeof module !== "undefined" ? require("./match.js") : matchTrip;
  const letters = ["a", "b", "c"];
  function costume(book, answers, cut = "") {
    if (!["", "F", "M"].includes(cut)) return;
    const choices = book.plan.trios[answers.slice(0, 3).join("")];
    return choices?.find((look) => look.startsWith(cut));
  }

  function rankScenes(book, answers, profile, look) {
    const p = book.profiles[profile];
    const rows = book.plan.spots[look].map((id) => {
      const [end, memory] = book.plan.signals[id];
      const index = p.scenes.indexOf(id);
      const cues = book.locations[id].clues.filter(
        (code) => answers[Number(code.slice(0, -1)) - 1] === code.slice(-1),
      );
      const prior = (index < 0 ? 0 : 5) + 2 * cues.length + Number(p.preferred[index] === look);
      return { id, end, memory, tone: p.tones[index], prior };
    });
    function score(row, ending, recall, weight = 1) {
      const points = (row.end === ending ? 9 : 0) + (row.memory === recall ? 8 : 0);
      return weight * points + row.prior + (row.tone === ending ? 2 : 0);
    }

    // 部分穿搭只适合两处景。若前十题的偏好让某个收尾问题在九种组合下完全失效，
    // 加重最后两票。按整份前缀统一加权，不能因某个选项被点中后才决定是否改规则。
    const grid = letters.map((end) =>
      letters.map((memory) => {
        let first = rows[0],
          best = -1;
        for (const row of rows) {
          const points = score(row, end, memory);
          if (points > best) {
            first = row;
            best = points;
          }
        }
        return first.id;
      }),
    );
    const memories = grid.some((row) => row.some((id) => id !== row[0]));
    const endings = grid.some((row) => row.some((id, i) => id !== grid[0][i]));
    const weight = memories && endings ? 1 : 2;
    const value = (row) => score(row, answers[10], answers[11], weight);
    return rows.sort((a, b) => value(b) - value(a)).map((r) => r.id);
  }

  function predict(book, answers, cut = "") {
    if (!Array.isArray(answers) || answers.length !== 12 || !answers.every((v) => letters.includes(v)))
      return null;
    const rank = trip.rank(book, answers);
    const look = costume(book, answers, cut);
    if (!rank || !look) return null;
    return { ...rank, look, scene: rankScenes(book, answers, rank.profile, look)[0] };
  }
  function colorIndex(book, profile, scene) {
    const p = book.profiles[profile],
      index = p.scenes.indexOf(scene);
    return index < 0 ? Number(book.plan.signals[scene][0] === p.tones[1]) : index;
  }

  // 只从实际选项提取证据。没有命中的收尾题不拿来解释地点，手换的画面单独说明。
  function describe(book, answers, cut, selected) {
    const rank = predict(book, answers, cut);
    if (!rank) return null;
    const { look, scene } = selected || rank;
    const p = book.profiles[rank.profile];
    const item = (n) => {
      const q = book.questions[n - 1];
      const [code, text, trait, moment, clause] = q.options.find(([k]) => k === answers[n - 1]);
      return { n, code, text, trait, moment, clause, when: q.when };
    };
    const cues = book.locations[scene].clues
      .filter((s) => answers[parseInt(s, 10) - 1] === s.slice(-1))
      .map((s) => item(parseInt(s, 10)));
    const ending = [item(11), item(12)].filter((v, i) => v.code === book.plan.signals[scene][i]);
    const place = book.locations[scene];
    const recommendedScene = rankScenes(book, answers, rank.profile, look)[0];
    const evidence = rank.evidence.map(item);
    const hits = p.keys.filter((n) => p.signals[n - 1] === answers[n - 1]).map(item);
    // 只选展示哪两句，不改分。G9 尽量同时举出探路和看远景，R7 兼顾出发和停留。
    const themes = {
      g09: [
        [1, 10],
        [9, 5],
      ],
      r27: [
        [1, 4, 2],
        [6, 8, 7],
      ],
    }[rank.profile];
    const example = (group) => group.map((n) => evidence.find((v) => v.n === n)).find(Boolean);
    const pair = themes?.map(example);
    const moments = (pair?.every(Boolean) ? pair : evidence.slice(0, 2)).sort((a, b) => a.n - b.n);
    const used = (v) => Number(moments.some((m) => m.n === v.n));
    const locationCues = [...ending, ...cues.slice().sort((a, b) => used(a) - used(b))].slice(0, 2);
    const color = p.colors[colorIndex(book, rank.profile, scene)];
    return {
      rank,
      evidence,
      moments,
      locationCues,
      hits,
      cues,
      ending,
      color,
      place,
      recommendedScene,
      opening: [1, 2, 3].map(item),
      lookNote: book.lookNotes[look],
    };
  }

  const api = { costume, rankScenes, predict, colorIndex, describe };
  if (typeof module !== "undefined") module.exports = api;
  else root.roadPlan = api;
})(typeof window === "undefined" ? null : window);
