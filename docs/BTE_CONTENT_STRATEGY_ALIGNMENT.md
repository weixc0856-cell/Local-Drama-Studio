# Local-Drama-Studio · 业务上游战略对齐指南：Business · Technology · Economics (BTE)

> **全局上游战略文献**：[`D:/EngineeringTransition/BUSINESS_TECHNOLOGY_ECONOMICS_STRATEGY.md`](file:///D:/EngineeringTransition/BUSINESS_TECHNOLOGY_ECONOMICS_STRATEGY.md)  
> **仓库定位升级**：从“泛 AI 短剧制作系统”正式升级为**“商业·技术·经济 (BTE) 工业级视听生产引擎”**。

---

## 一、 为什么这个战略是 Local-Drama-Studio 的核心方向？

在最新顶层设计中，创作者确立了 **Business · Technology · Economics (BTE)** 的独立商业内容品牌，以十年工业工程系统思维为核心差异化视角。

本仓库 **Local-Drama-Studio** 在整体商业闭环中不再做自娱自乐的纯纯情绪短剧，而是承担**“工业级制片车间与视觉渲染工厂”**的战略职责：

```
【CourseWorkspace】(研究大脑)
  - 选题策划、财报梳理 (SEC/FRED/NBER)、事实核查、长文与脚本架构
       │
       ▼ (输出剧本结构、画面提示词与音效时间轴)
【Local-Drama-Studio】(视觉与音频工厂)
  - 工业机械截面图与气动流线 (FLUX.3 Klein 双引擎对比)
  - 历史商业博弈场景与人物冲突还原 (Z-Image Turbo)
  - 动态长镜头与微表情视频生成 (Wan 2.2-14B)
  - 严肃商业配乐与动态 Ducking 侧链压限混音 (ACE-Step + FFmpeg)
       │
       ▼ (输出成片)
【双频道发布矩阵】
  - 60~120 秒独立商业短视频 (流量入口)
  - 8~20 分钟深度商业技术纪录片 (信任沉淀)
```

---

## 二、 对 Local-Drama-Studio 视听管线的具体需求规范

### 1. 图像管线（Dual Engine Routing）
- **工业机械与数据排版**：强制路由至 `flux3_klein`（或双引擎 AB Compare），用于生产芯片显微图、汽车动力总成截面、气流轨迹与双语技术图表。
- **商业人物与历史场景还原**：强制路由至 `z_image_turbo`，利用其零 LoRA 真实毛孔质感，还原董事会交锋、雨夜工厂、复古交易厅等叙事镜头。

### 2. 视频管线（Wan 14B 480P/720P 电影级）
- 严格遵循 [`docs/WIDESCREEN_VIDEO_GENERATION_GUIDELINES.md`](WIDESCREEN_VIDEO_GENERATION_GUIDELINES.md)：
  - 横屏 16:9 必须采用中近景特写与大光圈背景虚化，避免 token 稀释。
  - 3 秒标准镜头为主，长镜头（5~8s）采用原生 65 帧探针或尾帧拼接。

### 3. 音频与混音管线（广播级母带标准）
- **背景音乐**：采用 `ACE-Step 1.5 XL Turbo` 生产结构明确、情绪克制的管弦或脉冲电子配乐。
- **音效设计**：`Stable Audio Open 1.0` 负责微弱环境底噪（雨声、机房白噪音）与关键数据动画过渡瞬态（Riser / Hit）。
- **混音后处理**：强制挂载自动 Ducking 侧链压限，保证旁白清晰可辨（-16 LUFS 门禁），母带 True Peak $\le -1.5\text{ dBTP}$。

### 4. 商业许可与资产溯源
- 所有正式交付视频必须配套生成 `ASSET_PROVENANCE.json`，确保商业视频无版权纠纷风险。

---

## 三、 首批对接的 10 个商业技术实战题目

Local-Drama-Studio 将优先支持以下 10 个 BTE 核心选题的视听素材渲染：
1. 《为什么电影院爆米花这么贵？》（价格歧视与两部收费制）
2. 《为什么诺基亚失去了智能手机时代？》（颠覆式创新与组织惯性）
3. 《为什么英伟达能维持 75%+ 的恐怖毛利率？》（CUDA 软件生态飞轮与网络效应）
4. 《为什么航空公司绝不愿意统一机票价格？》（高峰负荷动态定价）
5. 《为什么台积电能卡住全球芯片供应链的脖子？》（规模经济与沉没成本）
6. 《为什么廉价航空票价这么低却还能赚钱？》（成本结构拆解）
7. 《为什么 AI 越来越聪明，算力成本却不降反升？》（Jevons 悖论）
8. 《为什么汽车价格战打响后，所有人都停不下来？》（重资产产能与边际贡献博弈）
9. 《为什么一家公司营收大涨 50%，现金流却濒临枯竭？》（权责发生制 vs 现金流）
10. 《为什么技术绝对领先的产品，往往在商业上惨败？》（路径依赖与互补品网络）
