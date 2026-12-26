// 新刊调整了取景和题序，沿用经典版的十项偏好。入镜动作与取景不参与车型计分。
// 同分依次看命中题数、同行评语、出发动机、选路等，不使用目录顺序或随机数。
function rankTrip(book, answers) {
  const priority = book.album
    ? [10, 1, 3, 9, 5, 2, 6, 4, 7, 8]
    : [11, 1, 3, 10, 5, 2, 6, 4, 7, 9];
  const chosen = [];
  for (const n of priority) {
    chosen[n] = book.questions[n - 1].options.find(
      ([value]) => value === answers[n - 1],
    );
    if (!chosen[n]) return null;
  }
  let winner = null;
  for (const [code, p] of Object.entries(book.profiles)) {
    const hits = priority.filter((n) => p.signals[n - 1] === chosen[n][0]);
    const keys = hits.filter((n) => p.keys.includes(n));
    // 4 个特征场景至少命中 2 个。若车型有特定主题，也要命中相关场景。
    if (keys.length < 2 || (p.focus && !keys.some((n) => p.focus.includes(n))))
      continue;
    const score = 2 * hits.length + keys.length;
    if (winner && score < winner.score) continue;
    if (winner && score === winner.score) {
      if (hits.length < winner.hits.length) continue;
      if (hits.length === winner.hits.length) {
        const weight = (n, all, main) =>
          main.includes(n) ? 3 : all.includes(n) ? 2 : 0;
        const advantage = (n) =>
          weight(n, hits, keys) - weight(n, winner.hits, winner.keys);
        const first = priority.find((n) => advantage(n) !== 0);
        if (first && advantage(first) < 0) continue;
        // 当前题库已穷举无完全同票。未来增补时避免遍历顺序影响结果。
        if (!first && code > winner.code) continue;
      }
    }
    winner = { code, hits, keys, score };
  }
  if (!winner) return null;
  const { code, hits, keys } = winner;
  const focus = book.profiles[code].focus || [];
  const evidence = [
    ...new Set([...keys.filter((n) => focus.includes(n)), ...keys, ...hits]),
  ].slice(0, 3);
  return {
    profile: code,
    evidence,
    traces: evidence.map((n) => chosen[n][3]),
    labels: evidence.map((n) => chosen[n][2]),
  };
}

// 十二张题卡的文案和配图固定，直到交卷才将三种告别心情与回忆方式转成画面。
function tripQuestion(book, _answers, index) {
  return book.questions[index];
}

function photoMatch(book, p, answers, cut) {
  const [goodbye, memory] = answers.slice(10);
  if (!["a", "b", "c"].includes(goodbye) || !["a", "b", "c"].includes(memory))
    return null;
  const hit = (cue) => answers[Number(cue.slice(0, -1)) - 1] === cue.slice(-1);
  // 每条路线各有一个更契合的告别方式。遇到第三种，比较此前四条线索。
  let frame = p.tones.indexOf(goodbye);
  if (frame === -1) {
    const [a, b] = p.scenes.map(
      (scene) => book.locations[scene].clues.filter(hit).length,
    );
    frame = b > a ? 1 : 0;
  }
  // 同一地点的三个回忆方向互不重叠。若有两个动作，用前面一道偏好题区分。
  const loc = book.locations[p.scenes[frame]];
  const fits = (look) => !cut || look.startsWith(cut);
  // 可选范围只约束初次匹配，不从脸或回答推断性别。优先同一回忆方式。
  const pick = (group) => {
    const options = Object.values(group).filter(fits);
    const suffix = Object.keys(group).find(
      (key) => hit(key) && fits(group[key]),
    );
    return (
      group[suffix] ||
      (options.includes(p.preferred[frame]) ? p.preferred[frame] : options[0])
    );
  };
  // 若这组没有所选款式，按相邻意图找同景动作，仍保留前序线索。
  const order = { a: "acb", b: "bac", c: "cba" }[memory];
  const look = [...order].map((v) => pick(loc.moments[v])).find(Boolean);
  if (!look) return null;
  return { frame, look };
}

function matchTrip(book, answers, cut = "") {
  if (!Array.isArray(answers) || answers.length !== book.questions.length)
    return null;
  const score = rankTrip(book, answers);
  if (!score) return null;
  if (book.album) {
    if (!["", "M", "F"].includes(cut)) return null;
    const photo = photoMatch(book, book.profiles[score.profile], answers, cut);
    return photo ? { ...score, ...photo } : null;
  }
  for (const [i, q] of book.questions.entries()) {
    if (!q.axis) continue;
    const selected = q.options.findIndex(([v]) => v === answers[i]);
    if (selected < 0) return null;
    score[q.axis] = selected;
  }
  return score;
}
matchTrip.question = tripQuestion;
matchTrip.rank = rankTrip;
if (typeof module !== "undefined") module.exports = matchTrip;
