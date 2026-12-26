// 以真实题号描述偏好，入镜（8）和取景（12）不参与车型计分。
// 同分依次看命中题数、返程评语、出发动机、选路等，不使用目录顺序或随机数。
const priority = [11, 1, 3, 10, 5, 2, 6, 4, 7, 9];

function matchTrip(book, answers) {
  if (!Array.isArray(answers) || answers.length !== book.questions.length)
    return null;
  const chosen = [];
  const styling = {};
  for (const [i, q] of book.questions.entries()) {
    const option = q.options.find(([code]) => code === answers[i]);
    if (!option) return null;
    chosen[i + 1] = option;
    if (q.axis) styling[q.axis] = q.options.indexOf(option);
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
    frame: styling.frame,
    style: styling.style,
    evidence,
    traces: evidence.map((n) => chosen[n][3]),
    labels: evidence.map((n) => chosen[n][2]),
  };
}
if (typeof module !== "undefined") module.exports = matchTrip;
