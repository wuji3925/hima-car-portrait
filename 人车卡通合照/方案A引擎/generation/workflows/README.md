# ComfyUI 工作流模板说明

`head_img2img_api.json` 是**协议骨架**，不是最终美术工作流。它只用 ComfyUI 核心节点，
任何一台装了 ComfyUI + 一个 checkpoint 的机器都能跑，用来验证「上传 → 排队 → 取图 → 拼接」链路。

## 1. 必须用 Export (API) 格式

ComfyUI 界面导出的普通工作流带布局信息，API 不认。
在 ComfyUI 里：**File / Graph → Export (API)**（不同版本菜单位置略有差异），
得到的是「节点 ID 为 key」的 JSON：

```json
"3": { "class_type": "KSampler", "inputs": { "seed": 1, "model": ["2", 0], ... } }
```

`["2", 0]` 表示节点 2 的第 0 个输出。UI 里的可读标题不会保留，
所以要**单独维护一张 node_map**（见 `config.json`），把可读名映射到实际节点 ID。

找节点 ID 的实用办法：在某个控件里填一个独特字符串（例如 `ZZPROMPTZZ`），
导出 API 后在 JSON 里搜它，命中的那个 key 就是正向提示词节点。

## 2. 最小骨架的节点

| ID | class_type | Provider 会改哪个字段 |
| --- | --- | --- |
| 1 | `LoadImage` | `image` ← 上传后的文件名 |
| 2 | `CheckpointLoaderSimple` | `ckpt_name` 需改成你机器里实际有的模型 |
| 3 | `KSampler` | `seed`（每次随机，避开 ComfyUI 缓存）、`denoise` |
| 5 | `VAEEncode` | 把输入图编码为 latent，保证输出几何与输入对应 |
| 6 | `CLIPTextEncode` | `text` ← 该套穿搭的三段式提示词 |
| 7 | `CLIPTextEncode` | `text` ← `negative_prompt` |
| 8 | `SaveImage` | `filename_prefix` ← 带 look_id 与 attempt |

> **务必每次换 seed**。ComfyUI 按节点缓存，graph 完全不变时会直接返回上一张旧图，
> 表现成「换了穿搭但结果没变」，这是调试期最常见的假 bug。

## 3. 从骨架升级到正式工作流

骨架只是 img2img + 提示词，画风与身份保持都有限。按需要加入你自己的节点，
再更新 `config.json → providers.comfyui.node_map`：

| 目标 | 常见做法 | 注意 |
| --- | --- | --- |
| 身份保持 | InstantID（SDXL）/ PuLID（FLUX、SDXL）/ IP-Adapter FaceID | InsightFace 相关权重多为**非商用许可**，上线前必须核 |
| 卡通 / 3D 公仔画风 | 手办 / Q 版 / 3D 风格 LoRA | 逐个核对模型页的商用授权，勿默认「开源 = 可商用」 |
| 结构约束 | ControlNet（Depth / Canny / OpenPose） | 进一步压住几何漂移 |
| 透明输出 | ComfyUI 原生 BiRefNet 去背景节点（MIT 权重） | 若启用，把 `alpha_mode` 改为 `comfy` |
| 双参考图 | 再加一个 `LoadImage` 接风格参考 | 在 `node_map` 加 `style_image` 指向其节点 ID |

推荐组合（调试起手）：
`SDXL 基座 + InstantID + 卡通 LoRA + denoise 0.45–0.55`，
或 `Qwen-Image-Edit / FLUX Kontext 的多参考图编辑工作流`（语义一致性更好）。

## 4. 两种 alpha 模式

| `alpha_mode` | 谁产出透明通道 | 适用 |
| --- | --- | --- |
| `local`（默认、推荐起步） | 本地 GrabCut + 羽化 | ComfyUI 只改纹理，几何与 alpha 完全确定性；validator 的四角检查必然通过 |
| `comfy` | 工作流内 BiRefNet / RMBG 输出 RGBA PNG | 想要模型自己处理发丝边缘时；必须确认 SaveImage 输出的是带 alpha 的 PNG 而非 JPG |

`local` 模式下 Provider 会把 ComfyUI 输出 resize 回本地 crop 尺寸再套 alpha，
所以即使模型输出被 8/32 像素网格取整，也不会破坏拼接坐标。

## 5. 跑通自检

```sh
# 1) 服务是否可达
curl -s http://<那台机器的IP>:8188/system_stats | python3 -m json.tool

# 2) 节点与模型是否齐全（检查缺节点/缺模型）
curl -s http://<IP>:8188/object_info | python3 -m json.tool | head

# 3) 用固定图在 ComfyUI 界面先跑一次，确认工作流本身能出图
# 4) Export (API)，把节点 ID 填进 node_map
# 5) 用离线假服务先验证协议（不需要那台电脑开机）
../../.venv/bin/python -m generation.mock_comfy_server --port 8189
COMFYUI_BASE_URL=http://127.0.0.1:8189 ../../.venv/bin/python -m generation.conformance --offline

# 6) 再指向真机
HIMA_HEAD_PROVIDER=comfyui COMFYUI_BASE_URL=http://<IP>:8188 \
  ../../.venv/bin/python 人车卡通合照/方案A引擎/app/server.py
```

## 6. 首选模型 Qwen-Image-Edit-2511 的配方

模型选型与许可见 `generation/model_profiles.json` 与指南 §11。
**这个模型是「指令编辑」而不是 img2img**：没有 `VAEEncode + denoise` 那一套，
所以不要套用 `head_img2img_api.json` 的节点结构，也不要给 KSampler 注入 `denoise`。

从 ComfyUI 官方 **Workflow → Browse Templates → Qwen-Image-Edit** 起手，
跑通后 **Export (API)** 存成 `workflows/qwen_image_edit_api.json`，
再把 `config.json → profiles.qwen_image_edit_2511.injections` 的占位节点 ID 换成实际 ID：

```jsonc
"injections": [
  { "node_id": "<身份图 LoadImage 的 ID>", "field": "image", "source": "uploaded_identity" },
  { "node_id": "<风格图 LoadImage 的 ID>", "field": "image", "source": "uploaded_style", "optional": true },
  { "node_id": "<指令文本节点的 ID>",      "field": "text",  "source": "prompt" },
  { "node_id": "<seed 节点的 ID>",         "field": "seed",  "source": "seed", "optional": true }
]
```

`source` 允许值：`uploaded_identity` / `uploaded_style` / `prompt` / `negative_prompt` /
`seed` / `denoise` / `filename_prefix`。Provider 会把这些值写进导出工作流的对应节点，
**换模型只改这段配置，不改 Python 代码**。

切换：

```sh
# 永久：改 config.json 的 active_profile 一行
# 临时：
COMFY_PROFILE=qwen_image_edit_2511 COMFYUI_BASE_URL=<地址> \
  ../../.venv/bin/python -m generation.check_comfy_env
```

注意：指令编辑会改变几何，输出仍要过 `validator`，透明与锚点对齐仍由本地管线负责
（`alpha_mode: local`）。建议同时留一组「只改纹理、低改动」的对照样张。
