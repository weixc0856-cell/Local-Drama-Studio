# Local-Drama-Studio 文档索引

> **唯一需求入口：[PRD.md](PRD.md)（Single Source of Truth）。** 产品定位、范围、需求编号与验收标准以 PRD 为准；其他文档只能解释、执行、验证或记录现状。  
> 文档状态口径：`DECISION`（已决策）、`PASS_VERIFIED`（有执行证据）、`PARTIAL`（部分验证）、`NOT_RUN`（未执行）、`PENDING_REVIEW`（等人工）。

---

## 1. 核心生产与架构文档

| 文档 | 内容与定位 | 状态 |
| :--- | :--- | :---: |
| [PRD.md](PRD.md) | 产品定位、范围、需求编号、验收标准（SSOT） | `DECISION` |
| [ENVIRONMENT.md](ENVIRONMENT.md) | 硬件/软件、双 venv、模型目录、端口、显存、双引擎与 Wan 14B 技术栈 | `DECISION` |
| [REPO_LAYOUT.md](REPO_LAYOUT.md) | 仓库 vs 产出根物理隔离、Junction 联接、DDD 分层、依赖规则 | `DECISION` |
| [产出目录与清理](PRODUCTION_GUIDE.md#产出目录与清理) | 正式交付、中间渲染和评审试片的目录边界 | `DECISION` |
| [WIDESCREEN_VIDEO_GENERATION_GUIDELINES.md](WIDESCREEN_VIDEO_GENERATION_GUIDELINES.md) | **16:9 横屏视频防糊工程规范**（潜空间 Token 载荷、景别控制、景深虚化） | `PASS_VERIFIED` |
| [PORTRAIT_PRODUCTION_SOP.md](PORTRAIT_PRODUCTION_SOP.md) | **人像全流程生产 SOP 标准**（Z-Image Turbo 裸跑原生肤质控制） | `PASS_VERIFIED` |
| [PORTRAIT_QA_CHECKLIST.md](PORTRAIT_QA_CHECKLIST.md) | 人像出图逐项验收清单 | `DECISION` |
| [Z_IMAGE_TURBO_DEPLOYMENT.md](Z_IMAGE_TURBO_DEPLOYMENT.md) | **阿里 Z-Image Turbo 部署与运行手册**（Qwen3-4B CPU 卸载，8步蒸馏） | `PASS_VERIFIED` |
| [Z_IMAGE_TURBO_STYLE_ATLAS.md](Z_IMAGE_TURBO_STYLE_ATLAS.md) | **Z-Image 视觉风格图谱**（46 套配方 / 75 条词典 / 零负面提示词 / 实测工作台，自动生成） | `DECISION` |
| [Z_IMAGE_STYLE_FINDINGS.md](Z_IMAGE_STYLE_FINDINGS.md) | **Z-Image 风格实测结论**（58 张实拍、五维评分、5 类失败模式与已验证修法、吞吐基线） | `PASS_VERIFIED` |
| [Z_IMAGE_2K_4K_UPSCALE_FINDINGS.md](Z_IMAGE_2K_4K_UPSCALE_FINDINGS.md) | **2K/4K 静帧放大实测结论**（五条路线对照、真细节 vs 空放大、8 组多风格扫描、XPU 禁用 SDE 采样器、分块 VAE 契约、提示词 JSON 转义） | `PASS_VERIFIED` |
| [COMFYUI_PIPELINE_UPGRADE.md](COMFYUI_PIPELINE_UPGRADE.md) | 姿态与深度预处理、Wan 视觉条件、RIFE 插帧和静帧超分的接入与验收 | `PARTIAL` |
| [VISUAL_PIPELINE_TEST_PLAN.md](VISUAL_PIPELINE_TEST_PLAN.md) | 本机模型、LoRA 与 Wan 盘点，人物参考、全速动作及 12 类 × 6 张的 Z-Image 验证矩阵 | `DECISION` |
| [HEALING_STYLE_LANES_FINDINGS.md](HEALING_STYLE_LANES_FINDINGS.md) | **治愈系三车道风格实测**（写实 / 2D / 2.5D 同内容对照、seed 稳定性、服装与背影提示词缺陷） | `PENDING_REVIEW` |
| [HEALING_AUDIO_FINDINGS.md](HEALING_AUDIO_FINDINGS.md) | **治愈系配乐/人声/环境声实测**（纯 CPU fp32、ACE-Step 显式 bpm/调性、带宽与电平测量；听感待人工） | `PENDING_REVIEW` |
| [GOTHIC_AGING_TEST_FINDINGS.md](GOTHIC_AGING_TEST_FINDINGS.md) | **哥特奇幻"真人化"单镜头可行性测试**（参考片 BV1FFyhzSE6y 逐镜头分析、photoreal+简化魔法微动效关键帧与视频实测、粒子呼吸幅度发现） | `PENDING_REVIEW` |
| [CONTENT_SPEC.md](CONTENT_SPEC.md) | 视觉/人物/声音/视频/字幕规范；内容包边界 | `DECISION` |
| [PRODUCTION_GUIDE.md](PRODUCTION_GUIDE.md) | 14 步流程、Script-to-Film 链路、配置与参数、失败降级 | `DECISION` |
| [FILM_PRODUCTION_GUIDE.md](FILM_PRODUCTION_GUIDE.md) | Script-to-Film 方法（分镜规划、连续性、剪辑时间轴） | `DECISION` |
| [VISUAL_STYLE.md](VISUAL_STYLE.md) | 风格引擎、Anti-Gloss 电影感生图铁律与三引擎路由策略（旧 23 套 Style Pack 已归档） | `DECISION` |
| [AUDIO_AND_LICENSING.md](AUDIO_AND_LICENSING.md) | 音频策略、**商业版权穿透台账**（Stable Audio / ACE-Step 100% 商用合规） | `PASS_VERIFIED` |
| [PHOTOGRAPHY_PORTRAIT_COMPOSITION_GUIDE.md](PHOTOGRAPHY_PORTRAIT_COMPOSITION_GUIDE.md) | 电影级构图、光位设计（伦勃朗光/蝴蝶光/侧逆光）与景深指南 | `DECISION` |
| [LORA_STYLE_GUIDE.md](LORA_STYLE_GUIDE.md) | FLUX.3 胶片与写实 LoRA 挂载阈值及防过拟合蜡化指南 | `DECISION` |
| [QUALITY_AND_METRICS.md](QUALITY_AND_METRICS.md) | 质量门、成本、平台指标、失败模式 | `DECISION` |
| [PLATFORM_PUBLISHING.md](PLATFORM_PUBLISHING.md) | 抖音/小红书母版、双画幅适配、发布清单 | `DECISION` |
| [ROADMAP.md](ROADMAP.md) | 冻结范围、已完成、能力边界 | `DECISION` |
| [DECISIONS.md](DECISIONS.md) | ADR-001…033（含产出物理隔离、双引擎路由、Wan 14B 封板、Token Economy 跨工具移植、静帧高清封顶 2K） | 记录 |
| [TOKEN_ECONOMY_PORT.md](TOKEN_ECONOMY_PORT.md) | **Token Economy 跨工具交接规格**（Codex / Antigravity 配置面、守卫可移植性、分期方案、计费口径） | `DECISION` |
| [TOKEN_ECONOMY_PORT_STATUS.md](TOKEN_ECONOMY_PORT_STATUS.md) | Codex 侧实施状态（阶段 A + B 均已落地，真实调用证据、hook 信任机制、fail-open 盲点） | `PASS_VERIFIED` |
| [PATREON_RETROSPECTIVE_UPGRADE_PLAN.md](PATREON_RETROSPECTIVE_UPGRADE_PLAN.md) | 往期资产画质升档三波排期（废弃 576×1024 旧基底） | `DECISION` |
| [MEDIA_PIPELINES.md](MEDIA_PIPELINES.md) | 多模态工作流登记、试跑与产物退役 | 实施指南 |
| [WALLPAPER_2K_4K_TEST_PLAN.md](WALLPAPER_2K_4K_TEST_PLAN.md) | 2K/4K 壁纸管线、双轨修脸（`FD-Q`/`FD-Z`/`4K-V2`）、`4K-S1` 与 `wan_D` 验证矩阵 | `PASS_VERIFIED` |
| [IMAGE_STYLE_BENCHMARK.md](IMAGE_STYLE_BENCHMARK.md) | 230 风格大基线测试方案（与 [Phase 1 交付](IMAGE_STYLE_BENCHMARK_PHASE1_DELIVERY.md) 配套） | `PASS_VERIFIED` |
| [VISUAL_STYLE_RANGE_BENCHMARK.md](VISUAL_STYLE_RANGE_BENCHMARK.md) | 视觉风格谱系评测方案（结论见 [VISUAL_STYLE_RANGE_FINDINGS.md](VISUAL_STYLE_RANGE_FINDINGS.md)） | `PASS_VERIFIED` |
| [PIPELINE_STABILITY_2026-12-02.md](PIPELINE_STABILITY_2026-12-02.md) | 管线稳定性治理与交付校验记录 | `PASS_VERIFIED` |
| [MEDIA_PIPELINE_RESET.md](MEDIA_PIPELINE_RESET.md) | 媒体管线与模型资产复位记录 | `DECISION` |
| [JOURNAL_SPLIT_PLAN.md](JOURNAL_SPLIT_PLAN.md) | 手账分屏（`journal_split`）方案（已落地至 `src/produce.py`） | `PASS_VERIFIED` |
| [POST_AUDIO_VALIDATION_PLAN.md](POST_AUDIO_VALIDATION_PLAN.md) | 音频后处理与溯源校验计划（已落地至 `provenance.py`/`gpu_guard.py`） | `PASS_VERIFIED` |
| [literary_intelligence/L1_SPEC.md](literary_intelligence/L1_SPEC.md) | 文学智能 L1 五轮研究规格（另见 [RISKS.md](literary_intelligence/RISKS.md)、[TOOL_MATRIX.md](literary_intelligence/TOOL_MATRIX.md)） | `DECISION` |
| [GUIDE.md](GUIDE.md) | 启动/关闭、统一 CLI (`src/produce.py`)、开发测试排障 | `DECISION` |

---

## 2. 生产阅读路径

1. **新人接手与架构认知**：PRD $\rightarrow$ ENVIRONMENT $\rightarrow$ REPO_LAYOUT $\rightarrow$ DECISIONS
2. **生图与视频实操**：
   - 电影级人像直出：PORTRAIT_PRODUCTION_SOP $\rightarrow$ Z_IMAGE_TURBO_DEPLOYMENT
   - 16:9 横屏电影级短片：WIDESCREEN_VIDEO_GENERATION_GUIDELINES
   - 人物定版、武戏和跨题材试片：[视觉管线测试计划](VISUAL_PIPELINE_TEST_PLAN.md)
   - 工业/机械/海报双引擎比拼：`src/produce.py image --type industrial`
   - 静帧高清放大（封顶 2K）：Z_IMAGE_2K_4K_UPSCALE_FINDINGS $\rightarrow$ DECISIONS ADR-033
   - 长任务提交与查询：GUIDE §3（`--async` + `task list|status|log|cancel`）
3. **商业化发布与版权安全**：AUDIO_AND_LICENSING $\rightarrow$ PLATFORM_PUBLISHING

---

## 3. 文档规则

- 一份事实只在一处维护；其他文档链接过去，不复制。
- 状态必须跟证据走：没有执行日志/产物路径的结论不得写 `PASS_VERIFIED`。
- 历史材料归档到 `<DRAMA_OUTPUT_ROOT>/archive/docs\<date>\`，仓库只留 [ARCHIVE.md](ARCHIVE.md) 索引。
- 文档中的命令以当前统一 CLI（`src/produce.py`）和产出根（`<DRAMA_OUTPUT_ROOT>/`）为准。
