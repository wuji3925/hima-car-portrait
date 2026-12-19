const $ = id => document.getElementById(id);
const store = sessionStorage;
const genders = [...document.querySelectorAll('[name="gender"]')];
let photoId = store.getItem("photoId");
let taskId = store.getItem("taskId");
let requestId = store.getItem("pendingRequest");
let photoData = null;
let heicFile = null;
let route = null;
let busy = false;
let resultUrl;
let pollTimer;

function forgetRequest() {
  requestId = null;
  store.removeItem("pendingRequest");
}
function clearPhoto() {
  if (route?.trial) {
    $("consent").checked = false;
    store.removeItem("photoConsent");
    if (photoId || photoData || heicFile) {
      for (const input of genders) input.checked = false;
      store.removeItem("gender");
    }
  }
  photoData = null;
  heicFile = null;
  $("heicNotice").hidden = true;
  photoId = null;
  store.removeItem("photoId");
  $("preview").hidden = true;
  $("preview").removeAttribute("src");
  $("photo").value = "";
  $("uploadText").textContent = "选择一张自拍";
  $("uploadHint").textContent = "发顶、五官和常戴饰品清晰可见";
  forgetRequest();
}
function screen(name) {
  for (const id of ["create", "processing", "result"]) $(id).hidden = id !== name;
  $("error").hidden = true;
  window.scrollTo(0, 0);
}
function fail(message) {
  $("error").textContent = message;
  $("error").hidden = false;
  $("error").focus();
}
function lock(value) {
  busy = value;
  for (const input of [$("generate"), $("again"), $("restart"), $("photo"), ...genders]) input.disabled = value;
  $("consent").disabled = value || !route;
  if (!value && route?.trial) renderAllowance(route.trial);
}
async function api(path, data) {
  const options = data ? {method: "POST", headers: {"Content-Type": "application/json"}, body: JSON.stringify(data)} : {};
  const response = await fetch(path, options);
  const payload = await response.json();
  if (!response.ok) {
    const error = new Error(payload.error || "请求未完成，请重试");
    error.status = response.status;
    throw error;
  }
  return payload;
}
function renderAllowance(trial) {
  const closed = trial.expires * 1000 <= Date.now();
  $("allowance").textContent = closed ? "本轮已结束" : "剩余 " + trial.remaining + " / " + trial.limit + " 次";
  $("generate").disabled = $("again").disabled = busy || closed || !trial.remaining;
}
async function refreshAllowance() {
  if (!route?.trial) return;
  try {
    const {trial} = await api("/api/config");
    if (trial) {
      route.trial = trial;
      renderAllowance(trial);
    }
  } catch { /* 服务端在接收照片、创建任务与付费前分别校验。 */ }
}
async function configure() {
  const config = await api("/api/config");
  if (!config.mode) throw new Error("未能读取绘图服务，请刷新重试");
  route = config;
  if (config.trial) {
    if (location.hash) history.replaceState(null, "", "/");
    document.body.classList.add("invited");
    $("trial").hidden = false;
    $("via").textContent = "经 Cloudflare 临时通道上传，";
    const price = (config.trial.unit_fen / 100).toFixed(2);
    $("price").textContent = "发送头部裁切和去头服装图，每次预占项目额度 " + price + " 元。";
    $("again").textContent = "再生成一张（计 1 次）";
    $("privacy").textContent = "仅在点击生成后上传。照片经 Cloudflare 临时通道传到项目 Mac，单人头部裁切保留约 30 分钟，处理中的照片完成后清理。火山方舟接收头部裁切和去头服装参考，服务商留存按其规则执行。项目成片和过程图保留约 24 小时，停机可能延后清理。请勿转发试用码。";
    renderAllowance(config.trial);
  } else if (["http:", "https:"].includes(location.protocol) &&
      !["localhost", "127.0.0.1", "[::1]"].includes(location.hostname)) {
    $("entryQr").addEventListener("load", () => { $("scan").hidden = false; });
    $("entryQr").src = "/entry-qr.png?scheme=" + location.protocol.slice(0, -1);
  }
  $("service").textContent = config.trial ? "火山方舟 Seedream 5.5" : config.mode;
  $("consent").disabled = busy;
  $("consent").checked = (!config.trial || !!photoId) && !heicFile && store.getItem("photoConsent") === (config.consent || config.mode);
}
$("consent").addEventListener("change", () => {
  store.setItem("photoConsent", $("consent").checked ? route.consent || route.mode : "");
});
for (const input of genders) {
  input.checked = input.value === store.getItem("gender");
  input.addEventListener("change", () => {
    store.setItem("gender", input.value);
    forgetRequest();
    $("error").hidden = true;
  });
}
async function resize(file) {
  const url = URL.createObjectURL(file);
  try {
    const img = new Image();
    img.src = url;
    await img.decode();
    const scale = Math.min(1, 1600 / Math.max(img.width, img.height));
    const canvas = document.createElement("canvas");
    canvas.width = Math.max(1, Math.round(img.width * scale));
    canvas.height = Math.max(1, Math.round(img.height * scale));
    const ctx = canvas.getContext("2d");
    ctx.fillStyle = "#fff";
    ctx.fillRect(0, 0, canvas.width, canvas.height);
    ctx.drawImage(img, 0, 0, canvas.width, canvas.height);
    return canvas.toDataURL("image/jpeg", .9);
  } finally { URL.revokeObjectURL(url); }
}
function readHeic(file) {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => resolve("data:image/heic;base64," + reader.result.split(",")[1]);
    reader.onerror = reader.onabort = () => reject(reader.error);
    reader.readAsDataURL(file);
  });
}
$("photo").addEventListener("change", async () => {
  const file = $("photo").files[0];
  if (!file || busy) return;
  clearPhoto();
  lock(true);
  $("error").hidden = true;
  $("uploadText").textContent = "正在读取照片…";
  try {
    photoData = await resize(file);
    $("preview").src = photoData;
    $("preview").hidden = false;
    $("uploadText").textContent = "自拍已选好";
    $("uploadHint").textContent = "轻点可换一张";
  } catch {
    clearPhoto();
    if (!/^image\/hei[cf]$/i.test(file.type) && !/\.hei[cf]$/i.test(file.name)) {
      return fail("照片读取失败，请重新选择 JPG、PNG 或 WebP 图片。");
    }
    if (!file.size || file.size > 3 * 1024 * 1024) {
      return fail("本机无法预览，请选择 3 MB 以内的 HEIC 照片或改用 JPG。");
    }
    heicFile = file;
    $("uploadText").textContent = "HEIC 自拍已选好";
    $("uploadHint").textContent = "暂不支持预览，轻点可换一张";
    $("heicNotice").hidden = false;
    $("consent").checked = false;
    store.removeItem("photoConsent");
  } finally { lock(false); }
});
async function submit(event) {
  event.preventDefault();
  if (busy) return;
  const gender = genders.find(input => input.checked)?.value;
  if (!photoData && !heicFile && !photoId) return fail("请先选择一张清晰的单人自拍。");
  if (!gender) return fail("选择性别后就可以制作合照了。");
  if (!route || !$("consent").checked) {
    screen("create");
    return fail(route ? "请先确认照片使用说明。" : "绘图服务尚未就绪，请刷新重试。");
  }
  $("error").hidden = true;
  lock(true);
  const trigger = event.currentTarget === $("again") ? $("again") : $("generate").firstElementChild;
  const label = trigger.textContent;
  try {
    if (!photoId) {
      trigger.textContent = "正在上传自拍…";
      const payload = {image: photoData};
      if (route.trial) payload.consent = route.consent;
      if (heicFile) {
        try {
          payload.image = await readHeic(heicFile);
        } catch {
          lock(false);
          return fail("无法读取 HEIC，请改用 JPG。");
        }
        payload.consent = route.consent;
      }
      const uploaded = await api("/api/photos", payload);
      heicFile = null;
      $("heicNotice").hidden = true;
      photoId = uploaded.photo_id;
      store.setItem("photoId", photoId);
    }
    trigger.textContent = "正在提交…";
    requestId ||= Array.from(crypto.getRandomValues(new Uint8Array(16)), x => x.toString(16).padStart(2, "0")).join("");
    store.setItem("pendingRequest", requestId);
    const task = await api("/api/tasks", {photo_id: photoId, gender, consent: route.consent, request_id: requestId});
    taskId = task.task_id;
    store.setItem("taskId", taskId);
    forgetRequest();
    showProgress();
  } catch (error) {
    if (error.status && error.status < 500) forgetRequest();
    if (/照片已过期/.test(error.message)) {
      clearPhoto();
      screen("create");
    }
    lock(false);
    refreshAllowance();
    fail(error.status ? error.message : "连接中断，请再次提交以继续。");
  } finally { trigger.textContent = label; }
}
function showProgress() {
  screen("processing");
  $("stage").textContent = "正在读取创作进度";
  $("detail").textContent = "请稍候…";
  for (const step of $("stages").children) {
    step.classList.remove("passed");
    step.removeAttribute("aria-current");
  }
  poll();
}
function finishError(message) {
  taskId = null;
  store.removeItem("taskId");
  lock(false);
  screen("create");
  refreshAllowance();
  fail(message || "这次没能完成，请再试一次。");
}
async function poll() {
  clearTimeout(pollTimer);
  try {
    const task = await api("/api/tasks/" + taskId);
    if (task.stage === "failed") return finishError(task.error);
    if (task.stage === "done") {
      resultUrl = task.result_url;
      $("poster").src = resultUrl;
      $("place").textContent = task.choice.background;
      $("car").textContent = task.choice.model;
      $("combo").textContent = [task.choice.color, task.choice.look].filter(Boolean).join(" · ");
      lock(false);
      screen("result");
      refreshAllowance();
      return;
    }
    $("stage").textContent = task.message;
    const details = {
      queued: task.ahead ? "前面还有 " + task.ahead + " 份合照，轮到你就开始绘制。" : "已收到自拍，正在等候绘制。",
      generating: "正在把你的自拍画成卡通人物。",
      composing: "正在将人物、爱车和旅行风景合成一张照片。"
    };
    $("detail").textContent = details[task.stage] || "正在处理你的合照。";
    const steps = [...$("stages").children];
    const current = steps.findIndex(step => step.dataset.stage === task.stage);
    steps.forEach((step, i) => {
      step.classList.toggle("passed", i < current);
      if (i === current) step.setAttribute("aria-current", "step");
      else step.removeAttribute("aria-current");
    });
  } catch (error) {
    if ([401, 403, 404].includes(error.status)) return finishError(error.message);
    $("detail").textContent = "连接暂时中断，正在重新查询同一份合照…";
  }
  pollTimer = setTimeout(poll, 3000);
}
$("form").addEventListener("submit", submit);
$("again").addEventListener("click", submit);
$("restart").addEventListener("click", () => {
  clearPhoto();
  store.removeItem("taskId");
  taskId = null;
  screen("create");
  refreshAllowance();
  $("poster").removeAttribute("src");
  resultUrl = null;
  $("photo").focus();
});
$("save").addEventListener("click", async () => {
  try {
    const response = await fetch(resultUrl);
    if (!response.ok) throw new Error();
    const blob = await response.blob();
    const file = new File([blob], "我的旅行合照.png", {type: blob.type});
    if (/iPhone|iPad|Android/i.test(navigator.userAgent) && navigator.canShare?.({files: [file]})) {
      await navigator.share({files: [file]});
    } else {
      const link = document.createElement("a");
      link.href = URL.createObjectURL(blob);
      link.download = file.name;
      link.click();
      setTimeout(() => URL.revokeObjectURL(link.href), 5000);
    }
  } catch (error) {
    if (error.name !== "AbortError") fail("保存未完成，可长按合照保存到手机。");
  }
});
if (photoId) {
  $("uploadText").textContent = "已上传自拍";
  $("uploadHint").textContent = "可继续使用，也可轻点更换";
}
configure().catch(() => fail("未能读取绘图服务，请刷新页面重试。"));
if (taskId) {
  lock(true);
  showProgress();
}
