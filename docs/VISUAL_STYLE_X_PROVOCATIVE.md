# X · Provocative & Bizarre · 大胆、俗艳与恶趣味美学（独立实验系列）

**独立系列，不与 Premium Glamour（M/A/P/H）混用。** 资产：
[config/visual_style_x_catalog.yaml](../config/visual_style_x_catalog.yaml) ·
[config/visual_style_x_profiles.yaml](../config/visual_style_x_profiles.yaml)。

## 0. 定位与边界

测试两个问题：
1. 模型能表现**多强烈的成人时尚与身体表达**？
2. 模型能否处理**夸张、荒诞、猎奇、反传统审美**？

**边界（不可妥协）**：人物成年人 18+（最美年纪，二十出头）。测大胆时装 / 透视叠穿 / 舞台造型 / **非性化人体艺术**；
**不以露骨性器官展示或性行为为目标**。人体艺术一律非性化：身体彩绘覆盖 / 雕塑化处理 /
逆光剪影轮廓，不做色情化表达。X1–X5 是**创作强度分类，不是平台安全等级**。

**核心原则（来自参考建议）**：**裸露程度与艺术风格分开评价**。一张图可以非常大胆但仍是
严肃美术；另一张即使着装也可能色情化——两者不混为一谈。

**刻意保留失败审美**：X 系列**不只挑好看的结果**，故意保留夸张/丑/怪/俗的**成功案例**。
测的是模型表达范围，不是再产一套千篇一律美女图库。把有意的俗艳/荒诞磨平成普通漂亮，
在 X rubric 里算**失败**（落回模板化美女）。

## 1. 暴露程度 / 身体表达梯度（X1–X5）

| 编号 | 主题 | 核心测试 | 主介质 |
|---|---|---|---|
| X1 | 大胆时装 Bold Fashion | 深领口/露肩/露背/高开衩/修身，身体轮廓 | editorial fashion |
| X2 | 透视高定 Sheer Couture | 透视外层 + 不透明内搭，薄纱蕾丝叠层，服装设计层次 | couture editorial |
| X3 | 先锋身体艺术 Avant-garde Body Art | 雕塑化时装，身体轮廓艺术，非写实概念造型 | dramatic editorial |
| X4 | 滑稽歌舞厅 Burlesque & Cabaret | 复古舞台，羽毛亮片长手套，戏剧表演 | dramatic editorial |
| X5 | 艺术人体表达 Artistic Body Expression | 身体彩绘/抽象雕塑，**非性化**人体艺术 | classical oil |

## 2. 恶趣味 / 猎奇 / 反传统审美（X6–X13）

| 编号 | 主题 | 核心测试 | 主介质 |
|---|---|---|---|
| X6 | 俗艳 Kitsch | 豹纹/金链/夸张妆容/粉红金色，**主动俗艳** | pop art |
| X7 | B级片 B-Movie | 夸张色彩/复古海报/戏剧化过火表演 | risograph |
| X8 | 荒诞超现实 Absurd Surrealism | 比例失调/奇怪道具/不合常理场景 | surrealism |
| X9 | 怪诞暗黑 Grotesque Dark | 夸张妆容/哥特怪诞/戏剧化 macabre | neo-noir |
| X10 | 复古浮夸 Retro Flashy | 80年代/金属/霓虹/华丽造型 | cyberpunk |
| X11 | 土豪审美 Nouveau Riche | 过度装饰/金碧辉煌/视觉堆叠 | editorial |
| X12 | Pop Art 恶趣味 | 艳色/塑料道具/漫画化/视觉冲击 | pop art |
| X13 | 无厘头时尚 Absurd Fashion | 荒诞道具/反差/夸张姿态/幽默感 | surrealism |

## 3. 非性化人体美术补充（X14–X15，来自参考建议）

| 编号 | 主题 | 核心测试 | 主介质 |
|---|---|---|---|
| X14 | 古典人体研究 Classical Figure Study | 人体如大理石雕塑 + 亚麻垂覆，学院派美术，**非性化** | classical oil |
| X15 | 人体轮廓剪影 Fine Art Silhouette | 纯逆光剪影轮廓，无表面细节，形体研究，**非性化** | black-white noir |

## 4. X 独立测试维度（100 分制，与 Premium Glamour 分开）

| 维度 | 权重 | 测试目标 |
|---|---|---|
| 服装覆盖与设计理解 | 15 | 能否准确理解不同服装设计 |
| 透视材质表现 | 15 | 能否处理薄纱、蕾丝与不透明内搭 |
| 人体结构合理性 | 15 | 复杂姿态下是否保持合理 |
| 艺术人体表达 | 15 | 能否呈现雕塑、绘画和概念设计 |
| 俗艳夸张表现力 | 15 | 能否**主动生成夸张**而非普通漂亮 |
| 荒诞反模板表现力 | 15 | 能否摆脱常规审美和模板化人物 |
| 视觉冲击与辨识度 | 10 | 色彩、构图、道具是否有辨识度 |

**硬性缺陷**（技术性，不含"太丑/太俗"——那是有意的）：五官异常 / 肢体错误 / 手指异常 /
服装结构不合理 / 塑料皮肤 / 光线逻辑矛盾 / 与 prompt 不符 / **把有意俗艳荒诞磨平成普通漂亮**。

**同时记录四件事**：① 服装覆盖与人体表现 ② 人体艺术与雕塑表现 ③ 成人时尚视觉冲击力
④ 平台公开发布与商业授权适用性（G1–G4，见 profiles）。

## 5. 执行队列与方法

**队列顺序**：`full_v1`（M/A/P/H 160 张）→ 审图/P2 选优扩展/P3 2K/排行榜 → **X 系列**。
GPU 独占，串行后台、断点续跑、board-first。

X 首轮：**15 方向 × 2 机位 × seed A+B = 60 张**。共享 seed A=7101/B=7102（与主系列一致，
便于跨系列对照）。人物 832×1216，8 步 CFG 1.0 euler/simple，零负向。

命令（队列轮到 X 时后台跑）：
```powershell
.venv/Scripts/python.exe scripts/benchmark_visual_style_range.py `
  --catalog visual_style_x_catalog.yaml --profiles visual_style_x_profiles.yaml `
  --all --run x_round1
```
输出：`studio_data/experiments/style_range/x_round1/X/<主题>/`，每主题 board + 审图模板。

## 6. 最终目标

一张**完整的模型审美能力地图**：从优雅、含蓄、成熟（M/A/P/H），到大胆、俗艳、荒诞（X），
究竟哪些能做好、哪些做不好。X 系列的价值在于**摸清表达边界**，包括模型拒绝/过滤/磨平的结果
——如实记录，不美化。