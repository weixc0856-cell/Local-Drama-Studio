# 哥特奇幻"真人化"单镜头可行性测试（gothic_aging_test）

参考片：B站 BV1FFyhzSE6y（小王不爱干正事，"当我年华老去，容颜不再..."，Young And Beautiful）。
逐镜头分析见 `studio_data/experiments/reference_films/analysis/BV1FFyhzSE6y/`：12镜头/42.7s，
全部高运动量（motion proxy 30-62），核心视觉是发光符文环、粒子法阵、红丝带缠绕等复杂魔法特效。

用户要求：复刻这条片子的氛围，但用真人（photoreal）而不是原片的AI插画/2.5D质感。
本轮先做 **1个测试镜头**，验证简化后的魔法特效（掌心小簇发光粒子，而非整屏符文环）
能否被 Wan2.2 14B i2v 稳定生成，再决定是否投入完整多镜头版。

run: `studio_data/experiments/gothic_aging_test/`
deliver: `studio_data/deliver/gothic_aging_test/`

## 一、关键帧（Z-Image Turbo）

- 配方：`street_documentary` 底座（已验证的 photoreal 皮肤质感车道，见
  [HEALING_STYLE_LANES_FINDINGS.md](HEALING_STYLE_LANES_FINDINGS.md)），
  覆盖 subject/scene/composition/medium_style/constraints 五个维度，
  lighting/color_texture 借用词库 `candle_warm_practical` + `teal_orange_restrained`。
- 1360×768，seed 42，8步 CFG 1.0 euler/simple，零负向提示词。耗时约 220s。
- 提示词与编译参数记录：`keyframe_prompt.json`。
- **结果：一次通过**。真实皮肤质感（毛孔、自然肤色不均、眼神光准确），手部解剖正确
  （5指、比例正常，无融化/多指），掌心上方粒子确实是一小簇离散的暖白光点，
  **没有**失控成整屏符文环——证实"用正向语言把魔法特效限定在小范围"这个策略在静态帧上有效。
- 构图符合横屏规范：腰上中景、三分之二侧身、浅景深奶油散景，书架背景柔化不抢算力。

## 二、视频（Wan 2.2 14B i2v + Widescreen Guard）

- 832×480 原生 49帧@16fps（约3.06s），6步 LightX2V LoRA，运动提示词参照
  `cloud_palace` 已验证的"极慢推镜 + 局部微动 + 背景刚性锁定"句式，
  额外显式要求粒子"never expanding into a large shape or ring"、手部"perfectly still
  and anatomically unchanged"。提示词记录：`video_prompt.json`。
- 耗时约 **22分钟**（与 cloud_palace 单镜头 ~1350s 量级一致）。
- 后处理：2x Lanczos 超分到 1664×960 + minterpolate 32fps 光流插值，
  成片 `gothic_aging_test_32fps_2k.mp4`（95帧，2.97s）。

### 判读（模型看图观感，board-first + 定点裁切，非人工评分）

filmstrip：`filmstrip.png`（5帧）、`filmstrip_dense.png`（9帧，每6帧采样一次）。
定点裁切：`crop_hand_particles_f00.png` / `crop_hand_particles_f48.png`。
后处理抽帧：`post_frames/post_01..03.png`。

**站得住的部分：**
- 人物身份、五官、表情在整段3秒内稳定，没有身份漂移。
- 手部解剖在全片抽查帧中均正常（5指、无融化），推镜带来的手部姿态微变是
  合理的摄影机运动结果，不是形变。
- 背景书架/烛台在全片保持刚性，烛火有轻微自然闪动，符合提示词要求。
- 2x超分+32fps插值没有引入肉眼可见的重影/撕裂/闪烁；皮肤质感在1664×960成片里
  依然经得起看（毛孔、绒毛、天鹅绒织纹都保留）。

**发现的问题（如实记录，不是致命伤但需要生产端处理）：**
1. **粒子簇大小会"呼吸"，不是恒定小簇**。9帧密集采样显示粒子团在
   ~0.75s / ~1.5s / ~3.0s 附近三次明显膨胀（扩散成更大更松散的星点云），
   在采样点之间又收回较紧的状态——是脉动/呼吸式运动，不是单调失控增长。
   膨胀峰值时覆盖范围比关键帧初始状态大约 3-4 倍面积，**但始终是无规则星点，
   从未连成符文环/几何图形**，核心风险（结构化图形失控）没有发生。
   视频提示词里"never expanding"的约束**没有被完全遵守**，模型把它理解成了
   "可以变大但不能变成环形/图形"，而不是"尺寸也要锁定"。
2. **单镜头时长只有 ~3秒**（49帧@16fps 是产线当前固定值），
   参考片平均镜头长度 3.54s、中位数 4.03s——**我们的默认单镜头长度比参考片
   平均节奏略短**，做12镜头快切版时长的账要按这个实际值算，不能套用参考片的
   42.7s 总时长直接反推。

## 三、结论与建议

**测试镜头整体判定：可行，绿灯（附一个需要固化的约束）。**

- photoreal 真人质感 + 哥特巴洛克场景 + 简化魔法微动效，这条组合在我们已验证的
  产线能力范围内，不需要新模型或新管线。
- 唯一需要收紧的是粒子运动幅度：如果要做完整多镜头版，视频提示词需要更强的
  尺寸锁定措辞（例如显式给出"the glowing cluster never grows wider than her
  palm"这类相对尺寸锚点，而不是抽象的"never expanding"），或者接受这种
  轻微呼吸式脉动作为风格的一部分（观感上并不违和，甚至更接近参考片"活着的
  魔法"质感，只是幅度比我们设定的目标大）。
- 12镜头 × 约22分钟/镜头 ≈ **4.4小时纯GPU渲染时间**（不含关键帧生图与人工审片），
  与参考片体量相当，但需要分多个session跑（按 CLAUDE.md token economy 规则，
  一个session一个阶段，不能一口气跑完12个镜头）。

## 四、待人工确认

- 以上全部是 board-first 的模型观感，未录入任何 rubric 分数。
- 粒子"呼吸"幅度是否可接受，需要人工定夺（本轮倾向于可接受，但需要用户拍板）。
- 是否要按此配方推进完整12镜头版，还是先调整叙事/场景设计再定镜头数。
- 本轮配方（street_documentary 底座 + 哥特场景覆盖）尚未固化进
  `config/z_image_styles.yaml`，等人工确认后再考虑是否值得新增一条 recipe。