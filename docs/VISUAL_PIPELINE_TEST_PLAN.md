# 人物、武戏与多题材视觉管线测试计划

**日期** 2026-12-02 ｜ **状态** 复测执行中。任务及人工评审以外部实验目录的台账为准。

目标是固定人物审美，验证全速动作，并为每类题材选出可复现的模型和工作流。所有测试使用独立运行目录及唯一任务名，生产入口和默认参数沿用当前验收版本。

延续已有实验时，先核对一张旧样图、实际采样工作流和对应提示词，再决定哪些输入或节点需要变更。C1 的六张原图均由纯提示词生成，PNG 图内工作流与同名提示词文件逐张一致。

本机以 C1 图内工作流为可复现基线。C1 使用同一套 GGUF 模型、空 latent、8 步、CFG 1.0、Euler/simple、无 LoRA。官方的 ComfyUI 教程给出 8 步纯文生图，模型作者的 Diffusers 示例另用自己的 guidance 参数。社区 Z-Engineer 示例同时改了采样器和采样偏移，若需要验证，独立固定同图、同 seed，逐项做对照。[ComfyUI 官方教程](https://docs.comfy.org/tutorials/image/z-image/z-image-turbo) · [通义模型仓库](https://github.com/Tongyi-MAI/Z-Image) · [Z-Engineer 作者示例](https://github.com/BennyDaBall930/ComfyUI-Z-Engineer/blob/master/example_workflows/z_image_turbo_z_engineer.json)

## 1. 本机能力清单

| 能力 | 本机已有入口或权重 | 当前证据 |
| --- | --- | --- |
| 写实生图 | Z-Image Turbo 6B GGUF Q4_K_M、Qwen3-4B、AE，`z_image_turbo_api.json` | 8 步、CFG 1.0、无 LoRA 的生产基线已验证。本轮静帧唯一批量主线。此前 Z LoRA 效果偏弱，首轮挂载数为零 |
| 双引擎、人物与局部编辑 | 项目内称 FLUX.3 Klein 的 GGUF、Qwen3-VL 4B、`flux2-vae`，有生图、单/双 LoRA、I2I、蒙版编辑工作流 | 生图基线已验证。据反馈 LoRA 效果较明显、成本偏高，只补测少量失败用例 |
| Qwen 图像 | 本地 `qwen_image_2.1_Q4_K_M.gguf`、`qwen3vl_8b_w4a8`、对应 VAE，`qwen_image_2.1_api.json` | 三项均出现在加载器列表。默认关闭。生产路由无此模型。旧色彩脚本只有显式指定 `--model M3_qwen_image_2.1` 才列入；约半小时一张是既有使用体验。Z-Image 和 FLUX 仍使用各自的 Qwen 文本编码器 |
| 人物 LoRA | 三个本机参考角色权重，及 `characters/` 下 `fairy_maiden_v1`、`immortal_lady_v1`、`scholar_maiden_v1` | 六个权重可枚举。参考角色的身份、权重标识与触发词由外部实验清单提供。通用调用见 [LoRA 指南](LORA_STYLE_GUIDE.md) |
| 风格 LoRA | `flux_film_foto`、`flux_realism_xlabs`、`styles/chinese_manhua_v1` | 三个权重可枚举。核对底模、触发词和来源后，按失败题材选择少量成对补测 |
| 控制图和静帧高清 | DWPose、Depth Anything V2 Small、Z-Image Union/Tile、RealESRGAN x4plus | 节点与模型分别可枚举。已有单样本实测见 [接入记录](COMFYUI_PIPELINE_UPGRADE.md) |
| 生产图生视频 | Wan **2.1** I2V 14B 480p Q4_K_M、rank32 LightX2V 6 步、UMT5 XXL、Wan 2.1 VAE、可选 CLIP Vision H | `wan22_14b_i2v_api.json` 是历史文件名。基线及视觉条件已有短镜证据 |
| 动作驱动候选 | `WanVaceToVideo`、`WanAnimateToVideo` 已注册 | 相应 Wan 2.1 VACE、Wan 2.2 Animate 专用权重未出现在当前加载器列表。节点可见只通过注册检查，推理仍待验证。专用 FLF2V 同样待权重与推理验证 |
| 插帧与交付 | FFmpeg `minterpolate`，生产实例注册 `FrameInterpolationModelLoader` 与 `FrameInterpolate`，已有 RIFE v4.25 Lite | 16→32 fps 两路已有试片。实际武戏需重新做同源时长和遮挡对照 |

盘点以生产 ComfyUI `/object_info` 与相应加载器的选项为准。同一个文件通过多条映射出现时按文件哈希去重。运行前在 `<DRAMA_OUTPUT_ROOT>/experiments/visual_pipeline_retest/<run_id>/inventory.json` 记录真实文件名、SHA-256、大小、来源、底模/量化、节点版本、加载结果。具体目录由本机配置解析。

## 2. 人物定版与拼接

首轮人物用例的输入只有文字。Z-Image Turbo 用纯提示词跑主测，FLUX 补测用兼容 LoRA 加提示词，Qwen-Image-2.1 同样支持文生图并保持默认关闭。动作视频沿用通过验收的合成人物首帧。真实人物照片不作为本批次素材。

1. 先复现 C1 seed 301 的原尺寸 `1472×832`，再用同一提示词和工作流验证 `2048×1152`。量化权重、采样参数、正负提示词、种子全部取自旧 PNG，首张高分版只改 latent 尺寸与输出名。竖版全身用历史 C1 全身图自己的工作流升到 `1152×2048`。三张对照分别记录原始输入、工作流和文件哈希。
2. 人物矩阵两组各三张。A 复用 C1 记录，B 复用已有 D1 时装记录，均保持各自原 seed 和逐图提示词。联系表对照眼神光、视线落点、表情与动作是否协调、发丝方向以及肢体比例。首轮正面凝视的失败图保留为反例，已标为人工不通过。选中脸部、手和比例合格的首帧后，再看 Wan 首帧、遮挡后第一张清晰帧与末帧。跨镜头一致性单独评审。
3. DWPose/Union、Depth/Union 作为姿态、构图与遮挡补测。角色一致性需要返修时，优先用本轮已经定版的合成形象作 I2I 或局部修图参考。每轮 FLUX 最多取两个失败用例，记录单 LoRA 或蒙版修图的实际提升和耗时。

对外文档、源码、工作流和提交说明只使用角色编号。身份映射、参考图、文件名、专用权重、触发词以及含个人信息的任务记录随外部素材保存。入库前同时查看暂存区、未跟踪文件及待推送提交。

## 3. 静帧矩阵

现有图谱覆盖摄影、电影、国风、动漫、广告、平面、奇幻、手工媒介和趋势九组。对照摄影指南、漫画工艺、馆藏工艺及制图规范，已在[图谱配置](../config/z_image_styles.yaml)补入 6 条带七维提示词的候选配方，试片尚待运行。 [Google 摄影与提示词指南](https://support.google.com/docs/answer/17499238?hl=en-GB) · [Clip Studio 黑白漫画网点](https://tips.clip-studio.com/en-us/articles/508) · [V&A 摄影工艺](https://www.vam.ac.uk/info/collection-selection-boxes-photography-processes-and-techniques) · [美国国家公园管理局建筑测绘指南](https://www.nps.gov/subjects/heritagedocumentation/upload/HABS-Guidelines-Measured-Drawings_508.pdf#page=16)

**12 类，每类 6 张，共 72 张。** 主测 36 张、扩展 36 张。人物按历史提示词复跑，其余每类三个题目各跑固定种子 `137`、`731`。摄影、奢品、商业广告、动漫、科幻、传统美术优先复用 `z_image_styles/atlas_v1` 里已有 54 张实测所用的配方，再换成本轮题材；新增配方和独立任务也在清单标注。先每类跑一张代表样本，再补齐矩阵。正式样图以竖版 `1152×2048`、横版 `2048×1152` 或方版 `1536×1536` 原生生成，同题对照保持画幅。低分辨率烟测图独立留档。全表用 Z-Image Turbo，入选后再试 Tile 或高清放大。

| 批次 | 类别 | 三个题目 | 验收重点 |
| --- | --- | --- | --- |
| 主测 | 人物 | 正面棚拍、三分之二侧身、回眸或道具遮挡 | 面貌一致、自然肤质、比例和蒙版接缝 |
| 主测 | 摄影 | 35mm 窗光纪实、85mm 硬光时装、黑白胶片夜景 | 轮廓光、眼神光、肤色与胶片颗粒 |
| 主测 | 商品/物件 | 透明香水瓶、拉丝金属杯、带铰链耳机盒 | 材质、折射、铰链、接触阴影 |
| 主测 | 广告/排版 | 护肤留白主图、食品横幅、双语海报「竹影 / BAMBOO」 | 商品一致、留白、画幅安全区。文字逐字核对，最终版另叠真字稿 |
| 主测 | 动漫 | 2D 平涂骑行、手绘云海、3D 卡通提灯 | 轮廓、角色比例、材质和阴影风格 |
| 主测 | 漫画 | 黑白网点、国风彩漫角色正反打、三格无对白故事 | 阅读顺序、人和道具连续。每种子交一张画格或一块组版 |
| 扩展 | 电影/特效 | 武侠庭院全身、科幻走廊逆光、雨夜长曝光 | 人景层次、静止边缘、可接 Wan 的动作起点 |
| 扩展 | 传统美术 | 宋韵山水、工笔花鸟、敦煌壁画配色 | 笔法、留白、颜料质感 |
| 扩展 | 空间/环境 | 航拍地貌、室内透视、蓝调海岸 | 尺度、地平线和重复立面 |
| 扩展 | 工业/图示 | 建筑轴测剖视、零件爆炸图、流程图底板 | 连接点、统一轴向。尺寸及标注以真实数据后期叠加 |
| 扩展 | 食物/微距 | 微距焦点堆栈叶片、侧光食物切面、动物羽毛 | 焦面、组织连贯、颜色和含水质感 |
| 扩展 | 插画/印刷 | 蓝晒植物、双色孔版、纸本剪贴 | 套印、纸面、层次和媒介一致性 |

每类首轮 **至少 5/6 合格，三个题目都至少有一张合格**。两个女性人物方向都须有合格定版图。保留失手样本并记录问题来自提示词、参考图、控制图、模型或工作流。首次修复保持原种子、每次只改一个变量。初次成绩、修复成绩和 FLUX 补测独立记录。商品和技术图版核对参考结构，定版短片前检查横竖裁切和字幕留白。

新增能力用小样验证。人物选一张全身图做同 seed 的无控制/姿态对照，再选一张遮挡图做姿态/深度对照。广告选一张入围图核对原图、放大及最终真实字稿叠加的差异。补样只计入对应能力验证。
## 4. 武戏测试

先用现有 Wan 2.1 I2V 验证原片动作。历史 `roi_phase2_videos` 中的 C1 短片和全身短片用作对照。动作驱动补测使用关节动画或可用的表演素材，保持正常播放速度、全身入镜和固定机位。DWPose 提取逐帧关节，留存源帧、关键点置信度和时间戳。Depth 可补充前后遮挡对照。身体动作和人物面貌分别绑定，以同一张确认后的角色首帧做同题比较。[ComfyUI Wan 2.1 I2V 示例](https://comfy.org/hub/workflows/wan-2-1-image-to-video-18da3456241d/)

| 用例 | 动作和构图 | 通过条件 |
| --- | --- | --- |
| V00 文戏对照 | 固定中景，回头、停住 | 不漂脸，停顿和参考一致 |
| V01 单人全身 | 正常速度侧移、转身、站稳 | 身体重心转换、脚接地，手脚完整入镜 |
| V02 单人道具 | 转身、挥动舞台绸带、收势 | 手和道具的连接可信，绸带连贯，遮挡后面貌恢复 |
| V03 双人编舞 | 两人交错、错身、分开，无接触 | 身份和左右关系稳定，遮挡后各自恢复 |
| V04 商品 | 香水瓶缓转，定机位 | 瓶盖、折射与固定标签区 |
| V05 动漫 | 2D 角色提灯过廊 | 线稿、灯光与轮廓稳定 |

1. **先用现有 Wan I2V 建基线。** 17 帧只查加载、起步和文件交付。V01 先用竖版全身构图通过生产入口验证一个侧步；横版全身另走独立实验工作流，避开横屏入口的中近景保护。合成首帧保持比例缩放和补边。通过后在 49 帧、16fps 的约 3.06 秒片段看完整动作，再按需用同首帧、同 seed `137` 补测 CLIP Vision H。原片是 `832×480` 或 `480×832`、16fps，交付对照是 2 倍放大加 32fps 插帧，实际尺寸为 `1664×960` 或 `960×1664`。从任务独立子目录同时取回两版。
2. **动作驱动优先验证 Wan 2.2 Animate。** 参考人物图配同机位的真人表演短片。在独立实验目录核对专用权重、视觉编码、VAE、模板 LoRA、所需预处理节点及 A750 内存占用。继续比较 Wan 2.1 VACE 的控制视频路线，优先验证轮廓/深度与动作时序，姿态条件用模板支持的输入另测。先单人再双人；两个方案各自核对匹配的量化和模板，避免直接沿用生产 I2V 的 rank32 配方。[ComfyUI Wan Animate 工作流](https://github.com/Comfy-Org/docs/blob/main/tutorials/video/wan/wan2-2-animate.mdx) · [ComfyUI VACE 工作流](https://github.com/Comfy-Org/docs/blob/main/tutorials/video/wan/vace.mdx)
3. **先验动作，再验插帧。** 原始版本按参考时间轴对齐。关键动作顺序全部正确，3 个动作拍点各允许偏差 `≤150 ms`，指定落脚段步滑 `≤画面宽度 3%`，无跳位、换脸、肢体增减或明显道具形变。通过后用同一组源帧比原始 16fps、FFmpeg 32fps、RIFE 32fps。32fps 版时长与原片差 `≤1/32 秒`，并检查遮挡边缘、手和细长道具的双影。插帧不会补回原片漏掉的动作。完整版本按正常速度检查，定格仅用于定位缺陷。
4. **成本逐级放行。** A750 单队列单任务。候选先跑 17 帧低分辨率烟测，单试预算 25 分钟，由任务状态判断取消。记录总耗时、峰值显存/RAM、内存不足与失败原因。49 帧预算依据实测缩放另行登记。首轮仅选 V01 各路做全长，胜出路线再跑 V02、V03，最后用种子 `731` 复验。专用权重无法在本机加载时记 `BLOCKED`，先交付可跑的现有 I2V 与按动作点剪接的对照。
5. **复用静帧检查视频泛化。** V04 与 V05 各复用一张对应静帧，优先走现有 Wan I2V。分别固定瓶身标签区和卡通角色轮廓，从原始视频检查变形和闪烁。

## 5. 执行与验收记录

- [ ] **冻结输入。** 使用 [人像 SOP](PORTRAIT_PRODUCTION_SOP.md) 和上面的矩阵，存 `inputs/`、`inventory.json`、`cases.json`。填入每个用例的目标、对照组、路径、参考文件哈希、seed、工作流哈希和允许的变量。
- [ ] **高分辨率静帧烟测。** `python src/produce.py image --project <run-case> --type portrait --prompt <prompt> --width 1152 --height 2048 --seed 137 --async`。广告、商品和其他扩展题材显式走 Z-Image 模板。FLUX 隔离补测，Qwen-Image 排除在本轮。每次保存最终发送的 ComfyUI JSON 和 prompt ID，核对成图实际尺寸。
- [ ] **批量静帧和人物复验。** 每张 `<图名>.png` 随图输出 `<图名>_prompt.txt`，从 PNG 内嵌工作流提取实际送入采样器的正向提示词，有负向提示词时另存。以 `scores.csv` 记录图片、提示词、seed、任务 ID 和哈希。先看联系表，再按需检查疑点裁图。用 [ComfyUI 控制图探针](COMFYUI_PIPELINE_UPGRADE.md#运行对照) 做姿态/深度补测。人物分别检查面貌、五官和肢体硬伤，再确认选片。
- [ ] **视频提交与复验。** `python src/produce.py video --project <run-case> --image <approved-first-frame> --aspect 16:9 --frames 17 --seed 137 --async`，用 `task status` 和 `task log` 跟踪。候选工作流由 ComfyUI 队列提交。保留 `raw/`、`renders/`、时间戳表及 `ffprobe` 输出。
- [ ] **结果评审。** `scores.csv` 字段至少有 `case_id, arm, seed, model_sha256, workflow_sha256, prompt_id, status, seconds, peak_vram_mb, peak_ram_mb, hard_fail, identity, anatomy, style, fidelity, motion, notes`。维度按 0–5 打分，不适用留空。硬伤、商品结构错误、指定文字错字、身份漂移、漏拍点均按用例判失败。记录生成失败与人工筛掉的样本。非人物类别的胜出方案使用两个固定种子复验；人物按同组镜头一致性验收。结果进入 `report.md`。媒体、任务清单、样板联系表和报告均留在产出根。

通过静帧与视频验收后，从胜出路线选 2–3 个镜头，复跑一段包含配音和字幕的短片，检查音轨、字幕时间、裁切安全区和外部目录交付。
