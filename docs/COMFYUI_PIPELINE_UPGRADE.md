# 首帧、Wan 图转视频与后期接入计划

目标是在 Arc A750 上提高参考图复用、人物保持和镜头可控性。每次只改变一个变量，保留现有生产路线作为对照。视频任务通过 `--async` 提交，实验报告和媒体写入项目配置的 `output_root/experiments/`，模型放在共享模型库。

| 批次 | 实施 | 验收 | 回退 |
| --- | --- | --- | --- |
| 1 | 为 Wan 2.1 I2V 加可选 CLIP Vision H，支持固定种子和短镜预览 | ComfyUI 能加载权重，同一人物首帧在固定种子下有无视觉编码各跑一段，检查中后段五官、服饰、耗时 | 省略可选参数 |
| 2 | 接入 DWPose 和 Depth Anything V2 Small，先输出独立控制图 | 在本机从同一张参考图生成并保存可复用控制图，接到现有 Union 后看四肢与纵深 | 继续使用已有控制图 |
| 3 | 用原生节点接入 RIFE Lite，利用已生成的 Wan 帧测试 | 对照 FFmpeg 光流，核对帧率、时长及头尾帧，检查手、发丝和衣摆 | 继续使用 FFmpeg |
| 4 | 评估 Wan 首尾帧、静帧 Tile 与 ESRGAN | 首尾帧用一段同机位短镜，比较落点与中段变形。超分用同源三联对比 | 保留现有 I2V 与静帧路线 |
| 后续 | Wan FLF2V、VACE 与角色 LoRA 按镜头需求单独验证 | 权重与底模一致，并在 A750 上记录成功率、耗时和质量 | 独立实验工作流 |

当前生产入口加载的是 Wan 2.1 I2V 14B 480p GGUF 和 Wan 2.1 LightX2V。历史 `wan22_14b_i2v_api.json` 文件名保留给脚本和已有项目引用。按实际底模选择扩展权重。

全速动作及人物定版已纳入 [视觉管线测试计划](VISUAL_PIPELINE_TEST_PLAN.md)。用真人表演或关节动画提供逐帧动作，先检查源速度和动作拍点，再比较 RIFE 与 FFmpeg 插帧。生产 `/object_info` 已注册 `WanAnimateToVideo` 和 `WanVaceToVideo`，专用模型当前未在加载器列表中出现。Animate 测人物动作驱动，VACE 测控制视频下的轮廓或遮挡，分别核对权重和工作流。已有的首尾帧试验继续用于落点对照。

## 安装与路径

- 将 [CLIP Vision H](https://huggingface.co/Comfy-Org/Wan-2.1/blob/main/split_files/clip_vision/clip_vision_h.safetensors) 放到共享模型库的 `clip_vision/`，将 [RIFE Lite](https://huggingface.co/Comfy-Org/Frame-Interpolation/blob/main/frame_interpolation/rife_v4.25_lite.safetensors) 放到 `frame_interpolation/`。用来源页提供的 SHA-256 校验。仓库模板映射这两个目录，已有本机配置需同步并重启闲置的 ComfyUI。
- 全新环境可用 `scripts/setup.ps1 -WithComfyUI -WithControlNetAux` 安装 [ControlNet Aux](https://github.com/Fannovel16/comfyui_controlnet_aux/tree/c2655d2970d810d8a3d71deed204cdf416b66132)。依赖装进 ComfyUI 的 Python 环境，预处理使用 CPU 版 `onnxruntime`。节点首次运行时会下载检测权重，缓存使用共享模型库的 `annotators/`。
- 已有 `RealESRGAN_x4plus.safetensors` 和 Union、Tile 两套权重可以复用。下载文件和样本均在 Git 管理范围之外。

运行 `python scripts/download_pipeline_weights.py vision rife pose depth` 可将上述官方权重下载到配置指定的共享库。脚本保留部分下载以供重试，校验通过后才启用权重。

## 运行对照

先提交基线并等待 GPU 空闲，再提交处理组。用同一张首帧和同一段动作提示词。17 帧预览用于验证工作流和短时变化，正式对照用 49 帧。

```powershell
python src/produce.py video --project wan-vision-baseline --image <first.png> --aspect 9:16 --frames 17 --seed 137 --async
python src/produce.py video --project wan-vision-conditioned --image <first.png> --aspect 9:16 --frames 17 --seed 137 --clip-vision --async
python src/produce.py video --project wan-end-frame --image <first.png> --end-image <last.png> --aspect 9:16 --frames 17 --seed 137 --async
```

节点探针提交后返回 ComfyUI prompt ID，任务结束后用 `collect <prompt-id>` 收取图片。输出存入 `output_root/experiments/comfyui_pipeline_upgrade/<prompt-id>/`。`output_root` 由 `config/local-paths.yaml` 或 `DRAMA_OUTPUT_ROOT` 提供，与 `produce.py` 一致。

```powershell
python scripts/comfyui_pipeline_probe.py submit pose <reference.png>
python scripts/comfyui_pipeline_probe.py submit depth <reference.png>
python scripts/comfyui_pipeline_probe.py submit esrgan <tile-low-res.png>
python scripts/comfyui_pipeline_probe.py submit rife <raw-16fps.mp4>
python scripts/comfyui_pipeline_probe.py collect <prompt-id>
```

RIFE 探针保留中间帧和原始帧序列。原生 2 倍插帧输出 `2N-1` 张，若按原片时长编码为 32fps，需复制最后一张得到 `2N` 张，再用 ffprobe 核对。生产 FFmpeg 路线已按输入帧数约束输出，视频文件和音频混流均使用 32 Hz 视频时间基。实测 49 帧转换为 98 帧，有声短镜也保留原视频时长。

## 本机实施与验收

| 项目 | 验收结果 | 产物或记录 |
| --- | --- | --- |
| 共享模型库 | CLIP Vision H、RIFE Lite、DWPose 两份 ONNX、Depth Anything V2 Small 全部通过 SHA-256。主 ComfyUI 已识别 CLIP Vision H | `clip_vision/`、`frame_interpolation/`、`annotators/` |
| DWPose 与 Depth | 独立 CPU ComfyUI 用同一张舞者图生成控制图，节点耗时分别 1.23 秒和 2.51 秒。姿态图提取了手和四肢，深度图分出了人物和地面。2026-12-02 确认生产队列为空后重载。生产 ComfyUI 0.43.0 的节点接口已返回 DWPreprocessor（IMAGE、POSE_KEYPOINT）和 DepthAnythingV2Preprocessor（IMAGE） | `experiments/comfyui_pipeline_upgrade/boards/control_maps.png` |
| Z-Image Union | 相同提示词、种子和 0.75 强度，分别接入两张控制图生成 480×832 静帧。姿态图控制了举臂动作，深度图保留的站姿与人物轮廓更接近原图。人物身份仍须通过首帧与后续质检确认 | `experiments/comfyui_pipeline_upgrade/boards/zimage_union_control.png` |
| RIFE Lite | A750 原生节点 8.00 秒输出 97 张，加末帧后为 98 帧、32fps、3.062500 秒，与 49 帧原片时长一致。这支样片的对照图中，两路手部运动与粒子位置相近，生产继续使用 FFmpeg | `experiments/comfyui_pipeline_upgrade/boards/rife_vs_ffmpeg.png` |
| 静帧超分 | 同源人像上 Tile 的细节增强更明显，同时改动了五官细节和光照。RealESRGAN 的变化较小，部分头发与眼部纹理偏平滑 | `experiments/comfyui_pipeline_upgrade/boards/tile_vs_esrgan.png` |
| Wan 视频基线 | 9 帧、16fps、种子 137，A750 推理 12 分 30 秒。用新版 FFmpeg 参数复封装为 18 帧、32fps，时长仍为 0.562500 秒 | `deliver/wan-vision-baseline-s137/`、`experiments/comfyui_pipeline_upgrade/wan-vision-baseline-exact_32fps.mp4` |
| Wan 视觉条件 | 首帧文件校验一致，使用相同提示词、分辨率和种子。条件组推理 12 分 48 秒，交付 18 帧、32fps、0.562500 秒。两组都保留五官与服饰，条件组尾帧目光较稳定。单个短镜的样本量有限，保留为可选 | `deliver/wan-vision-conditioned-s137/`、`experiments/comfyui_pipeline_upgrade/boards/wan_vision_comparison.png` |
| 首尾帧 | 真实 Wan VAE 和双视觉编码通过 CPU 烟测。A750 使用现有 I2V 权重生成 256×448 的 5 帧短镜，耗时 8 分 38 秒。中段有明显重影，尾帧没有精确贴合目标。该模式继续用于实验，有明确落点要求时再验证专用 FLF2V 权重 | `experiments/comfyui_pipeline_upgrade/boards/wan_first_last_frame.png`、`experiments/comfyui_pipeline_upgrade/wan_first_last_preview_32fps.mp4` |

产物路径相对于 `output_root`。可将姿态图或深度图接入 `ZImageFunControlnet.image`，并选用现有的 `Z-Image-Turbo-Fun-Controlnet-Union-2.1-lite-2602-8steps.safetensors`。生产默认仍为 Wan I2V 49 帧、LightX2V 6 步和 FFmpeg，视觉条件和首尾帧由显式 CLI 参数启用。

生产实例启动日志确认 ControlNet Aux（c2655d2）通过 CPUExecutionProvider 加载，使用共享模型库的 annotators 缓存。本次查验服务和节点注册。稳定性变更、全量测试和运行边界见 [稳定性复验](PIPELINE_STABILITY_2026-12-02.md)。

## 后续放行条件

- 用 49 帧对照复验 CLIP Vision H。至少覆盖人物侧脸、遮挡和靠近镜头的手，记录画面变化及耗时，再决定是否给固定机位的角色镜头默认启用。
- 对尾帧落点有明确要求的镜头，独立验证 Wan 2.1 FLF2V。核对量化底模和 LoRA 的匹配关系，在 A750 上记录成功率和耗时。已有 I2V 工作流可继续提供首尾帧试验。
- 人物跨镜头先采用已确认的脸、服装和姿态参考。动作驱动与角色 LoRA 的对照组、验收标准见 [新测试计划](VISUAL_PIPELINE_TEST_PLAN.md)。
