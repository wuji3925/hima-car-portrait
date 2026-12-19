// 邀请码位于 URL 片段，服务端不会把它当作路径或查询参数。
const message = document.getElementById("joining");
const resume = document.getElementById("resume");
let ticket = location.hash.slice(1);
async function enter() {
  resume.hidden = true;
  message.textContent = "正在打开本轮专属试用…";
  try {
    const response = await fetch("/api/invite", {
      method: "POST", headers: {"Content-Type": "application/json"}, body: JSON.stringify({ticket})
    });
    if (!response.ok) {
      message.textContent = response.status === 403 ? "邀请已失效，请使用本轮最新的二维码。" : "连接暂时中断，请重试。";
      resume.hidden = response.status === 403;
      return;
    }
    // 链接中的邀请码不进入相册、截图地址栏或后续请求。
    if (!(await fetch("/api/config")).ok) {
      message.textContent = "请允许浏览器使用 Cookie，或在系统浏览器中打开邀请链接。";
      return;
    }
    history.replaceState(null, "", "/");
    location.reload();
  } catch {
    message.textContent = "连接中断，请检查网络后重试。";
    resume.hidden = false;
  }
}
resume.onclick = enter;
window.addEventListener("hashchange", () => {
  ticket = location.hash.slice(1);
  if (/^[A-Za-z0-9_-]{28}$/.test(ticket)) enter();
});
if (/^[A-Za-z0-9_-]{28}$/.test(ticket)) enter();
