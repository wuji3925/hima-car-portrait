# Windows 卡通调试审阅与修正

2026-11-18，承接 Issue #5 / 草稿 PR #6。已下载飞书 58 版所引用的 PhotoMaker_V2_Windows_review.zip 并检查代码、排障图片及对齐图。包及个人图片保存在本机忽略目录 output/windows_identity_review_1118，不提交 Git。

## 审阅结论

Windows 已确认撤回写实人物作为产品主线。包中的 probe_v2_fixed.png 仍是写实肖像，只能说明修正前处理后已能生成男性面孔，不能作为可爱卡通的候选，也不能凭一张图判定本人辨识度通过。审阅包只有一个修正后生成图，没有两张新卡通成片或每张完整生成指标，尚不足以独立确认 Windows 所称的身份保持通过。

实际脚本存在直接冲突：默认 negative 含 illustration、3d、2d、painting、cartoons、sketch，即使正面输入卡通要求也仍在排斥目标风格。修正包将 prompt 改为显式必传，负面词去掉这些画风限制，提供与 M3 服装动作对应的完整卡通人物实验规格。目标是圆润、可爱、头身比例适度夸张的立体卡通，同时保留本人特征；不以轻滤镜肖像作为交付。

人脸兼容层仍有三处明确差异：

| 部分 | 审阅代码 | 修正 |
| --- | --- | --- |
| SCRFD 网格 | (x+0.5)×stride；两个 anchor 再加不同偏移 | 官方网格从 (0,0) 开始，同格两个 anchor 共用中心 |
| 检测归一化 | 与 ArcFace 共用 127.5 标准差 | SCRFD 使用 128.0；ArcFace 的 127.5 保持 |
| 五点对齐 | estimateAffinePartial2D 的 LMEDS，失败退为整图缩放 | 全部五点的最小二乘相似变换，退化五点明确失败 |

原始解码与修正解码使用相同合成输出，在 stride=8 的首两个零偏移关键点上分别得到 (4,4)/(8,8) 和 (0,0)/(0,0)。修正解决已复现的坐标约定错误。另用独立线性最小二乘解核验五点对齐，并覆盖退化/非数值五点。以上不代表整个自建识别器已与官方权重推理数值等价；其他阈值、后处理和真实样本仍需 Windows 运行验证。

## 代码与复现

- generation/research/face_geometry.py 是无需 ONNX/GPU 的几何实现。
- generation/research/windows_review_patch.py 从审阅 ZIP 生成代码包，不执行 ZIP 内代码，不复制原照或个人成片。
- 补丁将每份原文件和新文件的 SHA-256 写入 manifest，Windows 应用时拒绝覆盖未审阅的新改动，先备份原文件，支持重复应用。只改独立 PhotoMaker 环境，不改 ComfyUI 服务或公开网页。
- 生成入口保留 Windows 已验证的单文件 SDXL 加载方式，增加人物纵向尺寸、每张独立报告、真实提示词和字节显存记录；取消按 120 像素距离合并不同人脸的启发式，要求 NMS 后恰好一张脸。
- 修正包不要求 Windows 获得 GitHub 仓库权限；代码和 M3 风格目标可从飞书附件取得。

在引擎目录运行生成器：

```sh
python -m generation.research.windows_review_patch --review ../../output/windows_identity_review_1118/PhotoMaker_V2_Windows_review.zip --out ../../output/windows_identity_review_1118/cartoon_fix
```

Windows 使用独立环境的 Python 执行包内 apply_windows.py，再执行 run_cartoons.py。具体路径与两张参考照片由协同文档给出。生成器仅准备修正包，本轮 Mac 未在 Windows 应用或执行 PhotoMaker 生图。

## 本轮卡通候选要求

固定 M3 的棒球夹克、阔腿牛仔裤、酒红球鞋、轻交叉腿与松弛站姿。以已确认 M3 人物图作人工评审目标，目标图不作为另一张身份输入。两张授权原照分别直接进入 PhotoMaker 的身份条件，生成两张完整卡通人物；先不扩动作、车色与背景。

本轮起点固定 30 步、CFG 5、start_merge_step 5、种子 123456789、512×896。都是待评实验参数，不代表已通过。图库整体继续 4∶3，纵向尺寸只用于单独人物图层。当前后端只有文字画风控制，包内风格目标仅供人工对照，不能声称已实现图像风格条件。

Windows 返回两张 PNG 与各自 JSON。Mac 再做人物分割、原站位合成和车辆 QA，将原照、已确认风格、人物与人车合照并排评审。卡通审美、本人辨识度和自然人车关系一起验收。若当前基底不能达到风格，应记录候选未通过并调整风格控制/模型/API，不转回写实方向。

## 核验依据

- InsightFace v0.7 SCRFD：https://github.com/deepinsight/insightface/blob/v0.7/python-package/insightface/model_zoo/scrfd.py
- ArcFace 预处理：https://github.com/deepinsight/insightface/blob/master/python-package/insightface/model_zoo/arcface_onnx.py
- 五点对齐：https://github.com/deepinsight/insightface/blob/master/python-package/insightface/utils/face_align.py
