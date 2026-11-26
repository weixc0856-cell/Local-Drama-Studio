# Phase 1 全品类风格基准 — 交付报告（九项）

生成窗口：2026-11-24 01:31 → 2026-11-26 14:11（连续 60.7 GPU 小时，无中断，8 次断点续跑机会一次未用）
运行目录：`studio_data/experiments/image_styles/phase1_zimage`（输出根：`$DRAMA_OUTPUT_ROOT`）
审计：`phase1_zimage/audit.json`（0 blocker / 0 warning）
本报告所有数字取自 manifest 与 audit，没有估数。

---

## 1. 分类法与数据源

| 层 | 数量 | 文件 |
|---|---|---|
| L1 媒介 | 14 | `config/style_taxonomy/taxonomy.yaml` |
| L2 风格 | **230**（91 个 niche，全部保留） | 同上，由 `merge_style_research.py` 从 3 份研究稿生成 + 手写种子 |
| L3 主体 | 15（人物 3 / 场景 5 / 静物与样本 7） | `taxonomy.yaml` + `authored_styles.yaml` |
| L4 用途 | 20 | 同上 |
| L5 属性短语 | 72 条 | `config/z_image_style_vocabulary.yaml` |

每 L1 的风格数：photoreal 61、traditional_media 33、photo_alt_process 32、2d_digital 19、
graphic_design 19、east_ink 9、aesthetic_bundle 8、craft_object 8、printmaking 8、
3d_photoreal 8、3d_stylized 7、experimental_gen 7、pixel_voxel 6、mixed_2_5d 5。
没有删除、没有合并、没有为跑量提前收缩。

## 2. 生成覆盖

- **920 / 920 张**，230 个风格 × 4 个变体（A 典型 / B 主体迁移 / C 表现范围 / D 特征强化）。
- 变体类型分布：representative 230、subject_transfer 218、range_probe 230、intensity_probe 230、
  subject_context_shift 12（海报/UI 这类媒介自带主体，换的是"底子"而非主体，manifest 如实记录）。
- 920 条 prompt **两两不同**；没有任何一条只换了 seed。每张都有独立 `.png` + `_prompt.txt`。
- 失败 0 条，尺寸 832×1216 / 832×1248 / 1024×1024 / 1360×768 四档，随主体类型自动选择。

## 3. 可追溯性（每张图一条 manifest 记录）

`phase1_zimage/manifest.json`，每条含：case_id、L1/L2、subject、use_case、engine、变体字母与类型、
`variation_changes`（改写了哪个维度、before/after）、完整 prompt、seed、尺寸、耗时、文件相对路径、评分槽位。
记录在每个 cell 完成时立即 flush（2026-11-26 修：外部 kill 不再丢已完成的记录）。

## 4. 浏览器

```
http://127.0.0.1:8765/image_styles/browser/index.html
```
索引 1469 张 / 15 个 run（phase1_zimage + 阶梯、resort、fixes、smoke 等历史批次）。
支持按 L1/L2/引擎/run/评分过滤、搜索、收藏、标失败、3×5 评分、四图并排、跳到同风格。
标记存 `localStorage`，可导入导出，`--apply-marks` 写回 manifest。

看板（board-first 复查入口，不需要逐张开原图）：
- 每风格 4 变体横排：`phase1_zimage/boards/styles/<style>.png`（230 张）
- 每 L1 总览（A 变体一图一格）：`phase1_zimage/boards/overview_<l1>[_n].png`（16 张）

## 5. P4 审计结果

`python scripts/audit_style_run.py --run phase1_zimage`

| 检查 | 结果 |
|---|---|
| 计划 vs 实到 | 920 / 920 记录 |
| 图片可解码、非空壳 | 920 / 920（最小 0.34 MB，最大 2.51 MB） |
| 标签与路径一致 | 0 处不一致 |
| prompt 文件与 manifest 一致 | 0 处不一致 |
| 字节/提示词重复 | 0 组 |
| 磁盘图片 ↔ manifest 记录 | 双向无孤儿 |
| 浏览器引用 | 920 条，0 条断链 |
| **结论** | **0 blocker / 0 warning** |

## 6. 实测基线与成本

| 指标 | 值 |
|---|---|
| 单张耗时 | 平均 237.3 s，中位 237 s，最快 114 s，最慢 322 s |
| 整批 | 60.7 GPU 小时（墙钟 60.7 h，即无排队空转） |
| 吞吐 | 约 4.0 分钟/张（比 2026-11-23 结论"~200 s/张"慢约 18%，按 4 分钟排期更准） |
| 体积 | 1.2 GB，平均 1.28 MB/张 |
| 模型参数 | Z-Image Turbo，8 步，CFG 1.0，euler/simple，零 LoRA |

## 7. 视觉判读（模型首过，`reviewer=claude-visual-review`，待人工确认）

判读依据：5 张总览板（photoreal ×2、east_ink、traditional_media、graphic_design）+ 9 张验证图。
其余 9 个 L1 的板子已生成，未逐一判读，不做无证据结论。

- **媒介分离度最高的两组**：traditional_media（炭笔、铅笔、水粉、湿壁画、银针笔、蛋彩、刮板…
  一眼可辨）与 east_ink（工笔、青绿、金碧、沥粉贴金、水墨写意/动画、小青绿各自成立）。
  说明"一个 prompt 一个主媒介"这条编译规则是有效的。
- **分离度最弱的是 photoreal 人像组**：61 个风格里大量落成"同一位女性 + 窗边环境光 + 中景"
  （ambient / candid / film_grain / documentary / cross_processed 等），差异只剩颗粒与色偏。
  与已知的"Turbo 多样性低"一致，A 变体这一层尤其明显。
- **海报组**：锁定文字（"山水之间 / BETWEEN MOUNTAINS"）多数渲染干净，但
  `infographic_poster` 把英文拆成 "B-ETWEEN MOUNTAINS"；book_jacket / kinetic_type_poster /
  swiss_poster 三张 A 变体几乎同一张排版。文字锁定机制有效，版式区分度不足。
- **同一主体跨风格对照**（mountain_temple 在 traditional_media 里反复出现）反而是这套方法最大的用处：
  同主体、不同媒介，差异可归因于风格本身，而不是主体变了。

## 8. 已知缺陷与失败模式（全部有实测来源）

1. **人像服装锚点缺失**（2026-11-26 测得）：332 条人物 prompt 的中后段没有写"穿什么"，
   photoreal 系大量出裸上半身。已在数据层修复：主体子句加入由风格哈希选取的服装
   （`variations.yaml` 的 `wardrobes` / `wardrobe_by_style` / `wardrobe_by_subject`），
   并加了守卫测试（人像 prompt 的 lead 必须出现 ", wearing …"；每个有人物风格的 L1 必须有服装表）。
   **已生成的 332 张按用户决定不重跑**，因此本批图像仍是修复前的口径；修复只对后续新生成生效。
2. 尾部约束不管用：同一段约束放句尾，ambient_portrait / candid_portrait 仍然裸；放到 lead 才生效。
   这是"约束位置"的第一手证据，已写进测试注释。
3. `infographic_poster` 英文排字断裂（见 §7）。
4. Turbo 低多样性：同风格两 seed 近同构图（已知，`docs/Z_IMAGE_STYLE_FINDINGS.md`）。
5. 未指定文字时会乱码（本批已用 `--text` 锁定，仅 infographic 一处失守）。

## 9. 路径与下一步（等你定，不擅自扩）

- 图片：`studio_data/experiments/image_styles/phase1_zimage/<engine>/<l1>/<style>/*.png`
- 记录：`phase1_zimage/manifest.json`、`phase1_zimage/audit.json`
- 看板：`phase1_zimage/boards/`
- 本轮顺带修好的：`boldness_ladder_v2` 24/24、`ladder_v2_fix` 12/12（累积服装修正已验证）、
  `p_resort_v1` 32、`fixes_v1` 20、7 张 taxonomy smoke 全过闸门。

仍是待你拍板的（都不动）：入选风格加深到 6 张（E/F 寄存器已定义）、P2 选优扩样、P3 组 2K 验证、
`phase1_flux` 跨模型对比、视频侧的 10 s 长镜头接力 / FLUX er_sde / Wan 20-vs-6 步。
