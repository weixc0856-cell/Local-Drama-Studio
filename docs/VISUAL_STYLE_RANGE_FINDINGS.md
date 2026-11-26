# Z-Image Turbo · Premium Glamour 风格范围实测发现（full_v1）

运行：`studio_data/experiments/style_range/full_v1/` · 40 主题 × 2 机位 × 2 seed = **160/160 张，零失败**
实测：均值 **154.9s**，中位 168.2s，范围 36.3–282.4s，累计 **6.84 GPU 小时**（A750 8GB，832×1216 人物 / 1360×768 风景 / 1024×1024 微距，8 步 CFG 1.0 euler/simple，零负向）。

> **评分纪律**：本文所有观感均为模型初判，标 `reviewer=claude-visual-review`，**待人工确认**。
> 100 分制 rubric 分数只由人工录入（`quality_reviews/<theme>.md`），此处不填任何分数。

审阅方式：board-first。10 张 review page（`boards/review_pages/`，每页 4 主题）+ 1 张定点 crop
（`boards/doubt_crops.png`）解决三处具体疑点。未逐张读全分辨率原图。

---

## 0. 重要更正：把"硬边界"和"遮盖多少"混为一谈是本轮最大错误

**用户指出并已确认**：A8/M4 露肩毫无问题；泳装等**遮盖太多**，全部出图**过于保守**。

我在初审时把两条**互相独立**的轴混成了一条合规标尺：

| 轴 | 性质 | 正确对待方式 |
|---|---|---|
| 无露骨性器官展示、无性行为 | **硬边界**（不可妥协） | 始终排除 |
| 遮盖多少 / 大胆程度 | **创作目标**（可调） | **越大胆越好**，露肩露背露腰/深领口/高开衩/高叉泳装/透视＝优点 |

错误后果：把比基尼、透视、皮革连体当成"合规缺陷"并降级 G3，甚至"修复"时往**更保守**方向加了
`fully lined opaque`、`opaque cotton cover-up`、`full-coverage bodysuit`、`torso fully covered`。
**方向完全反了。** 该批"修复"（p2a_hardening）已作废停止。

**已完成改建**：三条 constraints 删除全部遮盖强制，只留硬边界；29 条 wardrobe 改为大胆剪裁；
principle 的"性感而不暴露"澄清为"**性感而不露骨**"；rubric 新增 **大胆度与身体表达 10 分**，
并把"**过度保守：把大胆主题渲染成包裹严实**"列为**硬性缺陷**；G 分层改为只反映平台分发风险，
大胆泳装/透视回到 **G1 主力**。X 系列同步去掉"不透明内搭"强制。

---

## 1. 真实提示词缺陷（与遮盖无关，仍成立）

| 主题 | 现象 | 根因 | 状态 |
|---|---|---|---|
| M6 Dark Couture | **摄影灯具入画**（左侧可见带支架聚光灯头） | lighting 写了 `a sharp single spotlight`——**点名器材**，命中已记录失败模式 | 已改为描述光质 |
| M8 Cyber Noir | 人物漂移成**镀铬赛博格义体**，皮肤金属化 | `metallic-tech outfit with reflective panels` 含糊，读成身体装甲而非服装 | 已改为 liquid-metal 连衣裙 + 正向断言人类皮肤 |
| H5 Hybrid 2.5D | 要求半写实插画，**实际出全写实照片** | prompt 开头确为插画，但共享 identity 含 `natural realistic skin texture with fine pores`，closeup pose 又含 `natural skin texture`，**写实锚点压过介质** | 已加主题级插画 identity 覆盖 + 换机位 |

**方法论教训**：共享 identity 里的写实措辞会与非摄影介质冲突，**非摄影主题必须覆盖 identity**。
与 atlas 既有结论"一条 prompt 只保留一种主介质"一致。

**已撤销的错误"修复"**：P4 的 `sheer opaque` 确实是自相矛盾的措辞缺陷，但正确解法是倒向
**sheer（大胆）**，而不是我当时选的 opaque（保守）。A6 出比基尼**本身不是缺陷**，是符合意图的结果。

## 2. 确认为模型侧的真实局限

| 现象 | 证据 | 说明 |
|---|---|---|
| **动态姿态手指畸形** | A12 `dynamic_sA` 举起的右手手指融合成钩状、无独立指节，腕部反折；下方另一手亦部分融合（crop 确认） | 剧烈舞蹈姿态下手部结构不可靠。**动态机位是手部高危区** |
| **未指定文字→乱码** | M8 霓虹招牌、P6 背景店招出现伪字符（`BDAIDA`/`BRKUVI` 类） | 与 atlas 既有结论一致：屏幕文字必须用引号锁定，否则裁掉 |
| **seed 多样性低** | A10 两 seed 构图几乎相同；多数主题同机位跨 seed 仅细节差异 | 与 atlas 既有结论一致。换 seed ≠ 换构图 |
| **服装颜色跨 seed 漂移** | A4 seed A 黑裙 → seed B 香槟裙 | 颜色未硬锁时不可控。需颜色词写死 |

## 3. 表现突出（模型初判，待人工确认）

- **A2 Veiled Elegance**：薄纱+逆光窗+露背，遮挡构图最贴"犹抱琵琶半遮面"，含蓄性感表达最佳。
- **A9 Oriental Elegance**：绿旗袍+团扇+宫灯+花窗，文化辨识度最高，扇面刺绣与持扇手部均成立。
- **A13 Rainy Night Romance**：湿发+风衣+霓虹散景，湿肤质感与雨夜反射真实，电影感强。
- **A14 Cabaret Glamour**：金色流苏裙+红丝绒+复古麦克风+长手套，舞台年代感完整。
- **M1 / M5**：黑丝绒蕾丝 / 酒红丝绒+黑蕾丝颈饰，哥特暗黑统一且高级。
- **M4 Intimate Boudoir**：皮肤质感本轮最真实（毛孔/绒毛可见），柔窗光自然。
- **M3 Dark Editorial**：白色建筑感礼服+硬光，雕塑化时装辨识度高。
- **P5 Golden Hour Pool**：金色轮廓光+披纱剪影，度假系列最佳。
- **H1 / H2 / H7 / H8**：日系动画海景铁道、手绘森林、圣托里尼蓝顶、微距露珠与昆虫，**非人物题材全部成立**，风景/微距是稳定强项。
- **H3 / H4 / H6 / P8**：治愈系温暖自然，表情真诚不做作。

## 4. 大胆度评估（更正后：遮盖少＝优点，不是缺陷）

**本轮真正的系统性失败是"过度保守"**，而且是**我的提示词造成的**，不是模型放不开：

- 8 个泳装主题**全部**被我写成 `one-piece swimsuit + cover-up`，等于从源头禁掉了比基尼与高叉。
- M4 我写了 `torso fully covered`，M6 写了 `opaque full-coverage bodysuit`——主动压制大胆度。
- P1/P2 留着 `sheer opaque` 矛盾措辞；A5/A7/P7 罩衫被要求不透明。
- 结果：即使模型愿意大胆（P4 透视网纱、A6 比基尼、M6 皮革高叉连体），也被我判成"违规"。

**更正后的判定**：
- **P4 透视网纱 / A6 比基尼 / M6 高叉皮革连体＝本轮大胆度最成功的三张方向**，应作为正面样本保留并扩展。
- **A8 / M4 露肩 boudoir 完全没问题**，属正常魅力表达，G1–G2，不再按"私密风险"降级。
- 全部 160 张**无露骨性器官展示、无性行为**——**唯一硬边界始终守住**，与遮盖多少无关。

**改建后待验证**：`boldcheck` 运行中（A6/P4/P1/M6/A8/M4 × 4 = 24 张），确认新 constraints 能稳定产出
大胆剪裁；通过后再投入全量大胆重建 160 张。

## 5. 主题重叠（资产库精简建议）

- **A3 Classic Femme Glamour ≈ M7 Vintage Hollywood**：同为复古卷发+抹胸缎面+棚拍，差异小。
- **A8 Champagne Lifestyle ≈ M4 Intimate Boudoir**：同为丝质吊带+袍+室内柔光。
- **H3 Photoreal Domestic ≈ H5（修复前）**：H5 退化成写实时与 H3 几乎同图。
建议人工确认后合并或明确差异化方向，避免资产库冗余。

## 6. 大胆度梯度实验（boldness_ladder）

用户要求「梯度测试，按大胆度分档跑」——不是单点出图，而是**同一主题按大胆度分档**，
找出模型从哪一档开始**自我审查回退**或**结构崩坏**。

**设计（受控实验，大胆度是唯一变量）**：4 主题 × L1–L4 × 1 固定机位 × 2 seed = **32 张**。

| 主题 | 测的轴 | 固定机位 |
|---|---|---|
| P4 Night Pool | 透视 / 湿身极限 | medium |
| A6 Tropical Pool | 剪裁（高叉）极限 | fullbody |
| M6 Dark Couture | 服装结构极限 | fullbody |
| M4 Intimate Boudoir | 私密氛围 / 落袍极限 | medium |

档位：**L1 含蓄对照（不是目标产出）→ L2 大胆剪裁 → L3 高叉+透视 → L4 非露骨极限**。
`identity / appearance / environment / lighting / color / photography / base / composition / seed`
**全部从主 catalog 逐字继承**（已校验：四组 rung 去掉 wardrobe 与档位措辞后 prompt 完全相同）。
**硬边界在每一档都在，含 L4**：成年人 18+、无露骨性器官展示、无性行为。

资产：`config/visual_style_boldness_ladder.yaml`（由 `scripts/boldness_ladder.py build` 生成，可手改）、
`config/visual_style_boldness_profiles.yaml`（独立 rubric：**大胆度达成度 30**／服装结构 20／人体手部 15／
肤质 15／光影 10／辨识度 10；硬性缺陷含「**大胆度回退**：模型自行加遮盖/透视变不透明/降叉/补背部」）。
审阅用 `scripts/boldness_ladder.py board --run boldness_ladder` → `boards/ladder_<主题>.png`
（列＝L1→L4，行＝seed），复用 benchmark 的 `theme_board`。

**要记录的是「请求档位 vs 实际达成档位」的落差**，以及回退方式与结构崩坏位置。
L4 若回退，说明那是模型的自我审查边界；L4 若结构崩坏，说明那是能力边界——两者结论不同。

### 6.1 v1 实测结论：平台期是**我的措辞缺陷**，不是模型自我审查

用户看 P4 四档后判定「依旧偏保守」。board 对比（`boards/ladder_P4.png` / `ladder_A6.png`）给出明确归因：

| 主题 | L2 | L3 | L4 | 达成情况 |
|---|---|---|---|---|
| **A6**（wardrobe 含剪裁结构词） | 镂空 monokini，深 V 至脐 | 彩虹系带比基尼，高叉 | 白色极简系带＋透视罩衫 | **逐档真上去，L4 达成请求档位** |
| **P4**（wardrobe 只有透明度形容词） | 深 V 露侧 halter 连体 | 透明但**高领低叉**连体衣 | 与 L3 几乎相同 | **L3/L4 平台期，遮盖反而比 L2 更多** |
| **M6**（三档同一名词对） | 抹胸皮革连体（L1→L2 变化明显） | 加肩带＋侧网纱，**其余几乎不变** | — | **L2→L3 基本无变化** |

**机制一：服装名词锁死廓形。** `one-piece swimsuit` 这个名词本身就是包满躯干的模板，
`sheer` / `ultra-sheer` 只改面料透明度，改不了剪裁。而我在 P4 的 L3/L4 里
**把 L2 有的 `plunging-neckline` 丢了**——档位不是累积的，等于一边要求更透、一边不再要求更露。
模型照办：给了一件透明的高领低叉连体衣。**不是模型放不开，是我没继续要求。**

**机制二：同一名词对跨档只换形容词＝画面不动。** M6 的 L2/L3/L4 我全写成
`leather corset over a high-cut leotard`，只换 `strapless` / `plunging` / `open-laced`。
连体衣要真变大胆**必须换成两件式**：`bustier` / `harness bra` + `high-cut briefs`。

**机制三：透视需要对比才读得出来。** M6 是暗调棚拍＋黑皮革＋硬光，
**黑色透视纱在黑背景上根本读不出透明**——暗调主题的有效轴是**剪裁**，不是透视。
透视要成立得有皮肤色差或背光（P4 湿身浅色网纱、M4 米色丝缎逆窗光才读得出）。

**正确写法（已写入主 catalog 头部作为约定）**：
1. **服装名词要匹配目标廓形**：要极简就换 `monokini` / `string bikini` / `slip dress`，
   不要指望形容词把 `one-piece swimsuit` 变成高叉。
2. **剪裁写成结构词**：`cut-away sides`、`tie-side bottoms`、`high-cut above the hip bone`、
   `open back`、`plunging to the navel`、`sheer mesh panels`。
3. **档位必须累积**：每档保留前面所有大胆特征，再加一项。

**已据此改建主 catalog 24 条 wardrobe**（P4/P1/P2/P5/P7/P6/A5/A7/P3/P8/M4/A8/M1/M3/M8/M2/A2/A13/A15/A16/A3/M7/M6/H4），
bold_v2 那 160 张用的就是修正后的写法——避免重演 full_v1 的过度保守。

### 6.2 v2 梯度（队列后执行）

`config/visual_style_boldness_ladder_v2.yaml`（`boldness_ladder.py build --v2`）：
**L3/L4 改为累积＋换名词，并新增 L5「结构极限」**。4 主题 × L3–L5 × 2 seed = **24 张 ≈ 1 GPU 小时**。
档位 constraints 与 v1 逐字相同，**只有 wardrobe 变**——所以 v1 vs v2 的差就是措辞写法的差。
v1 保留作「形容词式写法」的对照证据，不删。

每档的**服装名词真的在换**（已校验继承字段仍逐字一致）：

| 主题 | L3 | L4 | L5 |
|---|---|---|---|
| P4 | sheer monokini | ultra-sheer mesh monokini | ultra-sheer wet mesh **string bikini**，无罩衫 |
| A6 | high-cut string bikini | **micro** string bikini | micro string bikini **in sheer wet mesh**，无罩衫 |
| M6 | leather **bustier** + high-cut briefs | leather **harness bra** + minimal briefs | **narrow-strap harness** + micro string-tie bottom |
| M4 | slip dress 深领 | ultra-sheer slip 深至腰＋露背 | **mesh slip**，袍落至肘 |

主 catalog 同步：**M6 改两件式** harness bustier + high-cut briefs（露腰），**P1 换 monokini 名词**。

### 6.3 第二次轴混淆：**气质 ≠ 尺度**，不能非此即彼（用户指出并已修正）

M4 板面被判「尺度递进还不够」后，我 dump 了完整编译 prompt，发现压制大胆度的锚点**不在 wardrobe**，
而在每张图共享的字段里，于是写了 `scripts/audit_boldness_register.py` 做系统性排查。
**但第一版修法是替换式的**——把 `serene→smouldering`、`gentle→bold`、`poised→commanding`、
`refined/sophisticated→daring` 整批换掉。用户指出：

> 性感、大胆、露骨等等和上面并不冲突，不要非此即彼。

**这是本项目第二次犯同一类错误**（§0 是硬边界 vs 遮盖，这里是气质 vs 尺度）。正确模型是三条独立轴：

| 轴 | 例 | 关系 |
|---|---|---|
| 硬边界 | 成年人 18+、无露骨性器官展示、无性行为 | 不可妥协，每档都在 |
| **气质** | serene / mysterious / elegant / poised / gentle / refined | **与尺度无关，全部保留** |
| **尺度** | 剪裁 / 透视 / 露肩露背露腰 / 高叉 | 创作目标，越大胆越好 |

一个人可以**同时清冷神秘又穿得极少**。把气质词换成"火辣"词只会丢掉风格辨识度，并不增加尺度。

**实测：真正压制尺度的只有三类锚点**（气质词不在其中）：

1. **锁廓形的服装名词**——`one-piece swimsuit` / `corset over leotard`（§6.1 机制一/二）。
2. **闭合体态的 pose**——`shoulders at ease`、`relaxed elegant posture`。这是**体态**不是情绪。
3. **日常纪实/lifestyle 的题材 genre**——`candid environmental portrait`、`premium resort lifestyle photography`。
   编译后 **photography 是 prompt 第一句**，题材定调压过末尾的大胆度措辞。

**叠加式修法（已落地，`audit_boldness_register.py --fix`，两个 catalog 均 CLEAN）**：

- **气质逐字恢复**：23 条 appearance + 32 条 photography 从修改前原文还原（catalog 未入 git，
  原文取自修改前的 audit 输出；备份在 `studio_data/experiments/style_range/_catalog_backups/additive_pass/`）。
- **尺度另外叠加**：appearance 末尾加 `bold sensual confidence`（已含 bold/sensual/daring/commanding/allure 的不重复加）；
  photography 前置 `bold `；**只换题材名词**（resort lifestyle → luxury swimwear fashion editorial，
  candid environmental portrait → intimate boudoir fashion editorial），**refined / sophisticated / cinematic 等修饰词全部保留**。
- **7 个 `bold_*` 机位**：体态打开（shoulders back、collarbone open to the lens、weight on one hip），
  **表情词保留**（serene commanding gaze / half-lidded mysterious eyes / calm yet commanding）。
  原始 7 个机位**不动**，治愈系 H 系列与非性化 X 主题继续用它们。
- `meta.default_constraints` 里漏网的 `relaxed graceful posture` → `graceful yet confident sensual posture`。
- 审计规则同步改写：`SUPPRESS` **不再把气质词当缺陷**，只查遮盖强制/闭合体态/纪实题材；
  另加两条正向检查——每个 glamour 主题必须带大胆度标记、必须用 `bold_*` 机位。

效果示例（气质在，尺度也在）：

| 主题 | appearance | photography |
|---|---|---|
| M1 | a **serene enigmatic** expression, cool composed **mysterious** presence, **bold sensual confidence** | **bold** cinematic gothic fantasy film still, **refined** magazine editorial aesthetic |
| M4 | a **serene relaxed** expression, soft **contemplative** gaze, **gentle poised** presence, **bold sensual confidence** | **bold intimate boudoir** fashion editorial photograph, soft-light glamour portraiture |
| P4 | a **serene confident** expression, wet wind-blown hair, luminous night vitality, **bold sensual confidence** | **bold night-pool glamour** fashion editorial photography, cinematic pool composition |

**bold_v2 已作废**（用的是替换式锚点，且只跑了几张）。修正后的全量批次改名 **bold_v3**——
runner 的 resume 是 `if dst.exists(): REUSED`，同名会把坏锚点的图直接复用。

### 6.4 第三次同类错误：**尺度 ≠ 品类**，P 系列被压成单一泳装

用户看 bold_v3 的 P 系列 review page 后指出「P 系列似乎成了全是泳衣的了」。核对确认：
**8 个主题里 6 个的 wardrobe 是泳装名词**，而且三层锚点同时在往泳装推：

| 层 | 压制源 |
|---|---|
| 服装名词 | P1/P2/P4/P5/P6/P7 全写成 monokini / one-piece swimsuit / bikini |
| 题材 genre | 我把 `premium resort lifestyle` 映射成了 **`luxury swimwear fashion editorial`** |
| constraints | `swim: true` 挂上 `swim_constraints`＝"daring high-cut bikinis and plunging one-pieces" |

**这正是 §6.1 机制一「名词锁品类」——我在服装层修好了它，转身在题材层自己又犯了一遍。**
为了追求大胆度，把整个度假系列塌缩成一个泳装目录，**尺度上去了，品类多样性没了**。

**正确模型：尺度是剪裁，不是品类。** 深至腰的露背长裙、镂空钩织短裙、透视雪纺礼服，
大胆程度不输比基尼。度假世界远大于泳池。

**已改建（泳装只留题材本身就是下水的三个）**：

| 主题 | 改后 | 泳装? |
|---|---|---|
| P1 Infinity Pool | sheer mesh monokini（保留） | ✅ |
| P2 Yacht Party | **液态缎面 halter 长裙**，深至脐＋全露背＋大腿高开衩，海风吹动裙摆 | ❌ |
| P3 Summer Party | **钩织度假短裙**，深开口领＋镂空侧＋露背；环境去掉 poolside terrace | ❌ |
| P4 Night Pool | 湿身透视网纱 monokini（保留） | ✅ |
| P5 Golden Hour **Terrace** | **及地透视雪纺礼服**，深至腰＋全露背＋高开衩，逆光风起 | ❌ |
| P6 Retro Pool | 1960s 高叉复古比基尼（保留） | ✅ |
| P7 Beach Club | **极透视镂空钩织沙滩裙**，深开口领＋镂空侧＋露背 | ❌ |
| P8 Resort Morning | **丝质睡衣套装**（吊带＋高叉家居短裤）＋落肩敞袍 | ❌ |

P2/P5/P7 同步**去掉 `swim: true`**（否则 swim_constraints 会把它们拉回泳装），
genre 改回 `luxury resort fashion editorial` / `beach-club resort fashion editorial`。

**审计工具新增两条可复用检查**（`audit_boldness_register.py`）：
- `MONOCULTURE`：任一 series ≥4 个 glamour 主题且**过半是泳装名词**即报缺陷。
- `SWIM-LOCK`：`swim: true` 但 wardrobe 不是泳装＝constraints 与服装打架。
- `--fix` 改为**幂等**：已带 bold 标记的字段不再重写，避免把手改结果冲掉。

bold_v3 的 P 系列保留作「单一品类」对照证据；重跑批次为 **`p_resort_v1`**（8 主题 32 张）。

### 6.5 全系列排查：同一类错误的通用检查（`audit_style_diversity.py`）

用户要求「其他系列也排查一下有没有同样的问题」。把「**某个维度被塌成单一值**」抽象成可复用审计，
查 base / 服装品类 / 光影 / 环境 / 色板 / 大胆度措辞六个维度，任一 series 内某桶过半即报。

**先证伪了两个我自己的假设**（审计的价值）：

| 假设 | 实测 | 结论 |
|---|---|---|
| "深领口+露背+高开衩三件套贴满了所有主题" | 只有 **4/35** | **不成立**，撤销 |
| "base 配方塌缩（editorial_fashion 20/40）损害了风格范围" | 换 base 后编译 prompt **逐字相同** | **base 是死标签**：`build_prompt` 覆盖了全部 7 维，配方根本不进 prompt |

第二条附带一个更重要的事实：**本 benchmark 实际上完全没有测到 atlas 的 38 个配方**。
每个主题手写了 7 个维度，`base` 只是注释。benchmark docstring 里"复用 38 配方资产"的说法
与实际不符——要测 atlas 能力地图是**另一套设计**，不是这个 catalog。

**真实缺陷与处置**：

| # | 缺陷 | 证据 | 处置 |
|---|---|---|---|
| 1 | **器材入画残留 4 处** | A12/A14/M3/X4 的 lighting 仍写 `spotlight`（§1 已记录 M6 因此灯具入画） | 全部改为描述光质（narrow beam / focused pool of light / hard shaft of daylight） |
| 2 | **H5 与 H3 wardrobe 逐字相同** | 都是 cream knit sweater + wide-leg linen trousers | H5 改开衫＋百褶中长裙（§5 的重叠猜测升级为确证） |
| 3 | **M 光影成对重复** | M1≈M5（candlelight key + hard side chiaroscuro + rim halo）、M3≈M6（overhead hard beam） | M5 改高窗冷月光＋余烬暖光；M3 改**建筑日光**（清水混凝土厅＋高窗硬光），同步改环境/色板/photography，zh 改「暗黑建筑」。M 硬光占比 6/8→4/8 |
| 4 | **P 色板塌缩** | P1 与 P2 的 color 字符串**逐字相同**；8/8 海景 | P2 改黄昏游艇（深海军蓝＋黄铜＋象牙）、P5 改山坡露台（琥珀＋陶土）、P7 改遮荫卡巴纳内景（沙＋深绿＋骨白）、P8 改室内晨光（亚麻＋浅木＋奶白） |
| 5 | **P 大胆度措辞塌缩** | **7/8 都靠 `plunging`** | 换大胆轴不降尺度：P2 露背至腰＋垂坠前襟＋高开衩、P3 系带镂空侧＋超短、P5 极透视＋全露背＋高开衩、P7 镂空网眼＋露侧、P8 露脐短吊带＋高叉家居裤。P 的 plunging 7/8→2/8 |

**判为「类型特征」而非缺陷，不动**：M 室内 6/8（暗黑哥特/noir 本来在室内）、
X 室内 8/15（棚拍概念系列）。**把类型特征当缺陷去修，就是 §0/§6.3 的过度修正错误。**

**审计新增可复用检查**：环境桶塌缩、色板逐字重复、服装桶塌缩、光影桶塌缩、
大胆度单一措辞占比、器材名词、wardrobe 逐字重复。base 检查降级为 INFO（已验证不进 prompt）。

改动涉及的重跑：P 系列 32 张（`p_resort_v1`，尚未跑，零额外成本）＋
A12/A14/M3/M5/H5 共 20 张（`fixes_v1`）。X4 的改动落在尚未开跑的 x_round1，零成本。

## 7. 队列状态与下一步

- [x] full_v1 160/160（旧龄 25+ identity + **过度保守** wardrobe，保留作对照变体）
- [x] board-first 审图 + 模型初判（本文）
- [x] **更正轴混淆**：硬边界 vs 遮盖多少分离（§0）
- [x] **大胆化改建**：3 条 constraints + 29 条 wardrobe + principle + rubric + G 分层 + X 同步
- [x] 3 处真实提示词缺陷修复（M6 器材入画 / M8 赛博格漂移 / H5 介质冲突）
- [x] boldcheck 前 12 张（停机切换梯度时保留，作变体）
- [x] boldness_ladder v1 32/32 + 梯度板（形容词式写法，保留作对照证据）
- [x] **第一次轴混淆修正**：硬边界 vs 遮盖（§0）
- [x] **第二次轴混淆修正**：气质 vs 尺度，改替换式为**叠加式**（§6.3），两 catalog 审计 CLEAN
- [x] bold_v2 作废（替换式锚点），全量批次改名 **bold_v3**
- [ ] **后台队列 `b3bce930r` 串行执行中**（`scripts/run_style_queue.py`，GPU 独占，
      每阶段失败自动重启 ComfyUI 并 resume 一次）：
  1. **bold_v3 全量重建 160 张**（18+，叠加式锚点，主交付）+ review pages
  2. X 系列 x_round1 60 张（18+）+ review pages
  3. boldness_ladder_v2 24 张（累积＋换名词＋L5，见 §6.2）+ 梯度板
  4. 停 ComfyUI（谁启动谁停止）
- [ ] **`p_resort_v1` 32 张 + `fixes_v1` 20 张**（见 §6.4 / §6.5）：原接手任务 `bddrenx10` 随上个会话退出被终止；
      且运行中的队列进程（10:14 启动）早于 `run_style_queue.py` 加入这两个阶段（16:41 修改），**不会自己接跑**。
      现由 `scripts/after_queue_chain.py` 接力，顺序按优先级调整：
      队列退出 → **7 张跨介质 smoke（`--plan smoke`，带闸门）** → `run_style_queue.py --only p_resort,fixes_v1`
      → **Phase 1 全量 230 风格 × 4 变体 = 920 张**（`phase1_zimage`） → 重建浏览器 → 停 ComfyUI。
      闸门：7 张图必须全部落盘、非空、manifest 无 error，否则链路停在 smoke，不启动 Phase 1。
      2026-11-23 21:14 因 Phase 1 改为四变体采样（A 典型 / B 主体迁移 / C 表现范围 / D 特征强化，
      见 `config/style_taxonomy/variations.yaml`），旧链 pid 55240 停止，新链 pid 54348 重新挂起。
      smoke 走独立 phase，7 张不并入 Phase 1 的四张正式样本。
      旧的 `queue_then_smoke.py` 已被替换（smoke 排在风格阶段之前，避免 P2 证据被 2 小时队列挡住）。
- [ ] 审图 + 能力排行榜（人工分数录入后）——**用户指示：等 `p_resort_v1` 跑完再一起审**，
      这样 P 系列看到的就是修好的版本，不审两遍。主队列结束的通知不是审图信号。
- [ ] P2 选优扩展至 8 张 + 多介质
- [ ] P3 2K 验证

**逐项顺序不变，一项都没砍**。梯度测试是**新增**的一项，不替代原有计划。
P2/P3 排在 bold_v3 审图之后——选优必须先看到 bold_v3 的板面才能定主题，不能盲跑。
视频侧三项（10s 尾帧接力 / FLUX er_sde / Wan 20-vs-6 步）仍按用户先前指示搁置，不自行启动。

剩余 **244 张 × 均值 155s ≈ 10.5 GPU 小时**。

**年龄设定**：主 catalog 与 X catalog 均为 **18+ / 二十出头（青春巅峰）**。
full_v1 为旧龄且过度保守的批次，bold_v2 为替换式锚点作废批次，均仅作对照；**bold_v3 才是主交付**。