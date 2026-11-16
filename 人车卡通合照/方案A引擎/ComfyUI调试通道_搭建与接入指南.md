# ComfyUI 调试通道 · 搭建与接入指南

日期：2026-11-15 · 适配 `generation/` 生成子系统 V1.0

## 0. 结论

**能，而且建议就先用它调试。** ComfyUI 免费、模型可换、能看中间结果、不烧 API 额度，
正好用来把「10 套穿搭提示词 + 头部拼接」调到可用，再切云端 API 做正式投放。

已经落地的接法：**ComfyUI 是第五个 Provider，不是第二套系统**。业务层、合成层、QA 闸门、
降级链、契约测试全部不用改；只需在那台电脑上把服务跑起来、把工作流节点 ID 填进 `config.json`。

```
用户照片 ──► 本项目的确定性几何管线（人脸定位 / 抠图 / 锚点对齐）
                    │ 带 alpha 的头部 + 该套穿搭专属提示词
                    ▼
              ComfyUIProvider ──HTTP──► 另一台电脑的 ComfyUI
                    │ 只改纹理的 RGB 图
                    ▼
             本地套回 alpha ──► HeadAsset ──► 合成 ──► 车型逐像素 QA
```

## 1. 一个关键的工程取舍

**不要让扩散模型负责输出透明通道和几何。**

扩散模型的 VAE 是像素重建，没有原生 alpha 概念；社区常用「绿幕/纯色背景 + 后抠」，
边缘经常带色晕，且模型会顺手改脸型、发际线和朝向——这恰恰是拼接最容易翻车的地方
（前面用「底部对齐」切掉下巴的教训）。

所以本项目的 `comfyui` Provider 默认 `alpha_mode: local`：

| 谁负责 | 内容 |
| --- | --- |
| 本地确定性管线 | 人脸定位、宽裕扩框、GrabCut 抠图、羽化、**人脸锚点对齐** |
| ComfyUI | 只把头部纹理转成卡通/3D 公仔画风，`denoise 0.45–0.55` 保持几何 |
| 本地再接管 | 把 alpha 套回风格化结果 → 归一到该套 `target_head_size` → 统一验收 |

好处：几何零漂移、四角必然透明（validator 的「假透明」检查必过）、
换任何模型都不影响拼接坐标。想要模型自己处理发丝时，再切 `alpha_mode: comfy`
并在工作流里加 BiRefNet 去背景节点。

## 2. 另一台电脑要做的五件事

### ① 启动可被访问的 ComfyUI

```sh
python main.py --listen 0.0.0.0 --port 8188
```

验证：`curl -s http://127.0.0.1:8188/system_stats`（本机跑通后再测局域网 IP）。

> **安全**：ComfyUI 原生 API **没有鉴权**。`--listen 0.0.0.0` 只应在可信局域网使用，
> 不要映射到公网、不要开路由器端口转发。跨公网请用 SSH 隧道或 Tailscale。

### ② 装模型与节点（调试最小集）

| 类别 | 可选 | 说明 |
| --- | --- | --- |
| 基座 | SDXL / SD1.5 / FLUX.1-dev / Qwen-Image-Edit | 骨架模板默认 `v1-5-pruned-emaonly.safetensors`，需改成你机器上实际有的 ckpt |
| 身份保持 | InstantID（SDXL）、PuLID（SDXL/FLUX）、IP-Adapter FaceID | 靠参考图 embedding 保住脸型与五官 |
| 画风 | 手办 / Q版 / 3D 卡通 LoRA | 决定「精致 3D 卡通公仔」质感 |
| 结构约束 | ControlNet（Depth / Canny / OpenPose） | 可选，进一步压住几何漂移 |
| 去背景（仅 `alpha_mode: comfy`） | 官方 BiRefNet 节点（MIT 权重） | 输出 RGBA PNG |

**许可必须自己核**：FLUX.1-dev 权重为非商用许可；InstantID / IP-Adapter FaceID 依赖的
InsightFace 系多为研究用途；Civitai 上的 LoRA 授权各异。调试无妨，
但**商用投放前要逐个确认模型、LoRA 与附属库的许可证**。「开源」不等于「可商用」。

### ③ 在界面里把工作流跑通

先用 `generation/workflows/head_img2img_api.json` 理解结构，或直接在 ComfyUI 里搭：

```
LoadImage(本地裁好的头部) → VAEEncode → KSampler(denoise≈0.5) → VAEDecode → SaveImage
CLIPTextEncode(正向=项目注入) ─────────┘
```

确认能出一张「几何不变、画风改变」的图，再加入 InstantID / LoRA 等节点。

### ④ 导出 API 格式并填 node_map

ComfyUI 菜单 **File / Graph → Export (API)**（不是普通 Export），得到节点 ID 为 key 的 JSON。
把可读名映射到实际 ID，写进 `generation/config.json → providers.comfyui.node_map`：

```json
"node_map": {
  "load_image": "1",     // LoadImage，Provider 注入上传文件名
  "positive": "6",       // CLIPTextEncode，Provider 注入该套穿搭提示词
  "negative": "7",       // CLIPTextEncode，注入 negative_prompt
  "sampler": "3",        // KSampler，注入 seed 与 denoise
  "save": "8",           // SaveImage，注入 filename_prefix
  "output_node": "8"     // 从哪个节点取输出图
}
```

找 ID 的技巧：在控件里填独特字符串（如 `ZZPROMPTZZ`），导出后搜它。
把自定义工作流存成 `generation/workflows/<你的名字>_api.json`，改 `providers.comfyui.workflow` 指过去。

### ⑤ 让两台机器连通

| 场景 | 做法 | 本机 `COMFYUI_BASE_URL` |
| --- | --- | --- |
| 同一 Wi-Fi / 局域网 | ComfyUI `--listen 0.0.0.0`，查那台机器的内网 IP | `http://192.168.x.x:8188` |
| 不在同一网络，有 SSH | `ssh -L 8188:127.0.0.1:8188 user@那台机器` | `http://127.0.0.1:8188` |
| 异地长期 | Tailscale / ZeroTier 组虚拟局域网 | `http://<tailscale-ip>:8188` |

推荐 **SSH 隧道**：不暴露端口、不用改防火墙、ComfyUI 仍只听 localhost。

## 3. 本机怎么切到 ComfyUI 调试

```sh
cd /Users/wujiyjz/WorkBuddy/2026-11-14-22-35-12/hima-car-portrait

# 方式一：只切生成主通道（不改 chain 配置）
HIMA_HEAD_PROVIDER=comfyui \
COMFYUI_BASE_URL=http://127.0.0.1:8188 \
./.venv/bin/python 人车卡通合照/方案A引擎/app/server.py --port 8790
```

在 App 里选「AI 生图」即走 ComfyUI；若它不可达，降级链会自动落到本地 NPR，不会白屏。
`GET /api/config` 的 `generation.providers` 会显示 `comfyui.available`，可先确认连通。

若想让 ComfyUI 常驻默认链，把 `generation/config.json` 的 `chain` 改成
`[{"provider":"comfyui","max_attempts":1}, ...]` 即可；**上线时改回云端顺序**。

## 4. 不联网也能先验证协议

那台电脑没开机时，用仓库自带的假服务（实现 `/system_stats`、`/upload/image`、
`/prompt`、`/history/{id}`、`/view`）跑完整链路：

```sh
cd 人车卡通合照/方案A引擎
../../.venv/bin/python -m generation.mock_comfy_server --port 8189

# 另开一个终端
cd 人车卡通合照/方案A引擎
COMFYUI_BASE_URL=http://127.0.0.1:8189 \
../../.venv/bin/python -m generation.conformance --offline
```

实测结果（已跑通）：

```
SKIP   dashscope    离线模式跳过云端 Provider
SKIP   volcengine   离线模式跳过云端 Provider
PASS   npr          输出可拼接 / 车型 QA PASS / 0 差异像素
PASS   mock         输出可拼接 / 车型 QA PASS / 0 差异像素
PASS   comfyui      输出可拼接 / 车型 QA PASS / 0 差异像素
```

这一步验证的是**协议与架构**，不是美术效果：假服务把上传图原样返回，
但已经覆盖了 multipart 上传、API 工作流注入、队列轮询、取图、套 alpha、
锚点对齐、统一验收与车型 QA 的完整路径。

## 5. 建议的调试顺序

1. **连通**：`/system_stats` 返回 GPU 与版本；`/object_info` 确认节点齐全。
2. **骨架**：用固定照片在 ComfyUI 界面跑通最小 img2img，确认低 denoise 时几何基本不变。
3. **协议**：假服务 + 契约测试通过（本项目已完成）。
4. **真机单张**：`HIMA_HEAD_PROVIDER=comfyui` 指向真机，走一次 App 生成，
   看结果页的 `provider / prompt_hash / degraded / 车型 QA`。
5. **加模型**：接 InstantID/PuLID + 卡通 LoRA，固定 seed 与同一张照片做 A/B，
   比较「像不像本人、发型/眼镜是否保留、画风是否与 3D 身体统一」。
6. **十套回归**：每套穿搭各出 2 张，重点看领口接合、头部朝向与 `target_head_size` 是否匹配；
   M3 是 `separate` schema、M5 有墨镜，优先验这两个。
7. **再谈上线**：把 `provider` 换回云端时重跑契约测试；两套结果的拼接与 QA 行为应完全一致。

## 6. 参数与常见坑

| 项 | 建议 | 原因 |
| --- | --- | --- |
| `denoise` | 0.45–0.55 | 再高会改脸型与发际线，再低画风出不来 |
| `seed` | 默认 `-1`（每次随机） | **ComfyUI 按节点缓存**，graph 不变会返回上一张旧图，表现为「换穿搭没反应」 |
| 输出格式 | PNG | JPG 没有 alpha；`alpha_mode=comfy` 时尤其关键 |
| 输出尺寸 | 与输入 crop 一致或接近 | 模型按 8/32 像素网格取整；`alpha_mode=local` 会自动 resize 回 crop 尺寸 |
| `filename_prefix` | 带 `look_id + attempt` | 避免多任务覆盖同一文件 |
| 400 `node_errors` | 检查 `node_map` 与 `object_info` | 多半是节点 ID 写错或模型名不存在 |
| 连接超时 | 先看 `available` 探测 | `/system_stats` 探测缓存 20 秒，重启服务后等一下 |

## 7. 与云端 API 的取舍

| | ComfyUI（本地/局域网 GPU） | 云端 API（百炼 / 火山） |
| --- | --- | --- |
| 单次成本 | 电费，按张 0 | 0.10–0.30 元/张量级 |
| 延迟 | 取决于显卡，需实测 P50/P95 | 数秒～数十秒，受配额与排队影响 |
| 模型自由度 | 任意开源权重 / LoRA / 节点 | 受平台模型列表限制 |
| 可调试性 | 高，可看中间结果、可换节点 | 低，只能通过提示词与参考图调 |
| 运维 | 要自己管显卡、驱动、依赖、显存 | 托管 |
| 并发 | 单机队列，需自己限流 | 平台配额 |
| 许可风险 | **需自己核每个权重与附属库** | 平台条款，相对清晰 |
| 适合阶段 | **调试、样张评审、效果探索** | 正式投放、弹性扩容 |

## 8. 已落地文件

| 路径 | 作用 |
| --- | --- |
| `generation/providers/comfy.py` | ComfyUI Provider，实现统一 `HeadGenerator` 端口 |
| `generation/workflows/head_img2img_api.json` | 只用核心节点的 API 格式骨架工作流 |
| `generation/workflows/README.md` | 导出格式、node_map、模型升级与两种 alpha 模式 |
| `generation/mock_comfy_server.py` | 离线假服务，五个端点 |
| `generation/config.json → providers.comfyui` | 连接、工作流、节点映射、denoise、超时配置 |
| `generation/conformance.py` | 契约测试已覆盖 comfyui |

## 9. 边界

- 骨架工作流只是 **SD1.5 img2img 协议骨架**，不含身份保持与画风 LoRA，
  直接用它看不到理想卡通效果；它验证的是链路，不是美术质量。
- 本文的 API 端点、节点名与启动参数依据 ComfyUI 官方文档与社区资料；
  具体自定义节点（InstantID / PuLID / BiRefNet）的 `class_type` 与输入名随版本变化，
  以你机器上的 `object_info` 为准。
- **没有在真实 ComfyUI 上实测过**：本机只有假服务验证。换真机后必须重跑契约测试
  并用真实授权照片做样张评审，才能判断「像不像本人」。
- 车型 QA PASS 仍只证明「成片里的车与母版一致」，不证明母版与实车一致。

## 10. 跨设备接力：另一台电脑上的 WorkBuddy

那台电脑的 WorkBuddy **没有本会话上下文**，所以不要指望「继续刚才的任务」，
要给它一份自包含交接包。仓库里已经准备好两份文件：

| 文件 | 用途 |
| --- | --- |
| 仓库根 `HANDOFF_ComfyUI端.md` | 完整交接卡：本机已完成什么、目标、稀疏克隆、六步操作、验收清单、禁止事项、回传方式 |
| `generation/handoff_prompt.md` | **可直接复制粘贴**给另一台 WorkBuddy 的提示词 |
| `generation/check_comfy_env.py` | 接力第一步的环境自检，输出 `output/comfy_env_report.json` |

操作顺序：

1. 本机确保 `feat/plan-a-engine` 已推送（当前 `a02d4bb` 之后再加交接包提交）。
2. 那台电脑稀疏克隆（只拉必要目录，避开 2.9 GB 全量素材），用 WorkBuddy 打开该目录作为工作区。
3. 把 `handoff_prompt.md` 的内容整段粘进对话框，让它自己读交接卡并按步骤执行。
4. 它完成后会把真实 API 工作流、`node_map` 变更与结果文档推回**同一分支**。
5. 本机 `git pull`，用 SSH 隧道指向真机重跑 `check_comfy_env` 与契约测试，再决定冻结规格或切回云端。

关键约束写在交接卡里：不重做架构、不改 `chain` 默认顺序、不改 `look_specs` 的 `reviewed`、
不提交人脸原图/密钥/模型权重、不要把 8188 暴露公网、不要把 mock 结果写成真实模型效果。

> 已在离线假服务上把「自检 → 工作流注入 → 契约测试」整条接力流程预演通过：
> `check_comfy_env` PASS、`npr/mock/comfyui` 三个 Provider 均 PASS 且 `correct_provider=true`。
> 这验证的是流程可交接，不代表真机模型效果。

## 11. 装哪个模型：明确首选 Qwen-Image-Edit-2511

**结论：首选 `Qwen-Image-Edit-2511`（Apache-2.0）。** 结构化台账见
`generation/model_profiles.json`，那里记录了三档方案的许可、显存、文件清单与风险。

### 为什么是它（而不是常见的 SDXL + InstantID）

| 判断维度 | Qwen-Image-Edit-2511 | SDXL + InstantID / PuLID / FLUX Kontext |
| --- | --- | --- |
| 商用许可 | **Apache-2.0，权重与代码可商用** | InstantID/PuLID 依赖的 **InsightFace antelopev2 仅限非商用研究**；FLUX.1 dev/Kontext 是 Non-Commercial License，商用要向 BFL 买授权 |
| 提示词语言 | 原生中英文，我们 `look_specs.json` 的中文三段式可直接注入 | Kontext 官方仅英文；SDXL 需翻译并重新调 |
| 参考图 | 最多 3 张，正好「用户照片 + 该套示例头部」 | InstantID 单张身份图；IP-Adapter 多图但会带风格泄漏 |
| 身份一致性 | 2511 版专门改进角色一致性、减少图像漂移 | InstantID 相似度高但会锁参考图姿态 |
| 朝向问题 | **指令式编辑能把正面自拍转成与模板一致的约 35° 侧转** | img2img 低 denoise 改不动朝向，高 denoise 又丢身份 |
| ComfyUI 支持 | 原生模板（v0.3.51+），无需一堆自定义节点 | 需 InstantID / IPAdapter / insightface 等自定义节点 |

> ⚠️ 别混淆：**Qwen-Image-2.1 是另一个模型，采用 Qwen Research License，仅限研究评估、非商用**。
> 要 Apache-2.0 就认准 `Qwen-Image-Edit-2511`（或 2509）。

### 安装清单

| 文件 | 放置目录 | 说明 |
| --- | --- | --- |
| `qwen_image_edit_fp8_e4m3fn.safetensors` | `models/diffusion_models/` | 或 unsloth 的 `Qwen-Image-Edit-2511-GGUF` Q4_K_M |
| `qwen_2.5_vl_7b_fp8_scaled.safetensors` | `models/text_encoders/` | 约 9.4 GB，另需系统内存装得下 |
| `qwen_image_vae.safetensors` | `models/vae/` | 约 250 MB |
| 4-step Lightning LoRA | `models/loras/` | 16 GB 卡强烈建议，否则 40 steps + CFG 会爆显存/极慢 |
| `ComfyUI-GGUF`（若用 GGUF） | `custom_nodes/` | `git clone https://github.com/city96/ComfyUI-GGUF` |

显存分档：**8 GB → 低于下限，只能 Q4_K_M + `--lowvram` + Lightning LoRA，约 90–180 s/张，
仅够样张评审**；12 GB → Q4_0 GGUF（≈11.9 GB，下限）；**16 GB → Q4_K_M（≈13.2 GB，甜点，配 Lightning LoRA 约 27 s/张）**；
24 GB → FP8（≈20.5 GB）或 Q8_0；40 GB+ → BF16。系统内存建议 ≥32 GB。
ComfyUI 里走 **Workflow → Browse Templates → Qwen-Image-Edit** 起手。

> 已确认的调试机：RTX 4060 Ti **8 GB** + ComfyUI Desktop 0.45.3，共享模型目录
> `D:/Comfy-Desktop/ComfyUI-Shared/models/`。该机原有 `qwen3vl_8b_int8_convrot` 与
> `qwen_image_2.1_vae_bf16` **不能复用**（编码器须与扩散模型同族）；原有 `qwen_image_2.1`
> 是 txt2img 基座 + Qwen Research License，只服务纯车景素材线，不进人像线。

### 接入本项目（配置驱动，不改代码）

`generation/config.json → providers.comfyui` 已有 `active_profile` 与两个 profile：

```sh
# 当前默认：img2img 协议骨架（验证链路用）
"active_profile": "img2img_skeleton"

# 切到 Qwen：改成 qwen_image_edit_2511；也可临时用环境变量
COMFY_PROFILE=qwen_image_edit_2511 ...
```

切换前完成三件事：

1. 在 ComfyUI 里把官方 Qwen-Image-Edit 模板跑通，**Export (API)** 存成
   `generation/workflows/qwen_image_edit_api.json`；
2. 把 `profiles.qwen_image_edit_2511.injections` 里的 4 个 `REPLACE_*_ID`
   换成实际节点 ID（身份图 LoadImage / 风格图 LoadImage / 指令文本节点 / seed 节点）；
3. `COMFY_PROFILE=qwen_image_edit_2511 COMFYUI_BASE_URL=<地址> python -m generation.check_comfy_env`
   应无问题，再跑契约测试。

`injections` 是通用机制：任意工作流按配置注入 `uploaded_identity` / `uploaded_style` /
`prompt` / `negative_prompt` / `seed` / `denoise` / `filename_prefix`，
**换模型不用改 Provider 代码**。指令编辑模型**不注入 denoise**（profile 里设为 `null`）。

### 与方案 A 架构的适配要点

- `alpha_mode` 保持 `local`：透明与几何仍由本地管线负责，模型只输出 RGB；
- 指令编辑**会改变几何**，所以输出必须过 `validator`，并由本地人脸锚点对齐兜底；
  建议同时保留一组「只改纹理、不改朝向」的低改动对照样张，用它分离「画风问题」与「几何问题」；
- 中文三段式提示词（`look_specs.json`）直接作为指令注入，不必翻译；
- 十套穿搭的示例头部作为第二参考图，由 `uploaded_style` 注入。

### 许可与合规清单

上线前逐个核对：基座模型、编辑模型、LoRA、身份保持适配器、人脸检测/特征提取权重。
InsightFace 代码是 MIT，但 `buffalo_l` / `antelopev2` 预训练权重仅限非商用研究，可单独申请授权；
社区 LoRA 授权各异。即便模型许可干净，使用真人肖像仍需本人授权，
发布需按《标识办法》加显式角标与隐式元数据。

## 12. 用 Tailscale 远程调用

### 启动顺序（重要）

**先连 Tailscale，再启动 ComfyUI**，否则绑定 Tailscale IP 会失败：

```sh
# 那台电脑
tailscale up
tailscale ip -4                       # 记下 100.x.y.z
python main.py --listen 127.0.0.1,100.x.y.z --port 8188 --disable-auto-launch
```

`--listen` **不带值**等于绑到 `0.0.0.0,::`（所有接口），本机之前文档里的裸 `--listen 0.0.0.0`
应改成上面这种「只听本机 + Tailscale 地址」的写法。检查监听：

```sh
lsof -nP -iTCP:8188 -sTCP:LISTEN     # macOS
ss -tlnp | grep 8188                 # Linux
netstat -ano | findstr :8188         # Windows
```

本机设置：

```sh
export COMFYUI_BASE_URL=http://100.x.y.z:8188
export HIMA_HEAD_PROVIDER=comfyui
./.venv/bin/python 人车卡通合照/方案A引擎/app/server.py --port 8790
```

`GET /api/config` 里 `generation.providers[comfyui].available` 应为 `true`。

### 安全边界

| 必须做 | 原因 |
| --- | --- |
| 只绑 `127.0.0.1,<TailscaleIP>` | ComfyUI 原生 API **无鉴权**，绑 0.0.0.0 会把 GPU 与历史记录暴露给整个局域网 |
| 不用 `tailscale funnel` | 它把服务发布到公网，且没有登录保护 |
| 不做路由器端口转发 | 同上 |
| 不加 `--enable-cors-header` | 会让任意网站驱动你的 ComfyUI；本项目是 Python 后端直接调用，不需要 CORS |
| 可选 Caddy + basicauth 或 `tailscale serve --bg 8188` | 同一 tailnet 内其他设备也能访问 8188；多一层保护。用 serve 时 URL 变为 HTTPS，注意 Host/Origin 检查 |

### 链路自检

```sh
cd 人车卡通合照/方案A引擎
COMFYUI_BASE_URL=http://100.x.y.z:8188 \
  ../../.venv/bin/python -m generation.check_remote_link
```

输出 `output/remote_link_report.json`：地址是否在 `100.64/10` 网段、`/system_stats` 的 RTT 中位数、
上传测试图的耗时与吞吐、取回耗时，并给出超时与 DERP 中继提示。

- RTT > 250 ms 通常说明走了 DERP 中继，用 `tailscale ping <host>` / `tailscale status` 检查直连；
- `config.json` 已把 `timeout_seconds` 提到 600、`poll_interval_seconds` 设为 0.8，
  给远程生成留余量；真实生成耗时仍需另测 P50/P95；
- 头部 crop 图通常几百 KB，Tailscale 带宽足够；若上传 >5 s，先把输入压到 1024 px 内；
- 常见故障：`available()` 探测缓存 20 秒，刚启动服务时等一下再试；
  400 多半是 `injections` 节点 ID 与导出工作流不一致。
