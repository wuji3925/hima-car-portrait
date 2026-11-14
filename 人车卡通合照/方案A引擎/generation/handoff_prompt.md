# 复制给另一台电脑的 WorkBuddy 的提示词

> 把下面整段（含代码块外的内容）粘到那台电脑的 WorkBuddy 对话框即可。
> 它不依赖本会话上下文；前提是该机器已把 `feat/plan-a-engine` 稀疏克隆到本地工作区。

---

你在装有 ComfyUI 的电脑上，接力「鸿蒙智行 · 专属爱车人车合照」项目。
本会话与另一台电脑的会话不共享上下文，请**先读仓库根目录的 `HANDOFF_ComfyUI端.md`**，
再按 `人车卡通合照/方案A引擎/ComfyUI调试通道_搭建与接入指南.md` 操作。

项目背景：用户上传照片生成个性化卡通头部，与固定不变的车型母版、穿搭、背景分层合成；
方案 A 引擎、10 套穿搭专属提示词规格、Provider 抽象、QA 闸门、ComfyUI Provider 都已完成，
并且已用离线假服务验证过协议。**真实 ComfyUI 与真实开源模型尚未验证**，这就是你的任务。

不要重新设计架构，不要改合成引擎、车型库、QA、前端或 `look_specs.json` 的 `reviewed` 状态。
你的唯一目标是：让 `generation/providers/comfyui` 在真实 ComfyUI 上跑通，产出可评审的卡通头部样张。

请按顺序完成：

1. 启动本机 ComfyUI（`--listen 127.0.0.1 --port 8188`），运行
   `COMFYUI_BASE_URL=http://127.0.0.1:8188 ../../.venv/bin/python -m generation.check_comfy_env`，
   按生成的 `output/comfy_env_report.json` 补齐缺失节点与模型。
2. 把 `generation/workflows/head_img2img_api.json` 这个协议骨架，在 ComfyUI 界面里升级为
   真正的工作流：加入 InstantID / PuLID 等身份保持与 3D 卡通 LoRA，`denoise` 保持 0.45–0.55；
   用固定测试图确认「几何基本不变、只变画风」。
3. 用 **File / Graph → Export (API)** 导出，存为
   `generation/workflows/comfyui_head_api.json`，并把实际节点 ID 填进
   `generation/config.json → providers.comfyui.node_map`。`alpha_mode` 保持 `local`。
4. 跑 `COMFYUI_BASE_URL=http://127.0.0.1:8188 ../../.venv/bin/python -m generation.conformance --offline`，
   要求 `comfyui` 为 PASS、`correct_provider=true`、车型 QA `mismatched_pixels=0`。
   若是静默降级到 npr，不算通过，要修到真正走 comfyui。
5. 用有授权的成人正面照，对 10 套穿搭各出 1–2 张样张（重点 M3 的 separate schema 与 M5 的墨镜），
   记录像不像本人、发型/眼镜保留、领口接合、画风统一性与耗时。
6. 新建 `generation/HANDOFF_结果.md` 写清环境、模型与版本、node_map 变更、样张结论、
   失败与降级记录、许可核对结论；把工作流与结果文档提交推送到 **同一个分支 `feat/plan-a-engine`**，
   不要开新分支、不要合并 main、不要提交人脸原图/密钥/模型权重/本地绝对路径。

硬约束：车辆永远不交给生成模型重画；调试用 `HIMA_HEAD_PROVIDER=comfyui` 临时切主通道，
不要改 `chain` 默认顺序；不要把 8188 暴露到公网；不要把 mock/synthetic 结果写成真实模型效果。

完成后告诉我：契约测试结论、10 套样张的主要问题、以及本机需要复核的事项。
