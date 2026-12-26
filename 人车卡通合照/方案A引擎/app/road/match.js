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

// 新刊只给出该称号的两条路线。动作取自所选空景的原配推荐，首项按车型定制。
function tripQuestion(book, answers, index) {
  const q = book.questions[index];
  if (!book.album || !q?.axis) return q;
  const score = rankTrip(book, answers);
  if (!score) return null;
  const p = book.profiles[score.profile];
  if (q.axis === "frame")
    return {
      ...q,
      options: p.scenes.map((key) => {
        const loc = book.locations[key];
        return [key, loc.prompt, loc.place + " · " + loc.subject];
      }),
    };
  const scene = answers[10],
    frame = p.scenes.indexOf(scene);
  if (frame < 0) return null;
  const looks = [
    ...new Set([p.preferred[frame], ...book.locations[scene].looks]),
  ];
  return {
    ...q,
    scene,
    options: looks.map((look) => [
      look,
      book.phrases[look],
      book.actions[look],
    ]),
  };
}

function matchTrip(book, answers) {
  if (!Array.isArray(answers) || answers.length !== book.questions.length)
    return null;
  const score = rankTrip(book, answers);
  if (!score) return null;
  if (book.album) {
    const frame = book.profiles[score.profile].scenes.indexOf(answers[10]);
    const look = answers[11];
    if (frame < 0 || !book.locations[answers[10]].looks.includes(look))
      return null;
    return { ...score, frame, look };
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
