# 方案 A 引擎

> 本页同时包含历史头像引擎与工具说明。当前手机整人路径、证据及启动边界见[运行架构](../../ARCHITECTURE.md)和[手机服务说明](app/README.md)。


把「车辆/车色/服装/场景离线固定，线上 AI 只做个性化头部，程序分层合成」这条主架构
（见 `../全系车辆固定构图_生成与接入方案_V0.2.md`）变成可运行、可验收的代码。

- 设计决策、验收标准与已知缺口：[方案A_落地规范_V1.0.md](./方案A_落地规范_V1.0.md)
- **最新现状（2026-11-16）**：真实跨机链路已跑通（Qwen-Image-Edit-2511 + ComfyUI + Tailscale），车型质检 PASS、差异像素 0；边境与下一步见仓库根 [项目现状.md](../../项目现状.md)。
- 引擎核心只依赖 Pillow + numpy，不改动本仓库既有素材；AI 生图通过可替换的 `generation/` Provider 接入。

## 安装

在仓库根目录：

```sh
python3 -m venv .venv
./.venv/bin/pip install -r 人车卡通合照/方案A引擎/requirements.txt
```

## 常用命令

```sh
E=人车卡通合照/方案A引擎/run_pipeline.py

# 1. 从三套既有索引生成统一真值包（素材变动后必须重跑）
./.venv/bin/python 人车卡通合照/方案A引擎/build_manifest.py

# 2. 三道闸门自检：正常成片 PASS、注入车层故障 REJECT、素材哈希防篡改
./.venv/bin/python $E --self-test

# 3. 全系就绪度体检（不生成图片）
./.venv/bin/python $E --coverage

# 4. 生成一张成片
./.venv/bin/python $E \
  --model stelato-g9 --color 墨岭绿 --look M1 --background 茶卡盐湖

# 5. 换成 AI 生成的透明头部（线上个性化入口）
./.venv/bin/python $E --head /path/to/ai_head.png --look F2 --background 桂林漓江

# 6. 启动移动端 App（无需密钥即可完整体验）
./.venv/bin/python 人车卡通合照/方案A引擎/app/server.py --port 8790
# 打开 http://127.0.0.1:8790/

# 7. 生成子系统契约测试（换 Provider 后必跑）
cd 人车卡通合照/方案A引擎 && ../../.venv/bin/python -m generation.conformance --offline

# 8. ComfyUI 调试通道（那台电脑没开机时用假服务验证协议）
cd 人车卡通合照/方案A引擎
../../.venv/bin/python -m generation.mock_comfy_server --port 8189          # 终端 A
COMFYUI_BASE_URL=http://127.0.0.1:8189 ../../.venv/bin/python -m generation.conformance --offline  # 终端 B
# 真机（Tailscale）：HIMA_HEAD_PROVIDER=comfyui COMFYUI_BASE_URL=http://100.x.y.z:8188 ...app/server.py

# 9. 模型/工作流 profile 与远程链路自检
cd 人车卡通合照/方案A引擎
COMFYUI_BASE_URL=http://100.x.y.z:8188 ../../.venv/bin/python -m generation.check_remote_link
COMFY_PROFILE=qwen_image_edit_2511 COMFYUI_BASE_URL=http://100.x.y.z:8188 \
  ../../.venv/bin/python -m generation.check_comfy_env

# 10. 真机单张：授权照片 -> AI 卡通头（Qwen-Image-Edit-2511）
cd 人车卡通合照/方案A引擎
COMFYUI_BASE_URL=http://100.x.y.z:8188 ../../.venv/bin/python -c "
import sys; sys.path.insert(0,'.')
from generation import orchestrator
a = orchestrator.generate_head(open('/path/to/authorized_photo.jpg','rb').read(),
                               'M1', provider_override='comfyui')
a.image.save('output/ai_head_M1.png')   # 透明头，真人素材仅留本地
"
../../.venv/bin/python $E --model maextro-v800 --color 星耀黑 --look M1 \
  --background 茶卡盐湖 --head "$PWD/output/ai_head_M1.png" --allow-unreviewed \
  --out "$PWD/output/poster_M1"
# 真机可用默认 profile qwen_image_edit_2511；FP8 编码器必须走 CLIPLoader，
# 编辑节点提示词字段是 prompt；style_reference 默认 off（见项目现状.md）
```

> 真机实测要点（8GB 卡）：单张 59–86 秒；`--allow-unreviewed` 仅限本地 POC，星耀黑仍待审；样张不得当正式发布物料。

常用参数：

| 参数 | 默认 | 说明 |
| --- | --- | --- |
| `--model` | `stelato-g9` | 车型 ID，见 `真值包.json` |
| `--color` | `墨岭绿` | 该车型下的车色名 |
| `--look` | `M1` | 穿搭 ID，M1–M5 / F1–F5 |
| `--background` | `茶卡盐湖` | 背景名，共 10 张 |
| `--head` | 无 | AI 生成的透明头部 PNG，省略则用示例头部 |
| `--allow-unreviewed` | 关 | 允许「待审」车色出图，**仅限本地 POC** |
| `--inject-fault` | 关 | 故意改动车层 1 个像素，用于验证 QA 会拒收 |
| `--self-test` | 关 | 正常 + 故障 + 哈希篡改三组自检 |
| `--coverage` | 关 | 输出 22 款车的就绪度清单 |
| `--refresh-manifest` | 关 | 重新生成真值包 |
| `--out` | `方案A引擎/output` | 产物目录 |

## 目录

| 文件 | 作用 |
| --- | --- |
| `真值包.json` | 统一资产清单 + SHA-256 + 坐标 + 发布/QA 规则 |
| `build_manifest.py` | 从 `车型索引.json`、`动作与定位.json`、`背景索引.json` 生成真值包 |
| `compose.py` | 确定性分层合成；车层零重绘，支持 combined / separate 两种人物 schema |
| `qa.py` | 运行时车区域逐像素一致性闸门 |
| `labeling.py` | 显式 AI 角标 + PNG 隐式元数据 |
| `run_pipeline.py` | CLI：合成 → QA → 标识 → 成片与报告 |
| `head_pipeline.py` | 上传照片 → 人脸定位 → GrabCut 抠图 → NPR/AI 卡通化 → 人脸锚点对齐 → 可拼接透明头部 |
| `generation/` | **供应商无关的生成子系统**：10 套穿搭专属提示词规格、可替换 Provider、统一验收与契约测试，见 [生成子系统_系统结构.md](./生成子系统_系统结构.md) |
| `app/` | 可运行的移动端单页 App 与异步任务服务，见 [app/README.md](./app/README.md) |
| `传统卡通化与AI生图_研究与约束方案.md` | 三代卡通化技术对比、AI 五层约束方案与上线形态 |
| `ComfyUI调试通道_搭建与接入指南.md` | 用另一台电脑的 ComfyUI 开源模型做零成本调试：跨机连接、工作流、模型清单、许可风险与调试顺序 |
| `output/` | 成片、QA JSON、自检报告、覆盖度报告（gitignore） |

## 三道闸门

1. **发布准入**：只有 `已通过同框架对照` / `沿用既有车色` 的组合放行，其余默认拒绝。
2. **素材冻结**：所有图层 SHA-256 与真值包一致，素材被替换即拦截。
3. **车区域一致性**：车层合成后拍参考快照，最终成片在「只有车层」的像素上逐像素比对，
   差异 > 0 即拒收；同时限制人物遮挡车的比例不超过 45%。

`--self-test` 会故意改动车层 1 个像素并断言被拒收，避免闸门变成摆设。

> QA PASS 只证明成片里的车与母版一致；母版与实车是否一致，仍由品牌逐款审图决定。

## 常见问题

- **`MissingFitError`**：该车型还没有 V4 站位参数。目前 `动作与定位.json` 只覆盖
  `stelato-g9` / `maextro-s800-grand-design` / `maextro-v800` 三款代表车型。
- **车色未验收**：`status` 带「待审」的组合拒绝出图；本地验证可加 `--allow-unreviewed`。
- **QA 意外 REJECT**：先看 `output/*_qa.json` 的 `reject_reasons` 与
  `feathered_edge_pixels`，不要直接调大 `rgb_tolerance`。
- **中文角标变英文**：字体回退到 PIL 默认字体时会输出 `AI GENERATED`；
  本引擎在 macOS 上优先使用 STHeiti / Hiragino / Songti。

### 面向消费者的云端生图评测

ComfyUI 用于对照实验。正式手机端通过服务端调用已实测的云模型。云模型只处理本人头部；穿搭决定朝向、表情与造型，合成器控制车辆、身体、背景和领口遮挡。共享提示词与逐套规格存放在 generation/look_specs.json。调试发现的问题先回到共享规格修订，再用同一批样本比较不同 API。

在本目录执行以下命令可预览调用数、模型和各穿搭的提示词指纹。照片参数可重复，顺序决定报告里的匿名样本编号。样例路径换成本地授权照片路径。

```sh
python -m generation.evaluate_api --provider dashscope --photo "/path/to/photo.jpg" --look M3 --look M5 --look F3 --repeat 2
```

加上 `--execute` 后才会向指定供应商发送照片并可能产生费用。换供应商时保持照片、顺序、穿搭、重复次数一致。每例仅尝试指定模型一次，失败计入分母。输出在本地 output/api_reviews，含头像、同一 G9 墨岭绿与茶卡盐湖场景的合成图和逐例耗时。每次调用独立，重复生成用于观察波动。

首轮建议覆盖长短发、有无眼镜、不同脸型。先评 M3 的侧脸、M5 的造型墨镜与 F3 的右向目光；扩至十套后再决定可开放的穿搭。每张按本人可辨认程度、发型与配饰、姿态表情、领口发梢、整图分享意愿分别记录通过或问题。自动检查覆盖透明头部和车辆一致性，视觉项由评审回填。对每个供应商和模型版本分别记录可开放穿搭、有效成片数/真实调用数、耗时和账单成本；模型或提示词变更后重跑同组样本。
