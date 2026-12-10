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
