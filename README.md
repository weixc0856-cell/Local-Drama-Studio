# Local-Drama-Studio · Script-to-Film

面向全媒体（自媒体短视频、AI 电影短片、硬核技术科普）的**工业级本地全模态内容生产系统**：通过双引擎生图、14B 旗舰级视频生成、商业合规音频生成与多轨自动化混音，实现 100% 可商用变现的端到端自动化生产闭环。

> **唯一需求入口：[docs/PRD.md](docs/PRD.md)（SSOT）**  
> **文档索引：[docs/README.md](docs/README.md)** ｜ **横屏防糊指南：[docs/WIDESCREEN_VIDEO_GENERATION_GUIDELINES.md](docs/WIDESCREEN_VIDEO_GENERATION_GUIDELINES.md)** ｜ **决策记录：[docs/DECISIONS.md](docs/DECISIONS.md)**

---

## 一、 最新工业级技术栈

| 模块 | 职责与定位 | 生产引擎 / 核心技术 | 硬件调度策略 |
| :--- | :--- | :--- | :--- |
| **生图主引擎** | 写实人像、电影光影、情绪质感、东方美学 | **Z-Image Turbo**（阿里 6B 单流 DiT 蒸馏底模，8 步，CFG 1.0，**裸跑零 LoRA**） | Qwen3-4B 文本编码器常驻 CPU，Diffusion 跑在 Arc A750 |
| **生图副引擎** | 工业机械透视、气动流线图、多语种排版 | **FLUX.3 Klein**（16 步蒸馏底模，自动开启语义扩写防短词衰减） | Qwen3-VL-4B 编码器常驻 CPU，自动触发 SBS 对比图板 |
| **旗舰视频** | 电影级连续动态、物理光影与景深虚化 | **Wan 2.1 I2V 14B 480p**（GGUF Q4_K_M + LightX2V 6 步蒸馏 LoRA） | 64GB DDR5 内存分块交换（Block Swap），显存稳定 6.5GB |
| **视频后处理** | 2x 缩放与 32fps 插帧 | **FFmpeg Lanczos + minterpolate 双向光流** | 默认走 CPU。另见 [首帧、Wan 与后期接入计划](docs/COMFYUI_PIPELINE_UPGRADE.md) |
| **商业音频** | 环境拟音、现场录音质感（雨声/街噪/夜城底噪） | **Stable Audio Open 1.0**（Stability Community License，年入<$1M 免费商用） | 纯 CPU（AVX2/OpenMP），**float32**，上限 47s / 44.1kHz，与视频渲染零冲突 |
| **配乐与人声** | 管弦/氛围纯音乐，中文人声歌曲（人声**实测已出声、听感待人工**） | **ACE-Step 1.5 XL Turbo**（StepFun 5B DiT，**MIT / Apache 2.0 永久商用**） | 纯 CPU，**float32**，8 步；显式 bpm / 调性 / 拍号 |
| **中文旁白** | 逐句台词与故事讲述 | **VoxCPM2**（零样本克隆，48kHz，服务端口 50000） | 纯 CPU 调度 |
| **自动化混流** | 视听硬对齐、双轨音量动态加权均衡 | **FFmpeg 8.1 自动化多轨混音器**（BGM -16dB + SFX -10dB） | 脚本化秒级导出母带 |

---

## 二、 架构物理隔离设计

为确保 Git 代码仓轻量纯净与生产大文件的彻底解耦，系统建立了双根物理隔离架构：

```mermaid
flowchart TD
    subgraph Repo["开发管线仓 (./)"]
        CLI["统一生产入口 CLI<br><b>src/produce.py</b>"]
        CFG["路径与管线配置<br><b>config/*.yaml</b>"]
        WF["工作流模板库<br><b>workflows/*.json</b>"]
    end

    subgraph PhysicalRoot["物理内容产物根 (DRAMA_OUTPUT_ROOT - Git 彻底忽略)"]
        P1["<b>projects/</b><br>分镜脚本 / 结构化提示词清单"]
        P2["<b>build/</b><br>480P原始视频 / 关键帧 / 单轨音频 / 对比切片"]
        P3["<b>deliver/</b><br>最终成片 / 视听母带 / 已验收图集"]
        P4["<b>experiments/</b><br>试片 / 选角 / 测试拼版 / 评审记录"]
    end

    CLI --> CFG
    CLI --> WF
    CFG -->|"DRAMA_OUTPUT_ROOT 或本机路径配置"| PhysicalRoot
```

试片使用 `--draft --async`，同批任务共用 `--draft-run series/run`。
图片、提示词、工作流和复盘从 `experiments/YYYYMMDD-topic/` 查找。
验收交付存入 `deliver/<images|videos|audio|svg>/YYYYMMDD-topic/`。
`build/` 只保存可清理的中间件。运行 `python scripts/index_studio_outputs.py` 刷新产出导航。

本地 SQLite 目录索引保存产物路径、提示词、工作流关联和复盘文字。通过
`python scripts/studio_catalog.py rebuild` 刷新，或用
`python scripts/studio_catalog.py search "清冷" --area experiment` 查询。

---

## 三、 统一生产入口 CLI (`src/produce.py`)

系统提供了一站式生产入口，内置自动化场景路由与画幅保护策略：

```powershell
# 1. 检查产出根、ComfyUI 服务与模型状态
python src/produce.py status
$studio = (python -c "from drama_studio.paths import output_root; print(output_root())")
$anchor = Join-Path $studio 'deliver/demo01/anchor.png'

# 2. 直出 Z-Image 电影写实人像（写实人像、情绪短片自动走 Z-Image Turbo 裸跑）
python src/produce.py image --project demo01 --type portrait --prompt "A candid 35mm film portrait of a 25yo East Asian woman in rainy Tokyo, authentic skin pores, cinematic bokeh" --async

# 3. 双引擎比拼模式（工业风洞、机械结构、课件排版自动触发双跑，生成 2030x877 SBS 择优图板）
python src/produce.py image --project car01 --type industrial --prompt "Engineering cutaway diagram of a high-performance twin-turbo V8 engine, technical illustration, labeled components" --async

# 4. Wan 14B 视频端到端生产（内置 16:9 景别防糊保护 + 2K 超分 + 32fps 光流补帧 + 商业音频混流）
python src/produce.py video --project demo01 --image $anchor --aspect 16:9 --async

# 5. 用风格图谱配方出图（38 套配方，7 维度组合，零负面提示词）
python src/produce.py atlas list -c C
python src/produce.py image --project demo01 --type portrait --style editorial_fashion --subject "a 25yo East Asian woman" --async
```

### 异步提交与任务管理（Phase B）

生成任务默认前台阻塞，单张图约 200s、单条视频数分钟。加 `--async`（简写 `-a`）立即返回 `task_id`，随后用 `task` 子命令查询，不必挂着一个终端等：

```powershell
# 提交即返回，拿到 task_id
python src/produce.py image --project demo01 --type portrait --prompt "..." --async
python src/produce.py video --project demo01 --image $anchor --aspect 9:16 --async

# 查询：列表 / 状态 / 日志尾部 / 取消
python src/produce.py task list --limit 20
python src/produce.py task status <task_id>
python src/produce.py task log <task_id> --tail 50
python src/produce.py task cancel <task_id>
```

任务台账写在产物根 `tasks/`。任务目录不可写时提交报错，子进程不会启动。AI 工具侧的 `token_guard` 钩子会**拒绝**前台的 `image`/`video` 与 `atlas benchmark --live`，强制走 `--async` 或后台执行，避免长任务把上下文挂死。

### 试跑产物与回归

在工作台「风格与工作流」提交试跑后，到「作品档案」按实验批次查看成品、提示词和执行参数。成功任务的 ComfyUI 首帧副本和剩余渲染帧移入退役归档，失败任务保留现场供排查。

运行 `python -m pytest` 执行完整回归，覆盖 `tests/` 和 `literary_intelligence/tests/`。发布前将 `DRAMA_OUTPUT_ROOT` 指向独立临时目录。详见[多模态管线与落盘规则](docs/MEDIA_PIPELINES.md)。

临时产出根可用 `python scripts/make_ir.py --out assets/audio/ir/synthetic_hall_0.9s.wav` 生成混响夹具。需要覆盖字体渲染时，在同一产出根安装项目字体后再跑回归。

---

## 四、 核心生产策略与避坑指南

### 1. 16:9 横屏防糊守卫（Widescreen Guard）
* **底层成因**：Wan 14B 在 480P 规格下，16:9 垂直高度仅有 480 像素（Latent 垂直高度仅 30 Token）。若拍摄大远景/全身漫步，整张人脸在潜空间仅占 **2~3 个 Token**，解码必然糊成面具；
* **内置守卫**：当指定 `--aspect 16:9` 时，CLI 自动校验并注入好莱坞式**中近景胸像（Medium Close-up）与浅景深大光圈虚化**提示词，让人脸占画面垂直比例达 30% 以上（Latent Token 达 12+），确保横屏获得与竖屏一致的发丝与毛孔质感。完整规范见 [docs/WIDESCREEN_VIDEO_GENERATION_GUIDELINES.md](docs/WIDESCREEN_VIDEO_GENERATION_GUIDELINES.md)。

### 2. 静帧高清：默认封顶 2K，走 ESRGAN + refine（ADR-033）
* **只有三条路，别混为一谈**：Lanczos 纯插值（**零新增信息**）、ESRGAN + 低幅度 refine（**合成真细节**）、原生高分辨率重出（等于**重拍一张**，构图会变）。要"把这张图放大"，只有第二条成立；
* **默认 2K 封顶**：4K 实测 2138.5s/张 vs 2K 297.4s/张（**7.2 倍时间换 4 倍像素**），而 2K→4K 的观感增益明显小于锚图→2K；4K 臂皮肤还出现不均匀斑驳。按需启用，不作常规档；
* **收益看边缘性质，不看"写实还是平面"**（8 组风格 × 画幅实测）：
  - **硬边 + 高对比**（Swiss 排版、美妆微距、美食颗粒）→ 有收益，字形/颗粒被锐化得更干净；
  - **软渐变 + 大面积晕染**（新海诚云、水墨渗化）→ **有害**，渐变被当噪声重绘，硬化成块状甚至凭空多出物件。这类要高清就走**原生高分重拍**；
  - **小人脸也有可测收益**（发丝/睫毛/虹膜边缘），只是递减，不是零；
  - **含品牌标识的图必须复核字形**：luxury 的细密金色结形笔画被 refine 改写了，Swiss 的粗大字没有。不能默认无损；
* **禁用 XPU 上的 `*_sde` 采样器**：`BatchedBrownianTree.sort` 在 Intel XPU 上直接段错误崩掉 ComfyUI，生产统一用非 SDE 的 `dpmpp_2m` + `beta`；分块 VAE 即使是图像 VAE 也必须带 `temporal_size=64` / `temporal_overlap=8`；
* 完整对照数据见 [docs/Z_IMAGE_2K_4K_UPSCALE_FINDINGS.md](docs/Z_IMAGE_2K_4K_UPSCALE_FINDINGS.md)。

### 3. 纯 CPU 音频必须 float32
* **bf16 在本机 CPU 上比 fp32 慢约 414 倍**（1024³ matmul 实测 1262ms vs 3.05ms），因为 bf16 掉出 oneDNN 快路径。用 bf16 跑音频 diffusion 会表现为"任务卡死、零输出"；
* 规矩：**纯 CPU 的音频 diffusion 一律 `torch_dtype=torch.float32`**。改成 fp32 后同一条配乐 82.8s 完成；
* ACE-Step 需显式给 `bpm` / `keyscale` / `timesignature`；纯器乐用 `lyrics=""` + caption 里写 "instrumental"（**不是** `[inst]` 标记）；中文人声用 `vocal_language="zh"`；
* **成本与电平**：ACE-Step 42s 乐曲 82.8s、60s 中文人声 123.2s；Stable Audio 42s 环境声 100 步要 **816s**，且原始输出电平极低（RMS −50 dBFS），**必须归一化到 −16 LUFS 后才可用**；
* 详见 [docs/AUDIO_AND_LICENSING.md](docs/AUDIO_AND_LICENSING.md) 与 [docs/HEALING_AUDIO_FINDINGS.md](docs/HEALING_AUDIO_FINDINGS.md)。

### 4. 商业版权穿透与法律合规
* **严禁商用陷阱**：Meta MusicGen 与 HKUST YuE 2.0 均携带 `CC-BY-NC 4.0` 许可证，严禁用于带激励视频、付费课程与商单交付；
* **合规基石**：全管线仅挂载 **`Stable Audio Open 1.0`**（年收入 <$1M 免费商用）与 **`ACE-Step 1.5 XL`**（MIT / Apache 2.0），全流程 100% 具备商业变现资质。

---

## 五、 仓库目录规范

| 路径 | 属性 | 职责说明 |
| :--- | :---: | :--- |
| `src/produce.py` | 核心 | 统一生产调度 CLI（`status` / `image` / `video` / `atlas` / `task`，生成支持 `--async`） |
| `src/drama_studio/` | 核心 | Python 制作层领域模型（contracts / style / voice / motion / paths / operations） |
| `config/local-paths.yaml` | 本地 | 本地物理路径配置文件（由 Git 严格忽略，配置本地 output_root 与 model 路径） |
| `config/pipelines.yaml` | 规范 | 场景路由、双引擎比拼策略、Wan 14B 视频与商业音频配置 |
| `config/models.yaml` | 规范 | Canonical 外部模型清单与加载器映射 |
| `config/z_image_styles.yaml` | 规范 | Z-Image 风格图谱：38 套配方 × 7 维度，零负面提示词 |
| `scripts/` | 工具 | 实验与评测脚本、图板拼合、Token 审计；`scripts/hooks/` 为 Claude / Codex 的 token 守卫 |
| `workflows/` | 模版 | ComfyUI API 格式工作流（`z_image_turbo_api.json`, `flux3_klein_api.json`, `wan22_14b_i2v_api.json`） |
| `<DRAMA_OUTPUT_ROOT>/assets/` | 本机资产 | 配音参考音、配乐、音效和字体文件，登记表和许可证保存在源码仓 |
| `docs/` | 规范 | 架构决策 (ADR)、全维评测报告、横屏规范与拍摄指南 |

---

## 六、 实测结论索引

能力边界以实测为准，不以模型宣传为准。当前关键结论：

| 主题 | 结论文档 | 状态 |
| :--- | :--- | :---: |
| Z-Image 风格图谱与失败模式 | [Z_IMAGE_STYLE_FINDINGS.md](docs/Z_IMAGE_STYLE_FINDINGS.md) | 已验证 |
| 2K/4K 静帧放大路线与收益判据 | [Z_IMAGE_2K_4K_UPSCALE_FINDINGS.md](docs/Z_IMAGE_2K_4K_UPSCALE_FINDINGS.md) | 已验证 |
| 治愈系三车道（写实 / 2D / 2.5D） | [HEALING_STYLE_LANES_FINDINGS.md](docs/HEALING_STYLE_LANES_FINDINGS.md) | 待人工确认 |
| 治愈系配乐 / 人声 / 环境声 | [HEALING_AUDIO_FINDINGS.md](docs/HEALING_AUDIO_FINDINGS.md) | 待人工试听 |

> 风格配方与音频资产**须经人工确认后才固化**进 `config/z_image_styles.yaml` 与 `assets/audio/manifest.json`；评分一律人工录入，不由模型代填。
