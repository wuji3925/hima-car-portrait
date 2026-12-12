# 工程架构入口

当前单实例由手机页面、Python HTTP 服务、SQLite、同进程后台线程、人物生成适配器及确定性合成器组成。架构沿革和候选方案保存在[原架构文档](docs/架构.md)。以本页说明 3d1a236 的运行路径。

```mermaid
flowchart LR
    U[自拍预览与性别选择] --> H[HTTP 接口与会话]
    H --> D[(SQLite 任务与私有裁切图)]
    D --> W[串行后台线程]
    W --> R[统一整人请求与恢复记录]
    R --> C[人物生成服务]
    C --> P[透明整人图层]
    A[冻结的车色、背景与站位] --> S[缩放定位与分层合成]
    P --> S
    S --> Q[车身校验与 AI 标识]
    Q --> O[会话内取图]
```

| 边界 | 执行者与契约 |
|---|---|
| 页面 → 服务 | app/app.js 读取 GET /api/config，显示当前接收方；POST /api/photos 处理单脸裁切；POST /api/tasks 提交 photo_id、gender、consent、request_id。GET /api/tasks/{id} 轮询，GET /api/result/{id}.png 取私有结果。GET /entry-qr.png 输出入口码。 |
| 请求 → 队列 | app/server.py 选择造型和兼容的车景，锁定供应商、模型、素材与提示词版本。SQLite 的 owner + request_key 唯一索引处理重复提交。排队、生成、合成、完成、失败分别回传。启动时将处理中任务排回队列。 |
| 队列 → 云服务 | generation/person_request.py 产生自拍、画风和穿搭请求。person_runner.py 记录实发指纹和回图，HTTP JSON 适配器处理同步响应，ComfyUI 有提交/取回路径。线上试用配置为火山，代码缺省为 ComfyUI。新增供应商先走独立评测，保留同一合成器。 |
| 人物 → 成片 | generation/person.py 按站位等比缩放、脚底对齐。compose.py 依次画背景、落影、车、人物、车型标题、AI 角标。qa.py 比较可见未覆盖车身，labeling.py 写入来源。部分人物参考资产仍参与本地定位，均不应进入单自拍云端报文。 |
| 状态与隐私 | app/results 下的 SQLite、临时参考、generation.json、人物层及海报各自有归属和生命周期。后台运行时清理过期数据；供应商留存、研究输出目录与本机作品 TTL 分开治理。 |

当前一台 Mac 即可运行云模型路线。Windows、Tailscale 私网 GPU 用于研发；公网测试入口通过 Funnel 代理至 Mac 回环服务。业务数据库和磁盘均在单机，公开流量拦截、成本对账、多实例原子领取、托管存储及故障切换尚待工程化。单实例阶段优先补版本、恢复与观测；达到明确负载目标后再考虑拆进程、对象存储和队列服务。

## 2026-12-12 共用边界与路线 A 增量

物理目录「方案A引擎」保留历史命名。路线 A 指在线整人模型，路线 B 指私有 ComfyUI 整人工作流。两者共用上传授权、裁切、造型规格、选车选景、任务、图层验收和成片交付。旧头像拼接、旧 Qwen 肖像加身体工作流仅供研发对照。

| 环节 | 固定接口与限制 |
|---|---|
| 输入 | `make_request` 生成 GenerationRequest，绑定造型 ID、规格版本、身份图、参考角色、画布、用途及提示词版本。网页新任务始终为单自拍 V9 整人。两条路线均不接收车景。 |
| 适配 | `run_person` 同步调用 HTTP JSON 或通过 ASYNC_BACKENDS 提交及取回，按目录单写。记录实际模型、输入与实发指令摘要、耗时、回图来源和结果摘要。服务是否接单不明时禁止自动补发。已有编号可继续查询。B 的现有适配为 Qwen，#8 InstantID 未接入。 |
| 整人输出 | full_person 的回图画布为 1024×1536。白底由适配器分离，统一校验透明背景、占比和边界，裁至主体外框后交付可变尺寸 RGBA PNG person.png。发顶至鞋底、四肢、站姿、头颈自然度仍需看图。两条路线共用 person_override 和固定脚底定位。 |
| A2 中间图 | identity_portrait 仅产出头肩 portrait.png。人工在独立 review.json 四项通过后，第二条命令按同一自拍裁切、模型、造型与版本复核来源。卡通肖像铺白底后独立作为身份参考，重绘整个角色。第二阶段记录父输入、肖像与评审摘要。肖像不作为 head_override，不直接合成。 |
| 交付 | 整人合成后必须经 qa.verify，再用 labeling.save_person_poster 写成片和来源。像素检查仅证明未被遮挡的锁定车身与母版一致。人物五项独立评审，生成完成不自动判定人物验收通过。 |
| 范围 | person_api_config.json 的 evaluation 决定 CLI 候选，web_trial 决定可配置的网页云服务。HIMA_PERSON_CHANNEL 缺省 web_trial，保留 HIMA_PERSON_PROVIDER 的原有选择。consumer 名单为空，显式设置时启动拒绝，含默认私有绘图机。试用站仍可产生费用，此开关不提供访问鉴权或全站预算。 |

实验入口和费用边界见[云端实验](docs/云端人物模型选型与接入.md)。命令行每批独占目录，重复批次拒绝执行。研究文件在仓库忽略的 output 目录，不受网页 TTL 管理。来源指纹用于发现错配，不能替代签名、审签权限和数据清理。
