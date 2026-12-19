# 随机合照手机测试版

## 试用成本控制与回收

默认网页使用 V9 单自拍。H4.7 仅在显式启动的本机试验和离线评测命令中开放。未部署。启动前先确认费用和照片处理范围。

云服务可在服务端设置一套累计试用额度。三个变量同时填写，禁止复用研究授权。未设置时为兼容既有开发站仅输出启动警告，没有全站费用上限，公开测试前应显式配置并验证。设置不完整或数值无效将拒绝启动。

- `HIMA_WEB_BUDGET_ID` 使用本次网页授权的独立编号。相同编号跨重启累计，更换编号意味着新额度。
- `HIMA_WEB_BUDGET_FEN` 为总上限，正整数，单位分。
- `HIMA_WEB_UNIT_FEN` 为核定的每次预占上限，单位分。按供应商当前价格和输入数量上取整。当前火山单自拍 1024×1536 的校验下限为 18 分。其他模型须另核价。
- 账本在 `app/results/budgets/编号/`。可用次数最多为总额整除单次上限。用尽时新请求在模型提交前被阻止，任务返回失败提示。接单状态未明不退还，不重发。本地恢复和合成不重复预占。更改配置不会将旧任务切到新额度。
- 配额按进程所在磁盘生效，不能作为多个站点或多台设备的联合上限。没有启用新的网页授权时，不要用新编号重置计数。

接口仍接受原有字段。照片格式不正确返回 422，裁切处理繁忙返回 429，存储故障返回 503。后台在处理任务的间隙清理。未激活的上传不允许提交，过期任务不可读，清理失败保留索引待重试。

用户上传单人照片，自选男性 M3 街头棒球装或女性 F1 通勤西装。固定本次造型，从兼容库存抽取已放行车型、车色和场景。桌面页显示当前地址的二维码，手机扫码进入同一制作页。

12 月 9 日的公网测试采用火山方舟 Seedream 5.5。服务端预先设置 ARK_API_KEY，在仓库根运行以下命令。Mac 网页服务与网络需保持在线。

```sh
HIMA_PERSON_PROVIDER=seedream55_person .venv/bin/python scripts/start-test-site.py
```

照片经过单脸检测与裁切，模型只接收一张身份参考。两种造型共享头脸、发型、饰品和画风要求，服装与动作由 person_specs.json 的 full_outfit 字段提供。模板人物、车辆和背景均不提交给模型。价格以账户实际调用记录为准。


如需使用历史 ComfyUI 本地研发路径，在仓库根安装引擎 requirements.txt，然后运行

```sh
COMFYUI_BASE_URL=http://100.75.128.77:8188 python 人车卡通合照/方案A引擎/app/server.py --port 8791
```

浏览器打开 http://127.0.0.1:8791 。固定测试入口为 https://macbook-pro.tail3e86e9.ts.net 。入口通过 Mac 的 Tailscale Funnel 443 转发到本机网页。首次需要在 Tailscale 官方账户开通 Funnel 和 HTTPS，随后在仓库根运行项目 Python 执行 scripts/start-test-site.py；网页已在运行时加 --reuse-app。此启动脚本默认使用固定入口，临时 quick tunnel 可通过 --entry quick 选择。

仅 ComfyUI 路径需要 Mac 与 Windows 生图机同时在线，Funnel 的后台配置会保留，网页进程需单独启动。11 月 18 日曾观察到旧 quick tunnel 域名在公共 DNS 返回 NXDOMAIN，即使 cloudflared 进程仍在运行。该临时入口保留作备用。仅本地 /api/config 成功或 tailscale funnel status 显示开启还不足以验证公网可用，应按公共 DNS 解析到的入口 IP 实测 HTTPS，保持原域名的证书校验与 Host。

若 Mac 开启系统 HTTP 代理，而默认浏览器或 Python 请求失败、直连成功，可将上述固定域名加入当前网络的代理例外。本次已保留既有例外项并仅加入该域名。手机未开启 Tailscale 的公网访问已由用户确认通过。

本次 Mac 客户端由 1.98.9 更新至已下载的 1.104.7 后，固定入口的公网 HTTPS 握手恢复。页面、配置、上传、提交任务及成片回传分别验证，公网结果以实际调用记录为准。

历史本地 GPU 调试记录约 2–5 分钟；正式云端端到端延迟尚无统计门槛。单会话半小时最多 6 次生成，全站队列上限 12；这些配额用于小范围体验。服务端仅监听本机回环地址。

数据保存在忽略提交的 app/results。SQLite 存任务、随机选择、会话归属和提交编号；每个任务目录存远端编号、临时人物图、QA 和成片。刷新页面可继续查询；进程重启会将处理中任务重新排队，并依据已保存的远端编号取回结果。部署只运行一个服务实例。提交响应前断线的极端场景仍可能产生无本地编号的远端任务，批量上线需要供应商侧幂等与任务查询支持。

同浏览器 Cookie 才能读取任务和作品；新建无 Cookie 的请求应返回 404。本地上传裁切 30 分钟后进入清理范围，处理中任务继续保留至处理完毕；作品 24 小时后清理。绘图机收到的人物参考图供本轮调试保留，页面已说明。重新生成会重新抽取和生图；不复用不同动作的人物。

API 为 POST /api/photos、POST /api/tasks、GET /api/tasks/{id}、GET /api/result/{id}.png。tasks 请求需 photo_id、gender 和前端生成的 request_id，同会话重复 request_id 返回同一 task_id。旧版显式选车、局部换头和示例模式已由这次消费者随机流程替换，合成器与头像 CLI 保留。

## 人物服务设置与恢复

启动配置 `HIMA_PERSON_PROVIDER` 默认 comfyui，候选同步服务为 seedream55_person 和 qwen30_person，凭证在服务端注入。当前火山测试入口已开启小范围试用。公开投放前仍需完成模型效果验收及服务商数据处理核验。单实例运行。一张自拍只储存验过的单脸 PNG 裁切，历史 JPG 任务依旧可以读取。新前端读取 /api/config 的 mode 与 consent，展示接收方，将勾选的同意版本随 /api/tasks 提交；旧页面在重新提交时需要刷新。

任务目录的 generation.json 记录选定模型、用途、参考角色与哈希、业务和实发提示词摘要，以及当前状态。遇到 submitting 且找不到持久化回图或远端编号，先核对供应商记录。遇到 submitted 使用原编号取图。ready 可复用人物层进行本地合成。详情见仓库架构文档。默认网页没有自动备用供应商。

## 本机 H4.7 上传试验

根目录执行 `sh scripts/check.sh` 可离线回归。下面是额外的本机试验步骤。不要绑定公开入口，不要在现有测试站端口运行。清理试验文件时保留预算账本。

1. 在引擎目录使用独立 Python 环境，安装 requirements.txt。浏览器无法直接预览 HEIC 时，后端还需要 `python -m pip install -r requirements-heic.txt`。回退路径限 3 MiB、4000 万像素以内，重新勾选同意后才传项目后端。模型收到的头部裁切不含 EXIF。
2. 单独获取 [OpenCV Zoo 中固定版本的 YuNet](https://github.com/opencv/opencv_zoo/tree/f12e12798e8314f7c074a6656816c048dcc95b7a/models/face_detection_yunet) 文件 `face_detection_yunet_2023mar.onnx`，保留原许可。使用实际二进制文件，启动时校验摘要。默认网页不依赖此文件。
3. 开始新一轮付费试验前确认样本、次数、总额度和服务商，配置服务端 ARK_API_KEY 与上文三个额度变量。每次为两张输入加一张输出，单次预占至少 23 分，按实际价格更新。试验独立编号与额度不可挪作其他用途。下列命令只启动本机站，提交任务会计费。

```sh
HIMA_PERSON_PROVIDER=seedream55_person HIMA_PERSON_CHANNEL=web_trial \
  python app/server.py --host 127.0.0.1 --port 18792 --h47-local "$YUNET_ONNX"
```

4. 浏览器访问本机端口。确认授权区标明 H4.7、自拍裁切和去头服装图。逐个选原文件、选择性别、勾选授权、生成和保存。再次测试需从原图重新选择，记录首次失败，不重发状态未知的请求。独立数据库及费用记录位于仓库下 `output/portrait_upload_trials/编号/`，无需复制任何默认网页数据。

本机 H4.7 默认配方为 `h47-paint-v1`。另加 `--h47-recipe h47-paint-32-v1` 可复现只改头身比例的研究对照，需另行授权。两版独立绑定同意版本、任务与提示词摘要。不加以下开关时，网页始终保留原始比例。

### 原版薄涂加本地颈肩校正

只在上述本机启动命令末尾追加 `--h47-fit`，确认授权区显示「H4.7 · 颈肩校正」。仅支持 `h47-paint-v1`。校正版本绑定同意记录与任务，不能用另一版本恢复旧队列。切换试验时使用独立授权编号。

- 同一次模型回图保留原始 `person.png`。先按抽定车景合成 `before.png` 并保存 `before-qa.json`，再用本地处理的 `adjusted.png` 在同车景生成 `poster.png`。网页只交付后者，前图和图层留在私有任务目录。
- 复核 `qa.json` 的 `proportions`，包括校正版本、是否改动、640 与 960 两档的前后估计。检测不可靠、拼接或车身校验失败时，停止出图并核对已留存文件。不要为了本地错误重复提交模型。
- [实验口径与旧版离线流程](../../../Route-A-Lab/README.md)分开维护。双档达标后仍要看原尺寸下颌、颈宽、肩线和成片构图。

### 本机互动成片

在同一条本机试验命令中使用 `--h47-local "$YUNET_ONNX" --h47-fit --h47-studio`。试验前检查中文字体（见 labeling.FONT_CANDIDATES）、原版配方、独立预算和空队列。服务名应含「H4.7 · 颈肩校正 · 人车互动」。新提交仍会调用供应商。仅查看以往回图请用[本地配对工具](../../../Route-A-Lab/README.md#2026-12-20--本地车门交互试验)。

- 只在 V3 校正后的最终合成启用车门定位、接地影、女款视线微调与自适应题签。原始模型回图、校正图和校正前海报仍按上节保存。男款保留原视线。
- 前端沿用现有接口，读取服务端同意版本并原样回传。服务端把 `studio-v1` 绑定到授权和任务，拒绝旧授权、跨版本恢复和仅供研究的车款。关闭 `--h47-studio` 可复现上一种网页流程。
- `qa.json` 中查看 `combination.studio`、`door_contact` 与 `gaze`。眼部不确定时 `applied=false`，不触发模型重试。成片通过车辆检查后仍需人工看人物。网页车池未扩大。

### 邀请制手机试用

面向本轮指定的测试者。保留默认网页与 `--h47-local` 的回环边界。只有显式组合 `--h47-fit --h47-studio --studio-invite` 并使用独立 HTTPS 转发时才提供手机试用。原网页及裸露的本机实验入口均不参与转发。网页只向获邀会话提供照片上传、任务及作品。

1. 在引擎目录使用本机试验的 Python 环境与 YuNet，检查中文字体、HEIC 支持、凭证可用性、当前单价与独立预算。按该轮授权设置 `HIMA_PERSON_PROVIDER=seedream55_person`、`HIMA_PERSON_CHANNEL=web_trial`、`HIMA_WEB_BUDGET_ID`、`HIMA_WEB_UNIT_FEN`、`HIMA_WEB_BUDGET_FEN`。费用单位为分，身份裁切加服装参考共两张输入，另有一张输出。给每次试用选择独立的回环端口。请勿将凭证、私人网址或二维码发到仓库。
2. 用 `python -m generation.mobile_qr --create-hours "$TRIAL_HOURS"` 生成仅本人可读的配置。命令打印路径，将其记为 `INVITE_FILE`。下方命令在两个终端分别执行。Cloudflare 通道按前述手机试用文案传输。更换通道供应方时须更新告知和授权版本。

```sh
python app/server.py --host 127.0.0.1 --port "$PORT" --h47-local "$YUNET_ONNX" --h47-fit --h47-studio --studio-invite "$INVITE_FILE"
cloudflared tunnel --url "http://127.0.0.1:$PORT" --protocol http2 --no-autoupdate
```

3. 检查独立公网根地址、证书和无邀请访问 `/api/config` 被拒，确认请求抵达本次实例。用同一额度环境运行 `python -m generation.mobile_qr --origin "$HTTPS_ORIGIN"`。工具离线生成并反解图片，新地址沿用已有邀请及账本，不能重置额度。不要经在线制码服务中转。临时网址仅在隧道在线期间有效，Mac 需保持联网、唤醒。结束试用前等待进行中的任务结束，关闭本次通道，保留应用的过期数据清理流程。
4. 试用码有生成权限。入口用 URL 片段携带短期邀请码，脚本通过 `POST /api/invite` 兑换浏览器专属 Secure、HttpOnly Cookie 后清空片段。裸地址不授予权限，站内不再返回可转发的公开码。过期关闭新入站与新提交，已登录用户仍可查询未过期的本人成片。公网代理、终端和服务商仍需受信任。
5. `/api/config` 在邀请模式返回试用剩余次数、上限、每次预占分额及截止时间。M3 和 F1 只公开造型名。两次 POST 均须带当前同意版本。换照片需要重新同意。相同提交编号可找回已入队任务。每会话每半小时最多 6 个新任务，实际提交另受全站累计限额控制。画面复核或中断不自动退还预占。遇到超时请先查原单。浏览器刷新只恢复原有进度。
6. 复测用 `PYTHONPATH=tests python -m unittest test_studio_invite` 及根目录 `sh scripts/check.sh`。公网测试只用公开示例与禁用外连的替身服务。真实调用留给获准的测试者。不得把历史人像、试图或私有测试库作为公开演示数据。
