const $ = (id) => document.getElementById(id);
let photoId = sessionStorage.getItem("photoId");
let taskId = sessionStorage.getItem("taskId");
let busy = false;
let requestId = sessionStorage.getItem("pendingRequest");
let timer;
let resultUrl;
const savedGender = sessionStorage.getItem("gender") || "男";
document.querySelectorAll("[name=gender]").forEach((input) => {
  input.checked = input.value === savedGender;
  input.addEventListener("change", () =>
    sessionStorage.setItem("gender", input.value),
  );
});
let consentId;
fetch("/api/config").then(response => response.json()).then(config => {
  consentId = config.consent;
  $("service").textContent = config.mode;
  $("consent").disabled = false;
  $("consent").checked = sessionStorage.getItem("photoConsent") === consentId;
}).catch(() => fail("未能读取绘图服务，请刷新页面"));
$("consent").addEventListener("change", () => {
  sessionStorage.setItem("photoConsent", $("consent").checked ? consentId : "");
});
function screen(name) {
  ["create", "processing", "result"].forEach(
    (id) => ($(id).hidden = id !== name),
  );
}
function fail(message) {
  $("error").textContent = message;
  $("error").hidden = false;
}
async function post(path, data) {
  const response = await fetch(path, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(data),
  });
  const payload = await response.json();
  if (!response.ok)
    throw new Error(payload.error || "请求没有完成，请再试一次");
  return payload;
}
async function resize(file) {
  const url = URL.createObjectURL(file);
  try {
    const image = new Image();
    image.src = url;
    await image.decode();
    const scale = Math.min(1, 1600 / Math.max(image.width, image.height));
    const canvas = document.createElement("canvas");
    canvas.width = Math.round(image.width * scale);
    canvas.height = Math.round(image.height * scale);
    canvas.getContext("2d").drawImage(image, 0, 0, canvas.width, canvas.height);
    return canvas.toDataURL("image/jpeg", 0.92);
  } finally {
    URL.revokeObjectURL(url);
  }
}
$("photo").addEventListener("change", async () => {
  const file = $("photo").files[0];
  if (!file || busy) return;
  photoId = null;
  sessionStorage.removeItem("photoId");
  requestId = null;
  sessionStorage.removeItem("pendingRequest");
  $("error").hidden = true;
  busy = true;
  $("generate").disabled = true;
  $("uploadText").textContent = "正在准备照片…";
  $("uploadText").hidden = false;
  try {
    const image = await resize(file);
    $("preview").src = image;
    $("preview").hidden = false;
    const response = await post("/api/photos", { image });
    photoId = response.photo_id;
    sessionStorage.setItem("photoId", photoId);
    $("uploadText").hidden = true;
    $("change").hidden = false;
  } catch (error) {
    $("uploadText").textContent = "点击重新选择一张清晰照片";
    fail(error.message || "照片读取失败，请选择 JPG 或 PNG");
  } finally {
    busy = false;
    $("generate").disabled = false;
  }
});
async function submit(event) {
  if (event) event.preventDefault();
  if (busy) return;
  if (!photoId) return fail("先上传一张照片吧");
  if (!$("consent").checked) return fail("请先确认照片使用说明");
  busy = true;
  $("generate").disabled = true;
  $("again").disabled = true;
  $("error").hidden = true;
  requestId ||= crypto.randomUUID();
  sessionStorage.setItem("pendingRequest", requestId);
  try {
    const response = await post("/api/tasks", {
      photo_id: photoId,
      consent: consentId,
      gender: document.querySelector("[name=gender]:checked").value,
      request_id: requestId,
    });
    taskId = response.task_id;
    sessionStorage.setItem("taskId", taskId);
    requestId = null;
    sessionStorage.removeItem("pendingRequest");
    screen("processing");
    poll();
  } catch (error) {
    fail(error.message);
    busy = false;
    $("generate").disabled = false;
    $("again").disabled = false;
  }
}
async function poll() {
  clearTimeout(timer);
  try {
    const response = await fetch("/api/tasks/" + taskId);
    const task = await response.json();
    if (!response.ok) throw new Error(task.error);
    $("stage").textContent = task.message;
    $("detail").textContent =
      task.stage === "queued"
        ? task.ahead
          ? "前面有 " + task.ahead + " 份创作，轮到你后即开始"
          : "马上开始创作"
        : "正在把你的模样画进这次旅行";
    if (task.stage === "done") {
      busy = false;
      $("generate").disabled = false;
      $("again").disabled = false;
      resultUrl = task.result_url;
      $("poster").src = resultUrl;
      $("combo").textContent =
        task.choice.model +
        " · " +
        task.choice.color +
        " / " +
        task.choice.look +
        " / " +
        task.choice.background;
      screen("result");
      return;
    }
    if (task.stage === "failed") {
      sessionStorage.removeItem("taskId");
      screen("create");
      busy = false;
      $("generate").disabled = false;
      return fail(task.error);
    }
  } catch (error) {
    if (/过期|不属于/.test(error.message)) {
      sessionStorage.removeItem("taskId");
      busy = false;
      screen("create");
      return fail(error.message);
    }
    $("detail").textContent = "连接有些慢，正在恢复进度…";
  }
  timer = setTimeout(poll, 3000);
}
$("form").addEventListener("submit", submit);
$("again").addEventListener("click", () => {
  requestId = null;
  submit();
});
$("restart").addEventListener("click", () => {
  clearTimeout(timer);
  sessionStorage.removeItem("taskId");
  taskId = null;
  screen("create");
});
$("save").addEventListener("click", async () => {
  try {
    const response = await fetch(resultUrl);
    if (!response.ok) throw new Error("作品已过期");
    const blob = await response.blob();
    const file = new File([blob], "我的专属爱车.png", { type: "image/png" });
    const mobile = /iPhone|iPad|Android/i.test(navigator.userAgent);
    if (mobile && navigator.canShare && navigator.canShare({ files: [file] })) {
      await navigator.share({ files: [file] });
    } else {
      const link = document.createElement("a");
      link.href = URL.createObjectURL(blob);
      link.download = file.name;
      link.click();
      setTimeout(() => URL.revokeObjectURL(link.href), 5000);
    }
  } catch (error) {
    if (error.name !== "AbortError") fail("可以长按合照保存到手机");
  }
});
if (taskId) {
  busy = true;
  screen("processing");
  poll();
}
