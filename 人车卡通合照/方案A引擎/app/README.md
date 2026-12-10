# 随机合照手机测试版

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

同浏览器 Cookie 才能读取任务和作品；新建无 Cookie 的请求应返回 404。原始照片 30 分钟后清理，处理中任务继续保留至处理完毕；作品 24 小时后清理。绘图机收到的人物参考图供本轮调试保留，页面已说明。重新生成会重新抽取和生图；不复用不同动作的人物。

API 为 POST /api/photos、POST /api/tasks、GET /api/tasks/{id}、GET /api/result/{id}.png。tasks 请求需 photo_id、gender 和前端生成的 request_id，同会话重复 request_id 返回同一 task_id。旧版显式选车、局部换头和示例模式已由这次消费者随机流程替换，合成器与头像 CLI 保留。

## 人物服务设置与恢复

启动配置 `HIMA_PERSON_PROVIDER` 默认 comfyui，候选同步服务为 seedream55_person 和 qwen30_person，凭证在服务端注入。当前火山测试入口已开启小范围试用。公开投放前仍需完成模型效果验收及服务商数据处理核验。单实例运行。一张自拍只储存验过的单脸 PNG 裁切，历史 JPG 任务依旧可以读取。新前端读取 /api/config 的 mode 与 consent，展示接收方，将勾选的同意版本随 /api/tasks 提交；旧页面在重新提交时需要刷新。

任务目录的 generation.json 记录选定模型、用途、参考角色与哈希、业务和实发提示词摘要，以及当前状态。遇到 submitting 且找不到持久化回图或远端编号，先核对供应商记录。遇到 submitted 使用原编号取图。ready 可复用人物层进行本地合成。详情见仓库架构文档。默认网页没有自动备用供应商。
