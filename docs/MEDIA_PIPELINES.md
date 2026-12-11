# 媒体管线与试跑

启动工作台后打开「风格与工作流」。按图像、视频、拟音或配乐人声筛选，展开卡片的「试跑」提交任务。图像可选择另一条图像管线做同批对照。完成后从任务结果打开作品档案。

## 登记目录

在 `workflows/production/<id>/<version>/` 或 `workflows/experimental/<id>/<version>/` 写入 `workflow_meta.yaml`。本地 ComfyUI 工作流同目录保存 `workflow_api.json`，有原生画布导出时再保存 `workflow_ui.json`。改参数时新增版本。历史版本归入 `workflows/archive/` 并记录退役原因。

- 参数通过 `bindings` 绑定到 API 图的节点输入。固定采样参数放在 `sampler_defaults`，可编辑字段从图像、视频、拟音或音乐请求模型生成。
- 实验样张路径相对于产出根。黄金样张须能追溯到执行图、固定 Seed 和完整的权重 SHA-256。未核对的样张可作为历史参考。
- `config/workflow-routes.yaml` 配置选型场景。原生产 CLI 仍使用已有路由。官方 Wan 2.2 A14B 和 DashScope 各自验证后再启用。
- 试跑媒体和实际提交图放在 `experiments/YYYYMMDD-pipeline-trials-*/`。参数版本和运行记录在同批次的 `records/`。听感结论保存在独立的 SQLite 表，刷新目录索引时保留。

## CPU 音频

音频任务从独立工作队列启动子进程，默认使用已有 ComfyUI 环境中的 Python。可通过 `DRAMA_AUDIO_PYTHON` 指向含 PyTorch、Diffusers、SoundFile 和项目依赖的其他本机解释器。子进程禁用 CUDA 设备并限制 OpenMP、MKL 和 OpenBLAS 线程，实际模型以 CPU Float32 加载。

- Stable Audio 单次推理为 1–47 秒，输出 44.1 kHz WAV。超过 47 秒的目标可填写循环拼接时长，最长 3600 秒，由同一段生成结果交叉淡化。
- ACE-Step XL Turbo 锁定 8 步，支持 BPM、调性、常用四分音符拍号、纯音乐或中文人声。带标签的歌词保存在试跑记录。中文人声仍处于实验阶段，听感通过由人工在作品档案标记。

## 生成与退役的落盘规则

- 工作台试跑只创建本次使用的图片、视频或音频目录。每项实验保留一份成品、提示词和运行记录。ComfyUI 试跑同时留实际执行图。
- 图片主产物直接移入实验批次。视频从原 PNG 序列编码成 MP4，编码和音频写入期间使用临时文件，成功后再发布为成品。
- 工作台 GPU 试跑入库后，剩余的任务专属 ComfyUI 输入和输出移入 `archive/20261204-retired-visual-experiments/comfyui-trial-cache/`。移档遇到错误可在任务日志定位。失败或取消的任务保留现场供排查。
- 旧版 CLI 的视频帧序列和原始编码放入任务临时目录。人像 CLI 省掉重复的 build 图片。旧 CLI 的 ComfyUI 原始输出和对照样张仍沿用既有路径。
- 回归测试使用隔离的临时产出根。退役媒体由用户手动决定何时删除。

## 本机试跑配置

真人试跑通过项目根的本地 `.env` 保存姓名、触发词、参考图或专用 LoRA 路径。对照记录使用匿名代号，例如 `P01`、`P02`。带真实姓名或本机绝对路径的提示词、执行图和报告只放在外部实验目录。仓库中的示例使用占位值，路径由环境变量和本机配置解析。公开样张与试跑配方使用独立的匿名描述。
