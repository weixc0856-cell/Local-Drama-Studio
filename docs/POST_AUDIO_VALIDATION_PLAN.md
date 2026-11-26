# Local-Drama-Studio · 后续落地演进方案：从模型测试到端到端工程交付

> 文档定位：接续《音频资产验收测试 V1.0》，作为项目从“单模型能力验证”转向“端到端工业化交付”的权威实施方案。  
> 目标硬件：Intel Core i7-13700K · 64GB DDR5 · Intel Arc A750 8GB VRAM。

---

## 一、 核心指导思想：砍掉虚浮矩阵，聚焦真实闭环

前期的测试已证明了 `Z-Image Turbo`、`Wan 14B`、`ACE-Step`、`Stable Audio` 等模型“能跑、能生成”。但正如质量审计指出的：**模型生成成功 $\ne$ 素材合格 $\ne$ 视频可用 $\ne$ 商业交付合格**。

受限于单张 **Intel Arc A750 8GB 显存** 的物理边界，我们坚决避免“38 风格 × 4 内容遍历”或“全量人声 Benchmark”等脱离实际的算力消耗，把后续工作收敛为三大硬核产出：
1. **通用的底层工具链**（课程与短剧双项目 100% 复用）；
2. **一条 15 秒“雨夜归途”端到端成片闭环**（全管线一键跑通）；
3. **机器可读的商业合规与技术质检凭证**（落实“可商用”承诺）。

---

## 二、 阶段排期与具体交付物矩阵

```
【当前】Phase 0: 等待当前生图 Phase 1 结束（后台 GPU 独占跑测中）
   ↓
【第 1 阶段】Phase 1: 音频双引擎验收测试 V1.0（轻量探测 + 质检）
   ↓
【第 2 阶段】Phase 2: 视听工业级通用工具链沉淀（混音 / 溯源 / 显存防 OOM）
   ↓
【第 3 阶段】Phase 3: 最小 15 秒“黄金样片”端到端交付（3 镜头标准切镜闭环）
   ↓
【第 4 阶段】Phase 4: 长镜头能力专项验证（原生 65/81 帧探针 + 尾帧递归拼接）
   ↓
【第 5 阶段】Phase 5: 盲测验收与工业基线冻结（人工评审看板 + 归档）
```

---

### Phase 1：音频双引擎验收测试 V1.0（接当前任务）

- **排期时机**：生图任务结束后，或在 CPU 资源充裕时随时执行（纯 CPU 推理，不抢 GPU 显存）。
- **具体执行**：
  1. 运行 `scripts/music_eval_runner.py probe`（仅测 M01_seed1 与 S01 两条校准耗时）。
  2. 串行调度 `scripts/music_eval_runner.py run-all`（生成其余 20 条样本）。
  3. 执行 `scripts/music_eval_runner.py qc-and-blind`（硬素质检、隔离坏片、生成盲听平衡集）。
- **具体交付产物**：
  - `studio_data/experiments/music_evaluation/reports/generation_log.csv`（真实耗时、采样率日志）
  - `studio_data/experiments/music_evaluation/reports/technical_qc.csv`（True Peak、响度、静音段硬素质检报告）
  - `studio_data/experiments/music_evaluation/blind/`（隐匿模型信息的盲听对比音频集）
  - 合格正式资产登记至 `assets/audio/manifest.json`，结论沉淀至 `docs/HEALING_AUDIO_FINDINGS.md`。

---

### Phase 2：视听工业级通用工具链沉淀（跨项目复用底座）

此阶段聚焦在短剧与技术课程开发中均可复用的基础工程模块，产出可以直接调用的自动化代码：

| 交付模块 | 源码与产出路径 | 核心功能与技术指标 | 解决的痛点 |
|---|---|---|---|
| **1. 自动 Ducking 混音引擎** | `scripts/auto_audio_master.py` | 1. 自动检测旁白轨能量；<br>2. 旁白出现时 BGM 动态平滑压低 12~14dB，结束后自然淡出恢复；<br>3. 满足项目响度门禁：对白 -16 LUFS，BGM -26 LUFS，True Peak $\le -1.5\text{ dBTP}$。 | 终结固定音量衰减导致的对白被掩盖或背景乐过轻问题。 |
| **2. 商业资产溯源系统** | `src/drama_studio/provenance.py`<br>`ASSET_PROVENANCE.json` | 自动抓取成片所用音频、图片、视频的模型权重 SHA-256、生成时间戳、提示词指纹与开源许可链接。 | 将 README 中口头“100% 可商用”落地为法务和商业合规可追溯的文件。 |
| **3. Arc A750 显存看门狗** | `src/drama_studio/application/operations/gpu_guard.py` | 基于文件锁与显存探测，在 `src/produce.py` 中强制互斥调度：Wan 14B 与 Z-Image 绝不同时常驻显存，显存占用 $>7.2\text{GB}$ 时自动触发排队重试。 | 彻底杜绝本地 8GB 显卡在长时间批量作业下的 OOM 和驱动重置。 |

---

### Phase 3：最小 15 秒“黄金样片”端到端交付（End-to-End Smoke Reel）

**这是检验系统生命力的核心里程碑。** 不搞复杂长片，用一个经典的 15 秒 3 镜头微短片《雨夜归途》（*Rainy Night Walk*）打通全链路：

```text
[镜头 1: 0~5s · 远景] 
  - 画面: 湿漉漉的雨夜街道，远处微弱路灯与水面反光
  - 资产: Z-Image Turbo 风格生成 -> Wan 14B I2V 运镜生成 -> Lanczos 2x 超分
  - 声音: S01 雨声与远雷环境音 + M01 治愈系钢琴前奏起势

[镜头 2: 5~10s · 中景]
  - 画面: 撑伞女性从雨幕中走来，在路口停下脚步
  - 资产: 保持角色特征 -> Wan 14B 运动生成 (32fps 光流插帧)
  - 声音: 湿地脚步声 Foley + 手机震动提示音

[镜头 3: 10~15s · 特写]
  - 画面: 窗边接听电话侧脸，神情由疲惫转为释然
  - 资产: 景深虚化特写镜头 -> Wan 14B 细腻微表情
  - 声音: VoxCPM2 中文旁白（自动触发 BGM 侧链压限 Ducking）-> 钢琴尾音自然收束 -> 画面黑场淡出
```

- **端到端最终交付物**：
  - `studio_data/deliver/golden_smoke_15s/final_2k_32fps.mp4`（成片母带：2K、32fps、48kHz 双声道、标准响度）
  - `studio_data/deliver/golden_smoke_15s/ASSET_PROVENANCE.json`（该成片的全要素溯源单）
  - `studio_data/deliver/golden_smoke_15s/timeline.json`（分镜、音轨、字幕多轨时间轴元数据）

---

### Phase 4：长镜头能力专项验证（Native 探针 + 尾帧递归拼接）

在 3 秒标准镜头跑通端到端闭环后，专项突破 4~8 秒的长镜头生产能力，仅测 3 个梯度样本：

| 测试用例 | 镜头场景 | 工程方法 | 目标时长 | 验证的核心标准 |
|---|---|---|---|---|
| **L01 · 原生极限探针** | 窗边接电话微表情特写 | 原生采样扩充至 **65 帧** (16fps) | 4.0 秒 | 1. A750 显存是否突破 7.5GB；<br>2. 第 3~4 秒人物面部/眼神是否变形漂移；<br>3. 耗时是否控制在 38 分钟内。 |
| **L02 · 缓动环境长镜头** | 雨夜空旷街道大远景 | 原生采样扩充至 **81 帧** (16fps) | 5.0 秒 | 1. 缓慢推镜头下水面反光与雨滴伪影检测；<br>2. 验证低频大远景空镜在长镜头下的高稳定性。 |
| **L03 · 尾帧拼接长镜头** | 人物打伞走近停下 | **两段 49 帧接续拼接**<br>(提取第 49 帧输入下一段) | 6.0 秒 | 1. 2~3 帧微淡入（Cross-Dissolve）接缝处是否有人物换脸感；<br>2. 步伐运动连贯性。 |

- **交付工具与产出**：
  - `scripts/stitch_chained_shots.py`（尾帧提取与自动化对齐平滑缝合脚本）
  - 3 个长镜头测试母带置于 `studio_data/experiments/long_shots/`
  - 结论沉淀至 `docs/WIDESCREEN_VIDEO_GENERATION_GUIDELINES.md`

---

### Phase 5：盲测验收与基线冻结

- **验收方式**：
  - 产出轻量 HTML 评审单页 `studio_data/deliver/golden_smoke_15s/review.html`（内嵌播放器、多音轨切换、波形图与人工 5 维打分框）。
  - 由人工针对以下 5 点完成终审勾选（严禁 AI 假装人工打审美分）：
    1. **视觉连贯性**：3 个镜头之间角色与影调是否违和？
    2. **动作物理性**：雨滴下落与雨伞运镜是否符合常理？
    3. **音画同步度**：脚步声、手机声是否咬合在对应画面动作点？
    4. **声音听感**：旁白进入时 BGM 避让是否自然？有无破音或数码刺耳感？
    5. **商业交付感**：是否具备可公开发布的视听完成度？
- **沉淀文档**：
  - 产出 `docs/END_TO_END_SMOKE_FINDINGS.md`，记录单卡全流程总耗时（如：锚图生成 36s + 视频生成 180s×3 + 超分插帧 120s + 混音 10s = 约 11 分钟）、硬件峰值资源与一次通过率。

---

## 三、 明确 WONTFIX / 挂起项清单（避免陷入算力黑洞）

1. **暂不执行 38 种风格的大规模交叉测试**：已建立 Atlas 配方，按需调用即可，不跑 152+ 张图的盲目遍历。
2. **暂不执行大规模 AI 歌唱人声 Benchmark**：短剧和技术视频的核心声音是“旁白 + BGM + SFX”，歌声属于小众补充。
3. **暂不引入第三方商业闭源 API**：坚持 100% 本地离线部署与 Apache/MIT/Community 许可合规。
