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

## 2026-11-19 两张实机结果回收与同框验收

已实际下载 Windows 飞书 65 版回传的 M3_cartoon_results_1118.zip，并校验 ZIP SHA-256 一致。两张 PNG 与各自 JSON 均取回；报告中的输入哈希与前轮保留原照按同一上传编码重建的哈希一致，脚本哈希与已审补丁 after 值一致。两张均按现有合成器放入固定 G9 墨岭绿、茶卡盐湖、M3 站位，原照、已确认 M3 人物、生成候选与同框试装已并排检查。

| 样张 | Windows 报告耗时 | 源图/脚本哈希 | 可见车身像素差异 | 卡通风格 | M3 动作 | 本人辨识度 |
| --- | --- | --- | --- | --- | --- | --- |
| A | 224.3 秒 | 一致 | 0，QA PASS | 未通过 | 未通过 | 保留部分特征，尚未验收 |
| B | 247.4 秒 | 一致 | 0，QA PASS | 未通过 | 未通过 | 保留部分特征，尚未验收 |

两张仍为偏写实人物/手办质感，未达到目标的大头、圆润、五官概括与可爱感。人物前倾、双腿基本直立，缺少目标的松弛交叉腿关系；头发和鞋子还贴近画幅边界，部分造型有裁切。B 发色偏棕红，夹克增加了装饰。不能据此采用 Windows 回填的“身份与规格通过”作为项目最终验收结论，尤其不能只凭两张人物不同就判定像本人已通过。

本轮证明当前 RealVisXL 基底、PhotoMaker V2 和这一组文字条件未复现已确认原型，不证明所有 PhotoMaker/SDXL 组合均不能实现。下一轮需在固定卡通目标下引入明确的卡通基底或风格条件，控制目标头身比例与动作，并精简提示词后核对实际 CLIP token 数。Windows 报告有 79 token 超过 77 的告警，原始日志未随包提供，作为待核查项。不同后端仍使用同样的原始自拍和目标，不将这一失败候选当作下一轮唯一身份来源。

Windows 另回填首次加载进程 exit 139，释放 ComfyUI 的 GPU 占用后重试成功，完成后恢复原服务。Mac 未取得崩溃日志，不能确认显存竞争是唯一根因。这个过程表明队列为空不足以保证独立 GPU 进程之间资源已释放；现有运行器仅做队列检查，尚未实现跨后端互斥与资源交接。此问题与卡通审美分别记录，不能用停止/重启服务作为已完成生产调度的证明。

原始结果、完整指标、人物分割、两张合照和同框评审图位于本机忽略目录 output/photomaker_cartoon_run_1118，未提交 Git。运行代码无变化，本轮只补充实机验收记录，未重复运行离线回归，也未更新公开测试站。
