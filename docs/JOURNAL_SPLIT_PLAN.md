# 次元分屏特辑（journal_split）实施计划

**日期** 2026-12-03 ｜ **状态** 待批准，未动代码
**范围** 三件事：新增 `--type journal_split` 路由、转绘链路的采样器合规、夜间 CPU 扩充环境音资产池。

## 0. 事实基线（已核实，非推断）

| 项 | 核实结果 | 出处 |
| --- | --- | --- |
| 转绘底座 | `flux-3-image-klein-Q4_K_M.gguf` 3.42 GB + `qwen3vl_4b_int8_convrot` + `flux2-vae`，全部在盘 | 模型根目录 |
| 参考图条件 | Klein 原生支持，12 轮实测，95–180 s/张，峰值显存 <3.9 GiB | `experiments/flux3_ref_probe/EVIDENCE.md` |
| 低幅 i2i | denoise 0.55 只重绘语义最强区域（上衣变色、裙子不动） | 同上，run 14/15 |
| 双参考 | run 07 双参考**无可见增益**（当时是服装细节参考，非画风参考） | 同上 |
| 可用画风 | atlas 已评分 8 条：watercolor 5.0、colored_pencil 5.0、shinkai_scenery 5.0、ghibli_fantasy 5.0、editorial_illustration 5.0、pop_art 5.0、classical_oil 4.8、risograph 4.4 | `experiments/z_image_styles/atlas_v1/scores.csv` |
| 采样器 | ADR-033 禁用一切 `*_sde`；但 `flux3_i2i_api.json` 等 5 条工作流与 `produce.py` flux3 分支仍硬编码 `er_sde` | `docs/DECISIONS.md` ADR-033 |
| 环境音 | 生产默认 **25 步**（约 204 s）；816 s 是 100 步实验值，且 25/100 未做 A/B | `config/pipelines.yaml`、`docs/HEALING_AUDIO_FINDINGS.md` |
| 音频资产池 | 已存在 `assets/audio/{bgm,sfx,ir}` + `manifest.json` 门禁；现有 4 条 SFX 是 **FFmpeg 程序化合成**，非模型生成 | `assets/audio/sfx/README.md` |

**不做**：Wan 2.2 升级（盘上只有 2.1 权重，`wan22_*` 是历史文件名；A14B 是 MoE 双专家，LoRA 与采样链都要重做）；下载 Krea2 / MOSS；改写历史 benchmark 脚本。

## 1. W1 · 探针（先打，再写代码）

**为什么必须先打**：现有唯一实测基线用的是 `er_sde`，而 ADR-033 禁用它；同时"画风参考图"这一用法**从未测过**。这两件事不验证就写路由，等于把两个未知叠进生产线。

- 输入：1 张已有写实成片 + 1 张水彩风格锚。**锚图直接复用 atlas 已评分 5.0 的 `atlas_29_watercolor_recipe_s42.png`**，不新生成（省约 200 s GPU），也不用网上扒的动画截图，权利干净且可复现。
- 四臂，同 seed、同画幅、16 步、CFG 1.0。**画幅不写死**：由 `--aspect` 决定，`auto` 保留源画幅零裁切，尺寸按 `--megapixels` 预算推导并对齐 /16。首轮实跑取 3:2 / 1344×896。

| 臂 | 条件 | 采样器 | 验证什么 |
| --- | --- | --- | --- |
| A | 单参考（仅原图）+ 水彩媒介词 | euler/simple | 合规采样器下媒介能不能换干净 |
| B | 双参考（原图 + 风格锚） | euler/simple | 画风参考是否真有增益 |
| C | `ReferenceMultiLatent` 单节点多图 | euler/simple | 能否替代手搓两级 ReferenceLatent |
| D | 原图 `er_sde` 对照 | er_sde/simple | 换采样器是否改变结论（受控例外，记录在案） |

- 另跑 1 张 i2i denoise 0.75 作反例对照，确认低幅路线确实换不了整幅媒介。
- 判据：姿态/构图锁定度、媒介纯度（真水彩 vs 套滤镜）、纸边留白可控性、面部是否崩坏。
- 产出：`experiments/journal_split/<run>/` 下 `cases.json`、逐图 prompt、联系表、`scores.csv`。**先看图板**，疑点才裁切细看。
- 预算：原估 5 张 × 约 150 s ≈ 13 min GPU。**实测推翻**：1.2 MP 下 A 538 s / B 637 s / E 258 s / D 403 s，4 臂约 31 min。旧基线 95–180 s 是 512×672 级别小图，不能外推到 1.2 MP。

**放行条件**：A/B/C 至少一臂在姿态锁定与媒介纯度上同时合格。全不合格则本方案停在探针，不进 W2。

### 1.1 实测结果（2026-12-03，run `20261203_p0` + `20261203_p0c`）

5 臂全部跑通。**审美评分仍全部留空，待人工放行**；以下是机制结论，不是评分。

| 臂 | 状态 | 耗时 | 机制结论 |
| --- | --- | --- | --- |
| A 单参考 + 媒介词 / euler | OK | 538 s | **整幅媒介换干净**，姿态/构图/身份锁定。不需要风格锚。 |
| B 双参考 / euler | OK | 637 s | 有效果但**内容泄漏**：锚图花丛替换了书架背景。 |
| C `ReferenceMultiLatent` | OK | 640 s | 与 B 视觉等价 → 该节点只是链式 `ReferenceLatent` 的封装，泄漏源于双参考本身，不是接线方式。 |
| E i2i denoise 0.75 | OK | 258 s | 反例成立：仍是照片，只染色毛衣 + 凭空生成一朵花，身份漂移。 |
| D `er_sde` 对照 | OK | 403 s | 与 A 近乎一致，1.2 MP 未崩。成功与采样器无关，换 euler 零损失。 |

- **API 序列化坑（已修）**：`ReferenceMultiLatent` 的 autogrow 输入在 API JSON 里必须写成点号嵌套键 `"images.image0"`，扁平 `"image0"` 会让节点收到空 dict 并报 `unexpected keyword argument 'image0'`。依据 `comfy_api/latest/_io.py:1219` 的 `expected_id in live_inputs` 判定（`expected_id` 带父级前缀）。`resolution` 则相反，用扁平字符串 `"keep resolution"` 是对的。
- **`ReferenceMultiLatent` 的 empty_latent = 首张参考图 latent × 0**，尺寸跟随参考图，不跟随请求尺寸。要指定画幅仍应用 A/B 的 `EmptyFlux2LatentImage` 路线。
- **纸边留白未证实**：A 上不明确；B/C 的纸感来自锚图内容，不是提示词学会的能力。
- 源图裁 3:2（top=4%）切掉了桌上摊开的书。正式批次按原生画幅出图或走左右分零裁切。

## 2. W2 · 采样器合规

- **W2a（本方案必须）**：新建的转绘工作流一律非 SDE；`workflows/flux3_i2i_api.json` 的 `er_sde` 改为 `euler`/`simple`。**已落地 2026-12-03。**
- 仍留 `er_sde` 的：`flux3_t2i_api.json`、`flux3_lora_t2i_api.json`、`flux3_dual_lora_t2i_api.json`、`flux3_inpaint_api.json`，以及 `produce.py` 的 flux3 t2i（AB 对比线）。**本方案不顺手动它们**，保持历史 AB 结论可复现；要改另开议题。
- **W2b（可选，需点头）**：在 `submit_workflow` 提交前加 `*_sde` 拦截，附 `--allow-sde` 显式逃生口并写入任务日志。
  - 代价：10 个历史 benchmark 脚本会在提交时被拒。这符合 ADR-033 的本意，但属于行为变更，**不默认执行**。
- **不改历史 benchmark 脚本**：它们记录的是当时真实参数，改了旧实验就不可复现。
- `produce.py` flux3 t2i 分支的 `er_sde`（AB 对比线）单独标记，本方案不顺手动它。

## 3. W3 · `--type journal_split` 路由

**P1 已落地 2026-12-03**，正式路线锁定 A 臂（单参考 + 纯媒介词 + euler/simple + `EmptyFlux2LatentImage`），B/C 双参考淘汰。

| 落点 | 内容 |
| --- | --- |
| `src/drama_studio/domain/style/journal_split.py` | 唯一几何/提示词/拼版实现，探针、生产路由、拼版 CLI 共用，防止三处漂移 |
| `workflows/flux3_style_transfer_api.json` | A 臂工作流，euler/simple，denoise 1.0，单 `ReferenceLatent` |
| `src/produce.py` | `--type journal_split` + `--image/--aspect/--megapixels/--crop-top/--crop-left/--layout/--target/--title/--watermark`；`produce_flux3_style_transfer()`；三件套 + provenance.json |
| `scripts/build_journal_split.py` | 零 GPU 重拼版：换排布/换标题/加胶片颗粒，复用 `apply_film_finish` |
| `tests/test_journal_split.py` | 13 项几何与拼版断言，全绿；全量 621 项通过 |
| `assets/fonts/font_manifest.json` | 新增 `FONT-HANDWRITING`（Patrick Hand，SIL OFL 1.1），SHA-256 校验 + OFL 正文，不系统安装 |

### 3.0 P1 首跑缺陷与修复（2026-12-03）

首次端到端两例**成品不合格**：风格半区仍是照片。数值核验（原图 vs 风格图）平均像素差仅 6.5–8.2/255，
边缘密度 8.36→8.73 / 9.86→10.01 基本不变，只有饱和度 +18——正是 E 臂 i2i 的失败特征，不是 A 臂媒介置换。

- **根因**：`_run_image_production()` 把编译好的媒介词写进局部 `prompt`，但 journal_split 分支调用
  `_run_journal_split()` 时没传下去，函数内读的是 `args.prompt`；只给 `--style` 时它是空串。
  单参考 latent + 空正向提示词 = Klein 原样重建参考照片。`provenance.json` 里 `"prompt": ""` 是铁证。
  **探针 A 臂结论不受影响，是路由接线的漏传。**
- **修复**：`_run_journal_split()` 显式接收 `prompt` 形参；provenance 记真实提示词；
  回归测试断言 `--style` only 时送出的提示词等于 `transfer_prompt(style)`。
- **第二个缺陷**：中文水印消失。Patrick Hand 无 CJK 字形，PIL 静默画空白，`by 喵星星` 只渲染出 `by`。
  改为混排：拉丁段 Patrick Hand、CJK 段思源黑体（`SourceHanSansCN-Regular.otf`，OFL 1.1，已在 manifest），
  共享基线。回归测试断言中文水印区域确有墨迹。
- **文件名冲突**（更早发现）：两例共用 stem 导致互相覆盖。已把 aspect/layout/target 编进文件名。
- 测试 15 项全绿；全量 623 项通过。

**修复后重跑实测（同 seed 137、同源图、水彩）**：

| 案例 | 耗时 | 平均像素差 | 边缘密度 原→风格 | 饱和度 原→风格 |
| --- | --- | --- | --- | --- |
| 3:4 上下分（裁 50%） | 660.7 s | 56.7 / 255 | 8.36 → 23.72 | 78 → 68 |
| 1:1 左右分（零裁切） | 528.8 s | 53.8 / 255 | 9.86 → 23.57 | 85 → 76 |

边缘密度近三倍 = 纸纹与笔触真实生成；饱和度下降而非上升，排除"套滤镜"。面部干净清透，无杂色斑块。
中文水印经混排后完整渲染。**审美评分仍留空，待人工放行。**

遗留观察：3:4 首图 100% 满幅、无纸边，水印压在画面上，浅色毛衣处对比度偏低；
1:1 轮换有 33% 纸边，标题与水印各占一条纸带，干净。首图水印位置待定。

面部约束已写进 `transfer_prompt()`：`The face is painted in clean translucent washes that keep the skin luminous, even and clear...`——正向措辞，符合蒸馏模型零负向提示词的规矩。

### 3.1 提示词构造（关键实现细节）

**不能直接复用 `ZImagePromptCompiler.compile()`**。已核实其 `pick()` 用 `override or fallback`，传空串会回落到注册表值，因此它**必然**输出 subject + scene + composition——那描述的是另一个人、另一个场景，会和参考图打架（探针已证实参考图的场景/构图占主导）。

正确做法：新增一个小函数，只取目标风格的 `medium_style` / `color_texture` / `constraints` 三维，拼上固定的转绘指令前缀。主体、场景、构图、光位全部交给参考图。

- 零负向提示词（Turbo/Klein 蒸馏特性），排除项写成正向语言。
- 不写 "keep everything unchanged" 这类冻结句——探针证明身份由参考图承担；姿态锁定靠参考图本身，不靠命令。

### 3.2 CLI

```
python src/produce.py image --project <id> --type journal_split \
  --image <写实原图> --style watercolor --seed 137 --async
```

- `--type` choices 增加 `journal_split`；`--image` 参数目前只有 video 子命令有，需给 image 子命令补上。
- `--style` 复用现有 atlas 风格 ID，**不写死水彩**，8 条已评分风格全部可选。
- 走现有 `_submit_production_workflow` / GPU 锁 / 任务台账，不另起调度。

### 3.3 三件套产出

每例输出到 `deliver/<project>/`（经 `output_location` 解析，零绝对路径）：

| 文件 | 内容 |
| --- | --- |
| `<id>_original.png` | 写实原图（裁切后） |
| `<id>_styled.png` | 转绘图 |
| `<id>_split.jpg` | 上下拼版成品，尺寸随选定画幅 |

### 3.4 拼版脚本

新建 `scripts/build_journal_split.py`，**复用** `generate_editorial_series.py` 的 `_load_fonts` / `_resolve_font` / `apply_film_finish` / `generate_magazine_prompt_card` / `build_contact_sheet`。只新写上下拼版与贴纸/手写标题叠加。

**画幅不写死（2026-12-03 修订）。** 原来固定 1536×2048 / 每半区 1536×1024 的做法作废，改为按源图实际画幅推荐、由人工选定：

- `--aspect auto` 保留源画幅、零裁切、零主体损失；`--aspect W:H` 显式裁切；`--crop-top` / `--crop-left` 控制裁切锚点；`--megapixels` 控制生成分辨率预算（对齐 /16）。
- `--recommend`（不占 GPU）对同一张源图算出全部候选画幅，输出**留白式对照图板** `aspect_options.jpg` + `aspect_options.md/csv`：保留源面积、生成尺寸、拼版尺寸、平台适配判断。瓦片故意不做等比裁切，否则要比较的形状差异本身就被裁没了。
- **保留面积不等于主体安全**：表里的百分比只说明裁掉多少画面，主体有没有被切必须看图板。原先那条"主体包围盒落在中心 66.7% 高度内"的自动闸门取消——没有可靠的人物检测就不假装能自动判定。
- **排布同样不写死**：`--layout stack`（上下）/ `side`（左右）/ `auto`。竖构图上下拼会过长，左右分屏是等价的一等选项，不是退路。`auto` 按 `--target` 卡片比例在两者间选更近的一个。
- **纸边画布**：`--target`（默认 3:4）决定成品卡片比例，拼版差额由米色纸边吸收，报告里给出图像填充率——填充率既是平台适配指标，也是手写标题的可用空间。
- **占屏比与填充率必须分开看**。信息流按宽度渲染，卡片面积 ∝ 1/比例：3:4 竖卡 = 100%，1:1 = 75%，4:3 = 56%，3:2 = 50%。**几何满幅不等于平台最优**——3:2 横卡左右分虽然 100% 满幅零裁切，首屏占屏只有竖卡一半。
- 选片规则：**首图走 3:4 竖版上下分屏**（源图裁 3:2，保留 50% 面积，先在 `aspect_options.jpg` 确认没切到人脸）；**1:1 方卡 / 4:3 横卡走左右分**，零裁切、纸边宽阔（33% / 10%），当第二张或轮换排版用，不当首图。
- 候选画幅取原生摄影/电影画幅，不是随手编的数：3:2（135 胶片 / 全画幅）、2:3（同画幅竖拍）、4:3（中画幅 GFX/X2D/645）、5:4（4×5 大画幅）、1:1（6×6）、2.39:1（变形宽银幕）、16:10 / 4:5 / 9:16（屏幕与社媒）。
- 分辨率仍按预算走（默认 1.2 MP），**整条链路避开 ADR-033 那条 5 min/张的 ESRGAN refine**。
- 手写英文字体是唯一真缺口：补 1 个 OFL（Caveat 或 Patrick Hand），走 `fetch_fonts.py` 的 manifest + SHA-256 规矩，不系统安装、不改字体文件。

## 4. W4 · 夜间 CPU 扩充环境音（与图批并行）

**理由不是"砍掉 13 分钟"**（生产本来就是 25 步）。真实理由是 **A750 单任务独占 GPU，CPU 音频可以完全并行白嫖**。

分两档，成本差两个数量级：

| 档 | 手段 | 单条成本 | 适用 |
| --- | --- | --- | --- |
| 快档 | `scripts/make_sfx.py` FFmpeg 程序化合成 | 秒级 | 风、雨、水、钟磬等可合成音 |
| 慢档 | Stable Audio Open 1.0，25 步，fp32 | 约 204 s | 咖啡馆低语、街噪、电车等有真实纹理的底噪 |

- 目标：对齐 8 个选题各配 1 条底噪（雨天书店 / 街头咖啡馆 / 银杏长椅 / 老式电车 / 花店木门 / 海边灯塔 / 午后烘焙店 / 黄昏天桥），慢档 8 条 ≈ **27 min CPU**，可与 GPU 图批完全重叠。
- **必须走门禁**：`audio_asset_entry.py` 算 SHA-256 + ffprobe 时长 → 人工审核后登记 `assets/audio/manifest.json`。`APPROVED` 只代表权利清晰，**听感未审的不得进成片**（现有 4 条 SFX 也都还是听感 PENDING）。
- 纯 CPU diffusion 一律 fp32（bf16 掉出 oneDNN 快路径，实测慢 414 倍）。
- **已完成 2026-12-03**：`scripts/expand_ambient_sfx.py`（复用 `run_music_evaluation.run_stable_audio_case`，不重写管线）。
  8/8 生成成功，全部登记 `status=PENDING` + `review_status=PENDING_HUMAN_REVIEW`——权利清晰但听感未审，
  **过不了人工试听就进不了成片**。WAV 落外部内容根，仓库只留 manifest 与 README。

### 4.1 实测（8 条 30 s / 44.1 kHz / 立体声 / 25 步 / CPU fp32）

| id | 选题 | 生成耗时 | 峰值 dBFS | RMS dBFS | 削波 |
| --- | --- | --- | --- | --- | --- |
| `amb_rainy_bookstore_30s` | 雨天书店 | 408 s | -4.6 | -30.8 | 0 |
| `amb_street_cafe_30s` | 街头咖啡馆 | 626 s | -3.3 | -30.9 | 0 |
| `amb_ginkgo_bench_30s` | 银杏长椅 | 305 s | -12.0 | -32.6 | 0 |
| `amb_vintage_tram_30s` | 老式电车 | 222 s | -5.7 | -29.2 | 0 |
| `amb_flower_shop_door_30s` | 花店木门 | 212 s | **0.0** | -33.9 | **0.004%** |
| `amb_seaside_lighthouse_30s` | 海边灯塔 | 222 s | -17.1 | -35.7 | 0 |
| `amb_afternoon_bakery_30s` | 午后烘焙店 | 261 s | -1.2 | -27.3 | 0 |
| `amb_dusk_footbridge_30s` | 黄昏天桥 | 243 s | -5.1 | -22.3 | 0 |

- 合计 **41.6 min CPU**（原估 27 min）。首两条 408/626 s 是与 GPU 图批争 CPU 的代价，
  之后稳定在 212–261 s，接近 204 s 基线。**并行仍然白嫖**：GPU 那段时间没有空转。
- 电平是客观测量的，**不是听感评分**。`amb_flower_shop_door_30s` 顶到 0 dBFS 且有 0.004% 满刻度样本，
  试听时重点听门声瞬态；`amb_dusk_footbridge_30s` RMS 偏高 8 dB，混音时注意相对电平。
- 日志：`experiments/ambient_sfx/20261203/generation.json`。

## 5. 阶段与预算

| 阶段 | 内容 | GPU | CPU |
| --- | --- | --- | --- |
| P0 | W1 探针 + 图板评审 | 实测 ~31 min（4 臂）+ C 补跑 | — |
| P1 | W2a + W3 路由 + 拼版脚本 + 手写体 | ~20 min（8 例单风格验证） | 字体下载 |
| P2 | 批量 8 例 × 选定风格 | 8 张 ≈ 20 min；32 张 ≈ 80 min | W4 并行 ~27 min |
| P3 | 可选：Krea2 颗粒 AB | 待定 | 需先核实 HF 权重与许可 |

长任务一律 `run_in_background`，提交后结束回合，靠完成通知恢复。每阶段结束落盘结果再换会话。

## 6. 未测项与风险

- **画风参考图是否有增益**：已测。有强影响，但是**内容泄漏**而非笔触迁移（B/C）。默认走 A 单参考；双参考只在明确想要锚图内容时用。
- **纸边留白能否靠参考图学会**：**未证实**。A 上不明确，B/C 的纸感来自锚图内容。P1 若要纸边，靠拼版脚本的画布留白，不靠模型。
- **换采样器是否改变探针结论**：已测，不改（D ≈ A）。
- **`er_sde` 的实际风险边界**：1.2 MP 下 D 臂正常完成，ADR-033 的崩溃发生在 2K+ refine。局部反证不足以推翻全局禁令；转绘链路一律 euler。
- **审美判定**：全部人工。评分不得由模型伪造，`reviewer=claude-visual-review` 只是待确认的初筛。

## 7. 目标画风更正（2026-12-03，用户参考图到位后）

用户给出四张参考成品，已落盘 `experiments/journal_split/reference/target_{4,5,6,7}.png`（1080×1440）。
**目标不是水彩**，是**钢笔线稿 + 印刷网点（halftone screentone）+ 低饱和淡彩**的日式插画：

- 黑色墨线勾轮廓，头发逐根画出，衣服排线阴影；背景化成规则圆点阵。
- **人物脸完全重画成插画**（画出来的眼睛、颊红笔触、简化鼻子），不保留照片级皮肤。
- 画面边缘羽化，网点淡出溶进米色纸，**没有硬矩形边界**。
- 纸面上有手绘贴纸（速写本 / 伞 / 水洼 / 书签 / 翻开的书 / 地图 / 咖啡渍收据）、
  彩色手写英文标题带下划线花体、右下 `by 喵星星 ✧`。

### 7.1 原判据作废

先前用"边缘密度涨 3 倍"推断"只是叠纹理不是重画"——**该推论错误**。实测参考的风格半区同样是
原图的约 3 倍（14.16→28.47 / 10.87→36.97 / 11.20→31.11 / 14.97→28.47）：墨线与网点必然制造高频。
**边缘密度分不出媒介真伪，不再作为判据。** 稳健的量化差是饱和度：参考风格半区 29–54，
水彩版输出 68–76，明显过艳。

### 7.2 几何是对的

参考成品 3:4，上下两半各 3:2 —— 与 `--aspect 3:2 --layout stack --target 3:4` 完全一致。
版式不改。参考的风格半区与原图并非像素级锁定（构图略放宽），说明允许更松的转绘。

### 7.3 已落地

| 落点 | 内容 |
| --- | --- |
| `config/z_image_styles.yaml` | 新增 46 号 `ink_halftone_wash`（category D）。库内 `manga_halftone` 是纯黑白、`risograph` 是双色，都不是目标 |
| `journal_split.transfer_prompt()` | 风格 `constraints` 自带 face 措辞时**不再追加**照片级护肤句——那句正好把脸往写实推 |
| `scripts/probe_ink_halftone.py` | 三臂探针：A 基础配方 / B +边缘溶纸 / C +溶纸+贴纸+手写标题。回答"纸边与贴纸能否交给模型"，失败则退回拼版层 |
| `tests/test_journal_split.py` | 新增插画脸措辞断言；全量 624 项通过 |

探针 run：`experiments/journal_split/20261203_ink/`，图板 `boards/ink_arms.jpg`（含参考瓦片）。
**审美评分仍留空，待人工放行。**

### 7.4 三臂实测（run `20261203_ink`，seed 137，1344×896 半区）

| 臂 | 耗时 | 风格半区亮度 | 饱和度 | 结论 |
| --- | --- | --- | --- | --- |
| 参考 target_5 | — | 149 | 54.2 | 基准 |
| A 基础配方 | 604.2 s | 155 | 62.5 | 墨线 + 网点 + 插画脸成立；硬矩形边；色调仍偏艳 |
| B +边缘溶纸 | 586.2 s | 185 | 56.5 | **溶纸成立**，网点向外淡出；但背景内容被一起吃掉 |
| C +溶纸+贴纸+标题 | 534.9 s | 187 | 50.2 | 溶纸 + 贴纸形状成立；**手写标题是乱码**；贴纸语义随机 |

- **纸边可以交给模型**（B/C），不必退回拼版羽化蒙版。色调也进入参考区间（50–57 vs 参考 54）。
- **代价：溶纸过度**。参考只让外缘溶掉、街景/书架仍可读；B/C 把整个背景化成抽象色块。
  下一轮要约束溶解范围，保住场景可读性。
- **手写标题必须走拼版层**：C 的标题是乱码，正是 CLAUDE.md 记录的"未锁定排版 → 乱码字母"失败模式。
  用 `--title` + Patrick Hand，不让模型写字。
- **贴纸语义随机**：C 给出红绿色块，与书店场景无关；参考是书签 / 翻开的书 / 伞，与内容相关。
  要么提示词点名具体物件，要么拼版贴。
- **脸仍偏半写实**，参考更 stylized（眼睛更大、线条更简）。这是下一条要推的轴。
- 脚本缺陷已修：`--arms` 曾按字符迭代导致 `KeyError: ','`；改为逗号分割，并加断点续跑（已存在的臂默认复用，`--force` 重跑）。

## 8. 不用大模型行不行？（2026-12-03，经典 NPR 对照实测）

用户提问："这个似乎是不是可以不用大模型啊，魔漫相机之类一键就出。"
不靠嘴答，写了 `scripts/classical_ink_halftone.py` 做零 GPU 基线，与 A 臂同图同几何同拼版。

**依赖零下载**：`runtime/ComfyUI/.venv` 已有 cv2 5.1.0（含 `stylization` / `ximgproc`）、
skimage 0.26.0、scipy 1.18.1、numpy 2.5.4。符合"复用优先"。

流水线全是几十年的成熟算子：`cv2.stylization` + 双边滤波 + k-means 色量化 → XDoG 墨线 →
AM 网点（45°、pitch 6）→ HSV 降饱和 + 暖纸提亮 → 随机羽化溶纸。

| 版本 | 耗时 | 亮度 | 饱和度 | 目视结论 |
| --- | --- | --- | --- | --- |
| 参考 target_5 | — | 149 | 54.2 | 基准 |
| cls v1（RGB 混网点） | 1.43 s | 129 | 15.0 | 近单色、发暗，废 |
| cls2（LAB 只压明度 + 中心保护） | 1.56 s | 127 | 81.2 | 有色了，但脸是色块糊的 |
| cls2_screen | 1.61 s | 119 | 93.3 | 更艳更脏 |
| 模型 A 臂 | 604.2 s | 155 | 62.5 | 墨线分级、头发逐根、脸重画成插画 |

图板：`experiments/journal_split/20261203_classical/boards/classical_v2_vs_model.jpg`。

**结论：约 400× 的速度差买不到同一件事。** 经典滤镜做的是"像素重映射"，
生成模型做的是"重新画一遍"。差距集中在三处，全是滤镜结构上做不到的：

1. **脸**。滤镜保留照片的解剖比例，只把皮肤压成色块 —— 出来是"糊掉的照片"，不是插画。
   参考图的眼睛是画出来的、鼻子只剩一根线，这需要语义级重绘。
2. **线条分级**。XDoG 对所有边缘一视同仁，头发丝、书脊、窗框同等权重，糊成一团。
   插画师会主动取舍：主体粗线、背景细线、纹理省略。这是决策，不是滤波。
3. **纸边**。`paper_mask` 只能按矩形距离羽化，出来是"撕边的矩形贴纸"；
   参考是沿着物体轮廓散开网点。B/C 臂证明模型能做对。

**魔漫相机不是同一个任务**：它是人脸检测 → 关键点 → 把用户五官套进预制卡通模板，
背景是模板自带的，不是你的场景。它从来没有重绘过你的书店。所以它快，也只能出模板脸。

**可省的部分已经省了，而且本来就没走模型**：网点、降饱和、纸边画布、拼版、
手写标题（Patrick Hand）、中文水印（思源黑体混排）、贴纸 —— 全部在
`journal_split.py` 拼版层，零 GPU、秒级、可复现。C 臂让模型写字出乱码，正是这条边界的反证。

**真正值得试的中间档**（未验证，不下结论）：AnimeGANv2 / White-box Cartoonization 这类
专用小 GAN，几十 MB、秒级推理，专门做"重绘"而非滤波，比 3.4 GB Klein 便宜两个数量级。
风险：只吃人脸/风景域，书店这种复杂室内可能崩；许可要逐个核实。**要不要试，等点头。**

### 7.5 D/E 臂实测（同 run，seed 137，标题/水印零 GPU 拼上）

| 臂 | 耗时 | 亮度 | 饱和度 | 结论 |
| --- | --- | --- | --- | --- |
| 参考 target_5 | — | 149 | 54.2 | 基准 |
| D 限定溶纸 + 插画脸 | 535.0 s | 161 | 60.3 | **溶纸范围收住了**：书架、窗框全程可读，只有外缘散成网点 |
| E D + 点名贴纸 + 纯画面留白 | 543.9 s | 165 | 56.6 | 贴纸语义对上了（翻开的书出现在右下），饱和度进入参考区间 |

图板 `boards/ink_DE_final.jpg`（含参考瓦片）。**审美评分仍留空，待人工放行。**

- **限定溶纸的措辞有效**：把 "the whole setting stays clearly readable right up to that fading edge"
  写进去，B/C 那种"背景被吃成抽象色块"消失。这条进正式配方。
- **点名贴纸有效**：C 给随机红绿色块，E 给翻开的书。贴纸要么点名，要么拼版贴。
- **插画脸推进了一档**：眼睛是画出来的、有颊红笔触，比 A/B/C 更接近参考。仍不如参考简练。
- **`PICTORIAL_MARGIN` 生效**：E 没有再自己写字，标题由拼版层 Patrick Hand 写入，无乱码。
- **剩余差距（未解决）**：
  1. 参考是含场景的中景，我们是特写 —— 这是源图裁切决定的，不是模型问题。
  2. 参考的墨线更硬、网点更密更规则；D/E 偏彩铅感，线条软。
  3. 参考左侧有整条纸边放标题和贴纸；我们只有外缘窄边，红色标题压在窗框上，对比度偏低。
     标题位置要么改到纸边（需要 `--target` 留更宽纸边），要么换深墨色。
