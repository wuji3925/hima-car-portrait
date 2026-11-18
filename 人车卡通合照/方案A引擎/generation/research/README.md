# 身份模型研发入口

本目录是离线实验入口，不是公开网页生图路由。自拍、生成结果与评审记录放在引擎 `output/` 内，不提交 Git。

产品评审以已确认的可爱立体卡通原型为准，卡通审美、本人辨识度和自然人车关系须同时通过。--style neutral 只用于必要的工程排障，不作为卡通生成的必经前置，也不据此把最终目标改成轻卡通或写实肖像。

## PhotoMaker 首轮对照

Windows 先在独立环境准备 TencentARC/PhotoMaker 官方代码，并记录提交号和 `pip freeze`。沿用官方所需 Torch、Diffusers、Transformers、Accelerate、PEFT、InsightFace/ONNX Runtime 依赖，具体兼容组合由 Windows 实测回填，现有 ComfyUI 的虚拟环境不变。

基础权重使用本地完整 Diffusers SDXL 模型快照。V2 适配器用官方 `TencentARC/PhotoMaker-V2/photomaker-v2.bin`；V1 用对应官方 V1 权重，运行时显式传版本，不能混用。V2 的人脸识别模型另记模型包名、来源、权重许可和文件哈希。默认 InsightFace 权重仅作本轮本地研究，不接公开服务。

在引擎目录运行，参数值替换成 Windows 实际路径。`face-root/models/face-model/` 下必须已有本地 ONNX 权重；脚本不主动下载。

```powershell
python generation/research/photomaker_probe.py --version v2 --base D:/identity-models/sdxl-snapshot --adapter D:/identity-models/photomaker-v2.bin --photo D:/identity-tests/P1.jpg --gender man --out output/identity_photomaker/P1_v2 --face-root D:/identity-models/insightface --face-model buffalo_l --steps 30 --merge-step 5 --size 768
```

这只是参数示例，buffalo_l 不能被理解为已商用授权。脚本在同一张照片检测到多张脸或没检测到人脸时中止，不自动挑模板人像。初轮先用自拍原图，不用已经重画过的卡通脸提取 ID。需要按实际人员分别指定 man/woman，不从照片猜性别。

8GB 显卡先用单张、CPU offload、VAE slicing/tiling、768 方图。若 OOM，回填错误并尝试 512；这两种分辨率都尚未在本项目 PhotoMaker 上验证。不要在 ComfyUI 正在出图时并行占用同一张卡，GPU 空闲由 Mac 协调。

每次保存 portrait.png 与 report.json，包含代码版本、依赖版本、权重和输入哈希、提示词、种子、合并时机、耗时及峰值显存。先固定同一提示词、种子和分辨率，分别测试多张授权自拍；再固定同一人测试不同朝向。`--style neutral` 可测基础人脸，`--style cartoon` 测软立体卡通；不能只挑好看的样张或凭生成成功判定身份通过。

V1 与 V2 首轮均使用不带风格 LoRA 的同一基底，减少变量；基础身份验证后才加风格与姿势控制。V1 也经独立环境运行，上层包可能仍会导入 InsightFace 库，但脚本不会为 V1 提取人脸识别 embedding。

来源与许可核对见仓库 `docs/身份保持方案评估.md`。Windows 实测和样张审查待回填。

## 当前 Qwen 改进对照

`generation.identity_person.generate` 实现“自拍裁切 → 单图卡通肖像 → 去头身体参考生成整人”。每个 GPU 阶段持久化远端编号，图片下载后才前进到下一阶段。恢复时复用原任务；不同照片、动作或规格版本不能复用同一目录。输出仍交给既有分割与确定性合成器。

该模块当前为候选研发实现。身份人工评审状态保持 pending，不自动将车辆零差异、成功回图或保留眼镜等同于人脸保真合格。

在引擎目录、已有 ComfyUI 可用的环境执行候选流程：

```sh
COMFYUI_BASE_URL=http://100.75.128.77:8188 python -m generation.identity_person --photo output/private-selfie.jpg --look M1 --out output/identity-candidate/P1_M1
```

每个输出目录只用于同一照片、动作与规格。当前此候选流程尚未切换网页入口。

## Windows 审阅包的卡通修正

Windows 回传包已由 Mac 实际下载审阅，发现默认负面词排斥卡通、SCRFD 网格和检测归一化常量存在差异。使用 windows_review_patch.py 从该包生成带原文件哈希校验和备份的离线修正包；face_geometry.py 提供已数值回归的网格与五点对齐。模型侧真实效果仍待 Windows 执行。完整证据与限制见仓库 docs/Windows卡通审阅与修正.md。
