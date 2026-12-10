# 交接：ComfyUI 端接力任务卡

> 历史 Windows 交接记录。当前 H5 使用火山方舟；InstantID 独立实验进度归 [GitHub #7](https://github.com/wuji3925/hima-car-portrait/issues/7)。


> 这份文档是给**另一台装有 ComfyUI 的电脑上的 WorkBuddy** 看的。
> 它没有本会话上下文，请把它当作唯一任务说明。读完再动手，不要重新设计架构。

日期：2026-11-15 · 分支：`feat/plan-a-engine` · 提交基线：`a02d4bb`

**协同面板（跨端唯一事实来源）**：[Tailscale × ComfyUI 跨端链路打通 · 协同任务板](https://wcnmi1hwg5td.feishu.cn/docx/HI6pdt11boeKp8xlDMtcFOZknLc)
→ 见文末「卡通头生成线接入」一节，那里是给 Windows 端逐条可执行的清单与回填模板。本文与面板冲突时以面板的实测回填为准。

---

## 1. 项目一句话

「鸿蒙智行 · 专属爱车人车合照」：用户上传照片 → 生成保留本人特征的卡通头部 → 与**固定不变的车型母版**、穿搭、旅行背景分层合成 → 车型逐像素 QA → 保存/分享。
最终要上小红书小组件，现在处在**用本地开源模型调试生成效果**的阶段。

## 2. 本机（第一台电脑）已经完成什么

| 已完成 | 位置 |
| --- | --- |
| 22 款车型 / 139 车色 / 10 套穿搭 / 10 张背景的资产库与索引 | 仓库既有目录 |
| 方案 A 确定性合成引擎（车层零重绘 + QA 闸门 + AI 双标识） | `人车卡通合照/方案A引擎/` |
| 上传照片 → 抠图 → 人脸锚点对齐 → 拼接的管线 | `head_pipeline.py` |
| 供应商无关生成子系统：10 套穿搭专属提示词规格、可替换 Provider、统一验收、契约测试 | `generation/` |
| 可运行的移动端 App（默认走云端链，会自动降级本地 NPR） | `app/server.py` |
| **ComfyUI Provider（已写好、已用离线假服务验证协议）** | `generation/providers/comfy.py` |
| API 格式骨架工作流 + node_map 说明 + 离线假服务 | `generation/workflows/`、`mock_comfy_server.py` |

**已验证**：5 个 Provider 的离线契约测试中 `npr` / `mock` / `comfyui` 均 PASS，
输出拼接后车型 QA 0 差异像素；App 切 `HIMA_HEAD_PROVIDER=comfyui` 指向假服务时端到端出图成功。
**未验证**：真实 ComfyUI、真实开源模型、AI 头部的美术效果与「像不像本人」。

## 3. 你（ComfyUI 端）的唯一目标

> **让 `providers.comfyui` 在真实 ComfyUI 上跑通，产出可评审的卡通头部样张，
> 并把「API 工作流 + node_map + 环境报告 + 样张结论」回传到本分支。**

不要在另一台电脑上重做合成引擎、车型库、QA 或前端。不要改架构。

## 4. 开始之前：把工作区准备好

仓库是**私有**的，素材库约 2.9 GB。若只是为了调 ComfyUI，用稀疏克隆只拉必要目录：

```sh
git clone --filter=blob:none --no-checkout --branch feat/plan-a-engine \
  https://github.com/wuji3925/hima-car-portrait.git
cd hima-car-portrait
git sparse-checkout init --cone
git sparse-checkout set \
  "人车卡通合照/方案A引擎" \
  "人车卡通合照/车模穿搭与站位_V4" \
  "人车卡通合照/旅行背景库" \
  "人车卡通合照/卡通车型库_4比3_全色版/享界 G9"
git checkout
```

- 若该机器未登录 GitHub：先 `gh auth login`（或配置 git credential）；
  也可让 WorkBuddy 连接 GitHub 连接器后用自然语言拉取。
- 需要 Python 3.10+：`python3 -m venv .venv && ./.venv/bin/pip install -r 人车卡通合照/方案A引擎/requirements.txt`
- **不要**把 ComfyUI 的模型权重、工作流里的本地绝对路径、任何密钥提交进仓库。

## 5. 按这个顺序做

### 步骤 1 · 环境自检

用户将用 **Tailscale** 远程调用本机，所以按指南 §12 绑定地址：
`tailscale up` 之后再启动 ComfyUI（顺序反了会绑定失败）：

```sh
python main.py --listen 127.0.0.1,$(tailscale ip -4) --port 8188 --disable-auto-launch
```

不要裸 `--listen`（会绑到所有接口）、不要用 `tailscale funnel`、不要加 `--enable-cors-header`。
本机自测可只用 `127.0.0.1`；第一台电脑会用 `check_remote_link.py` 验证远程链路。然后：

```sh
cd 人车卡通合照/方案A引擎
COMFYUI_BASE_URL=http://127.0.0.1:8188 \
  ../../.venv/bin/python -m generation.check_comfy_env
```

会生成 `output/comfy_env_report.json`，告诉你：服务版本与 GPU、骨架工作流节点是否齐全、
`CheckpointLoaderSimple` 可用模型列表、`node_map` 指向的节点是否存在。
**先按报告把缺的节点/模型补齐**，不要跳过。

### 步骤 2 · 装模型并搭工作流（首选已定：Qwen-Image-Edit-2511）

模型选型见 `generation/model_profiles.json` 与指南 §11。**首选 Qwen-Image-Edit-2511**：
Apache-2.0 可商用、原生中文指令、最多 3 张参考图、2511 版改进角色一致性，
还能把正面自拍转成与模板一致的侧转朝向。按 §11 安装三个权重文件 + 4-step Lightning LoRA，
从 ComfyUI 官方 **Workflow → Browse Templates → Qwen-Image-Edit** 起手。

> **调试机实测环境（已确认，别再猜）：** RTX 4060 Ti **8GB**，ComfyUI Desktop **0.45.3**，tailnet `100.75.128.77`，共享模型目录 `D:/Comfy-Desktop/ComfyUI-Shared/models/`（models 复数）。
> 8GB 低于 12GB 下限，只能走 **Q4_K_M GGUF + 4-step Lightning LoRA + `--lowvram`**，约 90–180s/张。
> 这批只用于出评审样张，**不要**在本机做 10 套 × 多人的批量回归（批量留给云端 API）。
> 另：该机现有 `qwen3vl_8b_int8_convrot` 编码器与 `qwen_image_2.1_vae_bf16` **不能复用**——编码器必须与扩散模型同族，混用会在 KSampler 报 `normalized_shape` 不匹配；必须换成 qwen2.5-vl-7b-fp8 + qwen_image_vae。
> 该机现有 `qwen_image_2.1` 是 txt2img 基座且为 Qwen Research License（非商用），**不要**拿它跑人像；它继续服务纯车景裂变素材那条线。

**不要**把 InstantID / PuLID / FLUX.1 Kontext 当上线方案：
InsightFace antelopev2 与 FLUX dev 都是非商用许可，品牌投放有硬伤（仅可作低显存链路验证）。
注意别混淆 Qwen-Image-2.1（Qwen Research License，非商用）。

`head_img2img_api.json` 只是 img2img 协议骨架，用于验证链路；正式工作流请用 Qwen 模板
**Export (API)** 存成 `generation/workflows/qwen_image_edit_api.json`，
把 `config.json → providers.comfyui.active_profile` 切到 `qwen_image_edit_2511`
（或临时用 `COMFY_PROFILE=qwen_image_edit_2511`），并替换 `injections` 里的占位节点 ID。
指令编辑模型**不注入 denoise**，且会改变几何——输出必须过 `validator` 与本地人脸锚点对齐，
建议同时保留一组「只改纹理」的低改动对照样张，用来分离画风问题与几何问题。

在界面里用一张固定测试图跑通，确认「像本人、画风统一、朝向接近模板」。

### 步骤 3 · 导出 API 工作流并填 node_map

ComfyUI 菜单 **File / Graph → Export (API)**（不是普通 Export）。
存成 `generation/workflows/comfyui_head_api.json`，然后更新
`generation/config.json → providers.comfyui`：

```jsonc
"workflow": "workflows/comfyui_head_api.json",
"node_map": {
  "load_image": "<LoadImage 节点 ID>",
  "positive":   "<正向提示词节点 ID>",
  "negative":   "<负向提示词节点 ID>",
  "sampler":    "<KSampler 节点 ID>",
  "save":       "<SaveImage 节点 ID>",
  "output_node":"<取图节点 ID>"
}
```

找 ID 的技巧：在控件里填 `ZZPROMPTZZ`，导出后搜它。
`alpha_mode` 保持 `local`（本地管透明与几何）；只有工作流内确实加了 BiRefNet 输出 RGBA 时才改 `comfy`。

### 步骤 4 · 跑真实契约测试

```sh
cd 人车卡通合照/方案A引擎
COMFYUI_BASE_URL=http://127.0.0.1:8188 \
  ../../.venv/bin/python -m generation.conformance --offline
```

期望 `comfyui` 为 **PASS**，且 `correct_provider: true`（不能是静默降级到 npr）。
同时确认 `vehicle_qa_pass: true`、`mismatched_pixels: 0`。

### 步骤 5 · 十套穿搭样张回归

用一组**有授权的成人正面照**（覆盖短发/长发/眼镜/不同角度），对 10 套穿搭各出 1–2 张：

```sh
HIMA_HEAD_PROVIDER=comfyui COMFYUI_BASE_URL=http://127.0.0.1:8188 \
  ../../.venv/bin/python 人车卡通合照/方案A引擎/app/server.py --port 8790
```

在 App 选「AI 生图」，逐套生成并保存成片到 `output/样张/`（该目录已被 gitignore）。
重点看 M3（`separate` schema）与 M5（墨镜）两套，以及领口接合、头部朝向、
`target_head_size` 是否匹配。记录：像不像本人、发型/眼镜是否保留、画风与 3D 身体是否统一、
每张耗时 P50/P95。

### 步骤 6 · 回传

提交并推送到**同一个分支**，不要开新分支、不要合并 main：

```sh
git add 人车卡通合照/方案A引擎/generation/workflows/comfyui_head_api.json \
        人车卡通合照/方案A引擎/generation/config.json \
        人车卡通合照/方案A引擎/generation/HANDOFF_结果.md
git commit -m "comfy: real workflow, node_map and sample review from ComfyUI host"
git push origin feat/plan-a-engine
```

`HANDOFF_结果.md` 请写清：环境报告摘要、实际用的模型与版本、node_map 变更、
十套样张结论、失败与降级记录、**许可核对结论**、以及本机需要复核的事项。
样张图片体积大，可用 `git lfs` 或只留在本地并在文档里写路径，不要直接塞进仓库。

## 6. 验收标准（做到这些才算接力完成）

- [ ] `check_comfy_env` 报告无缺失节点/模型
- [ ] API 工作流在真实 ComfyUI 上能出图
- [ ] `active_profile` 切到 `qwen_image_edit_2511`，`injections` 占位节点 ID 已按 Export (API) 替换，
      该 profile 下 `check_comfy_env` 无问题
- [ ] `generation.conformance --offline` 中 `comfyui` PASS 且 `correct_provider: true`
- [ ] 至少 10 套穿搭各 1 张成片，车型 QA 均 PASS（0 差异像素）
- [ ] `config.json` 的 `injections` / `node_map` 与导出工作流一致
- [ ] 结果文档写明模型与 LoRA 的许可核对结论
- [ ] 结果文档与工作流已推送到 `feat/plan-a-engine`

## 7. 禁止事项

- **不要**把车辆交给任何生成模型重画；车层始终来自已验收母版。
- **不要**改 `chain` 的默认顺序（上线仍以云端为主）；调试用 `HIMA_HEAD_PROVIDER=comfyui` 临时切。
- **不要**改 `look_specs.json` 的 `reviewed` 状态（由美术/品牌签字，不由调试端决定）。
- **不要**提交人脸原图、密钥、模型权重或含本地绝对路径的工作流。
- **不要**把 `mock` / `synthetic` 结果当作真实模型效果写进结论。
- ComfyUI 原生 API 无鉴权，不要把 8188 暴露到公网；不要裸 `--listen`、
  不要用 `tailscale funnel`、不要加 `--enable-cors-header`、不要做路由器端口转发。
- **不要**把 Qwen-Image-2.1（非商用）误装成 Qwen-Image-Edit-2511（Apache-2.0）。

## 8. 本机（第一台电脑）拿到结果后怎么接

```sh
git pull origin feat/plan-a-engine
# 用 SSH 隧道或局域网指向那台真机
ssh -L 8188:127.0.0.1:8188 user@comfy-host
COMFYUI_BASE_URL=http://127.0.0.1:8188 \
  ./.venv/bin/python 人车卡通合照/方案A引擎/generation/conformance.py --offline
```

确认 `comfyui` PASS 后，再由本机决定：继续调提示词、冻结 `reviewed`，或切回云端 API 做投放准备。

## 9. 背景资料（按需阅读）

| 文档 | 内容 |
| --- | --- |
| `人车卡通合照/方案A引擎/ComfyUI调试通道_搭建与接入指南.md` | 跨机连接、模型清单、参数、常见坑、许可风险 |
| `人车卡通合照/方案A引擎/生成子系统_系统结构.md` | Provider 契约、规格、降级链、契约测试 |
| `人车卡通合照/方案A引擎/传统卡通化与AI生图_研究与约束方案.md` | 传统卡通化与 AI 生图的差别、AI 五层约束 |
| `人车卡通合照/方案A引擎/方案A_落地规范_V1.0.md` | 车层零重绘与 QA 闸门 |
| `README.md` | 全仓目录与协同约定 |
