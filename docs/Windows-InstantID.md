# Windows InstantID 整人实验

[任务 #7](https://github.com/wuji3925/hima-car-portrait/issues/7) 负责真机进展和脱敏结果，代码与复现步骤归本分支。#5 跟踪产品问题，#6 留存云端与 PhotoMaker 对照。旧版根目录交接中的头像、十套拼接和推送旧分支命令属于上一轮实验。飞书跨机任务板可引用 #7，进展统一回填 GitHub。

## 首轮要回答的问题

两位成人在同一 M3 站姿、同一颗种子、同一服装和画风下，能否各自被认出？自拍只用于提取身份。输入另一张固定的单人全身构图参考，只从脸部提取位置和朝向关键点。身体动作由 M3 提示词约束，InstantID 的五点控制不提供全身骨架。采样器一次绘制头发、脸、衣服、手和鞋，然后抠出整人，用既有站位合成固定墨岭绿享界 G9 和茶卡盐湖。

## Windows 安装与验机

在项目根目录执行。准备能独立启动 GPU 的研究版 ComfyUI 副本及其专用 Python 环境，核对实际路径。历史环境为 RTX 4060 Ti 8GB，先 batch=1 串行；独立实例运行前确认 GPU 上没有在途任务。以下路径为示例。准备 Git、支持该 Python 的 MSVC C++ Build Tools（InsightFace 0.7.3 可能需要本机编译）。先在研究副本的 models/checkpoints 准备一份完整 SDXL base checkpoint，如 sd_xl_base_1.0.safetensors。记录实际文件名和 SHA256。安装脚本复用哈希一致的模型，拒绝覆盖同名异版文件；模型下载及 Python 依赖均需在 Windows 联网执行。

~~~powershell
$root = 'D:\ComfyUI-lab\ComfyUI'
$py = 'D:\ComfyUI-lab\venv\Scripts\python.exe'
& $py scripts/install_instantid.py $root
# 上一步成功后启动。便携版使用研究副本配套的 python_embeded\python.exe。
Push-Location $root
& $py main.py --listen 127.0.0.1 --port 8191 --lowvram
Pop-Location
~~~

脚本固定插件提交 72495e8，在同一解释器安装 CPU 人脸分析依赖，校验 CUDA 可用，从 InstantX 仓库下载适配器和专用 ControlNet，从插件作者列出的镜像下载 antelopev2 五个 ONNX 文件，并打印解析出的仓库版本、文件与 SHA256。在第二个 PowerShell 窗口核对节点和模型注册。

~~~powershell
$env:COMFYUI_BASE_URL = 'http://127.0.0.1:8191'
$i = Invoke-RestMethod "$env:COMFYUI_BASE_URL/object_info"
$i.ApplyInstantIDAdvanced.input.required
$i.InstantIDModelLoader.input.required
$i.ControlNetLoader.input.required
$i.CheckpointLoaderSimple.input.required
~~~

Windows 先在回环地址出首图。Mac 联调时用项目既有私网路径，将研究实例绑定回环和 Windows 自己的 Tailscale 地址，端口 8191；Mac 将 COMFYUI_BASE_URL 指向该私网端口。旧服务 8188 的健康检查仅代表旧实例。启动失败先按层记录插件导入堆栈、缺失模型、无人脸或显存不足。出现显存不足时先释放空闲模型，仍失败则缩小画幅，按新画幅重跑整组对照。

## 可复现的对照

运行端先安装引擎 requirements.txt。以下在引擎目录、已激活引擎 Python 环境的 PowerShell 执行。A/B 为两张授权、单脸清晰的成人男性照片，对应 M3 首轮。layout 为同一张授权的单人全身站姿参考，与竖幅比例接近，头在预期位置且脸清晰可检测。仅传入关键点条件，不把模板脸送入身份编码器。若用大头照当 layout，头部占幅会把结果带向半身或特写。

~~~powershell
Set-Location '人车卡通合照/方案A引擎'
$ckpt = 'sd_xl_base_1.0.safetensors'
python -m generation.instantid_probe --checkpoint $ckpt --execute
python -m generation.instantid_probe --checkpoint $ckpt --photo A.png --pose layout.png --execute
python -m generation.instantid_probe --checkpoint $ckpt --photo B.png --pose layout.png --execute
~~~

去掉 --execute 可离线输出 API 图。第一张是无身份组件的 SDXL 基线；A/B 同提示词、seed 3181、704×1024、24 步、CFG 4.5、身份权重 0.8、关键点强度 0.65。两张身份结果若过于写实或模板化，只改 --weight（先试 0.55），保持 layout 和采样条件一致。无组件基线同时移除了关键点约束，用于看整体变化；要定位身份适配器权重的影响，保留同一照片及 layout，再用 --weight 0 对照，ControlNet 仍在图中。

每次执行记录目录在仓库根 output/instantid/，包括 API 图、远端任务编号、原始整人图、透明人物、车身 QA 和通过后的海报。断线后使用同一服务地址和下列命令继续原任务；提交阶段若服务响应丢失，请先按图中独立上传名及提交时刻核对服务历史。

~~~powershell
python -m generation.instantid_probe --resume '上次打印的运行目录'
~~~

## 审图、扩样与回填

| 环节 | 谁执行 | 通过依据 |
| --- | --- | --- |
| 安装与首图 | Windows | 记录 Python、Torch、ComfyUI、插件 SHA、模型哈希、开启的 ONNX provider、分辨率和耗时；真实身份图成功返回 |
| 固定 M3 对照 | 评审者 | 打乱 A/B 输出，与两张原照配对；两张都能认出，逐张说明脸型、眉眼、发型、眼镜及年龄感。首轮两人仅作筛选，不外推通过率 |
| 全身与海报 | 产品与美术 | 与已确认卡通原型同框看，放大检查五官错位、头颈、手脚、交叠腿，缩回手机海报看辨识度。检查透明边缘及车身 QA 的差异像素为 0 |
| 复验 | Mac 与 Windows | 首轮通过后再换种子、补不同角度与女性动作；若脸通过而动作持续失败，下一轮单列全身姿势控制。记录独立/共享显存、失败类别与次数 |

Issue #7 每轮追加一条：日期、分支提交、主机环境、模型摘要、样本代号、种子、参数、耗时、盲配结果、成片 QA、下一步。真实自拍、布局人物照、embedding 和成片保留在受控本机；结束后按实验记录清理本轮 ComfyUI 的 input 和 output/hima_instantid，避免清理其他任务。正式投放须另行核实权重授权并通过产品验收。

[原生 ComfyUI 插件与模型目录](https://github.com/cubiq/ComfyUI_InstantID) · [InstantID 官方权重使用说明](https://github.com/instantX-research/InstantID#disclaimer) · [SDXL 基底](https://huggingface.co/stabilityai/stable-diffusion-xl-base-1.0)
