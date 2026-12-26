// 答案只在本页计分。服务端只接收已编目的版本、称号、构图和造型。
function matchTrip(book, answers) {
  if (!Array.isArray(answers) || answers.length !== book.questions.length)
    return null;
  const groups = {};
  for (const [i, q] of book.questions.entries()) {
    const option = q.options.find(([code]) => code === answers[i]);
    if (!option) return null;
    (groups[q.axis] ||= []).push(option);
  }
  // 优先选票数最多的一项。若两项同票，以最近一次选择（返程片名）为准。
  function favorite(axis) {
    const votes = groups[axis].map((option) => option[0]);
    const count = (code) => votes.filter((v) => v === code).length;
    return votes.reduce((a, b) => (count(a) > count(b) ? a : b));
  }
  const wish = favorite("wish"),
    rhythm = favorite("rhythm"),
    voice = favorite("voice");
  const profile = wish + rhythm + voice;
  const frame = favorite("frame") === "g" ? 1 : 0;
  const style = favorite("style") === "d" ? 1 : 0;
  const detail = (axis, code) => groups[axis].find((x) => x[0] === code)[2];
  return {
    profile,
    frame,
    style,
    traces: [
      detail("wish", wish),
      detail("rhythm", rhythm),
      detail("voice", voice),
    ],
    labels: [
      { w: "探索", a: "审美", c: "相伴" }[wish],
      rhythm === "p" ? "有备而来" : "随心出发",
      voice === "o" ? "乐于分享" : "静静感受",
    ],
  };
}
if (typeof module !== "undefined") module.exports = matchTrip;
