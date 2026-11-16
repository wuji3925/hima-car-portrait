# 方案 A 落地规范 V1.0

日期：2026-11-14 · 分支 `feat/plan-a-engine` · 画布 1252 × 939（4:3）

## 0. 这份文档解决什么

仓库里 `全系车辆固定构图_生成与接入方案_V0.2.md` 已经确定了正确的主架构：**车辆、车色、服装、姿势、场景离线固定，线上 AI 只做个性化头部，最后程序分层合成**。本目录不重写该方案，而是把它从「设计决策」变成「可运行、可验收的代码」：

- 把散落在 3 套索引里的资产收敛成一份带 SHA-256 的**统一真值包**；
- 实现**确定性分层合成**，车层不进入任何生成式处理；
- 增加**每次出图的车型一致性 QA 闸门**，并用故障注入证明它不是摆设；
- 补上《人工智能生成合成内容标识办法》要求的**显式 + 隐式双标识**；
- 把「全系还差多少」变成可导出的**覆盖度清单**。

### 必须说清的一句话

> **QA PASS 只证明「成片里的车与已验收母版逐像素一致」，不证明「母版与实车一致」。**

母版本身是 AI 辅助绘制 + 人工审图的产物。车型是否画对，仍要靠 `车型索引.json` 里逐款的 `status` 和品牌审图。这就是为什么引擎默认拒绝 132 个「待审」组合——**一致性闸门和准确性验收是两道独立的关，不能互相替代**。

## 1. 现状盘点（由真值包自动统计）

| 项目 | 数量 | 说明 |
| --- | --- | --- |
| 车型 | 22 | 含年款/外观版本 |
| 车型×车色组合 | 139 | |
| 已验收组合 | **7** | `已通过同框架对照` 3 + `沿用既有车色` 4 |
| 待审组合 | **132** | `同母版换色待审` 108 / `新制待审` 18 / `V800 重制待审` 6 |
| 穿搭与站位 | 10 | 9 套 `combined` 分层 + M3 一套 `separate` |
| 旅行背景 | 10 | 含亮度、饱和度、落影强度参数 |
| 落影素材 | 30 | 10 穿搭 × 3 代表车型 |
| 试装图层 | 30 | **登记但禁止作为生产输入**（见 §4） |
| 索引坐标冲突 | 0 | 车型库 `draw_xywh` 与 V4 `车辆矩形` 完全一致 |

## 2. 三道闸门

| 闸门 | 判定 | 失败处理 |
| --- | --- | --- |
| ① 发布准入 | `status` 命中白名单 `已通过同框架对照` / `沿用既有车色`，**默认拒绝**其余所有状态 | 抛错；本地 POC 可加 `--allow-unreviewed`，线上禁用 |
| ② 素材冻结 | 车辆母版、身体、头部、背景、落影的 SHA-256 必须与真值包一致 | `AssetTamperedError`，不出图 |
| ③ 车区域一致性 | 车层合成后拍参考快照；在「车不透明像素 ∩ 无任何后续图层痕迹」区域内逐像素比对 RGB | 任一像素差 > 0 即 `REJECT`，成片不得交付 |

闸门 ③ 的锁定区定义经过实测校正：人物发丝/边缘的抗锯齿会产生 `alpha = 1..7` 的羽化像素，与底图混合后带来 1–6 个色阶变化。这些像素**不是车被改动**，因此 `covered = overlay >= 1`，锁定区严格限定为「只有车层」的像素。颜色容差始终保持 `0`，没有放宽。

同时约束 `max_overlay_ratio = 0.45`：人物/版式遮挡车的比例超过 45% 也拒收，避免用「把车挡住」来伪造通过。

### 自检证据

```
--self-test
  clean                     PASS     mismatched_pixels = 0
  fault_injected            REJECT   mismatched_pixels = 1   （故意改动车层 1 个像素）
  asset_tamper_detected     true     （伪造哈希被拦下）
  locked_pixels             373,439 / car_visible 442,205
  overlay_ratio             15.55%
  feathered_edge_pixels     2,748
```

多组合实测：`M1 + 享界 G9 墨岭绿 + 茶卡盐湖`、`M3 + 同车`（separate schema）、`M2 + 尊界 S800 典藏大观 旭日曜金 + 茶卡盐湖` 均为 PASS。

## 3. 真值包 schema

`真值包.json` 由 `build_manifest.py` 从三套既有索引生成，不手改：

```
schema_version / engine / generated_at / canvas
sources                 三套源索引路径
rules.release_gate      验收状态白名单
rules.car_lock          alpha_threshold=200, rgb_tolerance=0,
                        min_locked_pixels=20000, max_overlay_ratio=0.45,
                        forbidden_inputs
rules.labeling          显式/隐式标识约定
statistics              数量统计
vehicles[id].variants[color]
    layer{base,path,sha256,bytes} / source_box / draw_xywh / person_xy
    status / accepted
looks[id]
    分层模式 / 身体 / 示例头部 / 人物母图 / 身体原图框
    示例头部原图框 / 领口接合线 / 适配[model]{车辆矩形,人物矩形|身体矩形+示例头部矩形}
backgrounds[name]        file / brightness / saturation / shadowStrength / placement
auxiliary.落影           30 个装饰层
auxiliary.试装图层_禁止生产使用   30 个对照层
```

素材以 `{base, path}` 记录，`resolve()` 还原绝对路径；哈希是运行时校验的凭据。**任何素材改动都必须重新生成真值包，否则会被闸门 ② 拦下**——这是故意的。

## 4. 合成契约

图层顺序（全部确定性操作，无扩散采样）：

```
背景（亮度/饱和度调校）
  → 落影（按 shadowStrength 调 alpha）
  → 车层：母版按 source_box 裁切 → 等比缩放 → alpha 合成
       ★ 此处拍参考快照 ref_rgb，并记录 car_alpha
  → 人物层：唯一允许 AIGC 的区域
  → 版式层：车型名 / 车色 / 活动文案（后期叠加，不由模型生成文字）
  → AI 显式角标
  → 保存：写入 PNG tEXt 隐式元数据
```

**车层唯一的变换是裁切与 LANCZOS 等比缩放**，对所有用户、所有组合一致；不做 inpaint、不做图生图、不做全图生成式润色。随机种子不参与一致性保证。

人物层兼容两种 schema：

- `combined`（9 套）：`人物母图` 836×1516 坐标系，头部按 `示例头部原图框` 放入，`领口接合线` 以下裁掉头部像素，身体后画使衣领盖住颈部，整体缩放到 `人物矩形`。
- `separate`（仅 M3）：`透明身体` 与 `示例头部` 各有独立画布矩形，分别缩放贴入，身体后画。

AI 个性化头部通过 `--head` 传入透明 PNG；引擎按示例头部框等比缩放、底部对齐、水平居中后替换。头部的生产仍依赖百炼/火山接口的真实账号与样张验收，本引擎只定义接入位置和输出规格。

### 明确禁止

- 使用 `旅行背景库/试装图层/*.webp` 作为生产输入。它已经把车和人预合成进整层，无法单独校验车层，也不支持换头。
- 使用 `首轮可切换样张` 的 1254×1254 方图坐标与 4:3 索引混用。仓库目前存在两套坐标系，本引擎统一用 1252×939；方图原型需单独迁移。
- 把「试装对照页 / 背景试装页」的预览效果当作生产输出。

## 5. AI 内容双标识

| 类型 | 实现 |
| --- | --- |
| 显式 | 成图右下角常驻 `AI 生成 · 创意海报` 深色圆角角标 |
| 隐式 | PNG tEXt：`AIGC=1`、`AIGC_Label`、`AIGC_Producer`、`AIGC_ContentID`、`AIGC_GeneratedAt`、`AIGC_Pipeline`、`AIGC_TemplateVersion`、`AIGC_Combination`、`AIGC_Disclaimer`、`AIGC_QA_Verdict`、`AIGC_VehicleSHA256` |

`AIGC_Disclaimer` 固定写明「创意视觉，非实车实拍；车型来自已验收官方母版，不代表真实车辆配置或体验」。发布到小红书时还需在发布页勾选「笔记含 AI 合成内容」，自动文案不得写成第一人称真实用车体验。

## 6. 待完成（按优先级）

1. **132 个待审车色完成品牌审图**，通过后更新 `车型索引.json` 的 `status` 并重建真值包。这是「全系」能否成立的前提。
2. **为其余 19 款车补 V4 站位参数**：目前 `动作与定位.json` 的 `适配` 只覆盖 `stelato-g9` / `maextro-s800-grand-design` / `maextro-v800`。缺站位的车型引擎会明确抛 `MissingFitError`，不会悄悄外推坐标。
3. **接入真实 AI 头部服务**：`专属爱车V1/服务联调.py` 目前只在配置 `DASHSCOPE_API_KEY` / `DASHSCOPE_WORKSPACE_ID` 后可用；需按 V0.2 的样张方案验证「像本人、发型、眼镜、长发前后遮挡」，并把输出接到 `--head`。
4. **任务状态机与幂等**：V0.1/V0.2 已设计完整（任务 ID、状态、失败恢复、切后台返回、扣费只在成功后），后端尚未实现；小红书小组件侧需异步查询而非长连接。
5. **统一坐标系**：方图 1254×1254 原型与 4:3 1252×939 资产库择一收敛。
6. **平台准入**：小组件主体、AppID、请求域名、发布器能力、真机保存与发布回流，仍需按平台文档核实。
7. **性能与成本**：双审 + 生成 + QA 的 P50/P95、并发与配额、按合格作品计的成本，均需实测后才能写进上线门槛。

## 7. 复现

```sh
python3 -m venv .venv && ./.venv/bin/pip install -r 人车卡通合照/方案A引擎/requirements.txt
./.venv/bin/python 人车卡通合照/方案A引擎/build_manifest.py      # 生成/刷新真值包
./.venv/bin/python 人车卡通合照/方案A引擎/run_pipeline.py --self-test
./.venv/bin/python 人车卡通合照/方案A引擎/run_pipeline.py --coverage
```

产物写入 `方案A引擎/output/`（已 gitignore）：成片 PNG、逐张 QA JSON、自检报告、覆盖度报告。
