# 2K / 4K 高饱和绚丽壁纸与跨模型接力测试方案

基于本机 **Intel Arc A750 (8GB VRAM) + 64GB DDR5** 实测能力与当前环境盘点，设计以下可执行测试用例（覆盖四类高饱和冷暖对撞/浅景深/半透明织物/星火粒子风格：`ref_01` 红枫古楼持卷、`ref_02` 幽潭琉璃蓝莲、`ref_03` 花海焰火金纱、`ref_04` 夜海巨灯流火）。

---

## 0. 本机能力与缺口对齐（执行前必看）

- **已具备组件**：
  - `Z-Image Turbo`（`z-image-turbo-Q4_K_M.gguf`，`8` 步 / `CFG 1.0` / `euler` / `simple`）
  - `Qwen-Image-2.1`（`qwen_image_2.1_Q4_K_M.gguf`，`20` 步 + `EasyCache`）及 6 个 Qwen LoRA（含 `lenovo_qwen21.safetensors`、`qwen-image-2.1-outfit-swap.safetensors`）
  - `FLUX.3 Klein`、`Wan 2.1 I2V 14B`、`RealESRGAN_x4plus.safetensors`
  - ComfyUI 原生 `VAEEncodeTiled` / `VAEDecodeTiled`、`ImageCrop` / `ImageScale` / `ImageCompositeMasked`
- **当前缺口与替代方案**：
  1. `Ultimate SD Upscale` 节点未安装（`custom_nodes/` 仅含 `ComfyUI-GGUF` 与 `comfyui_controlnet_aux`）→ **本机替代**：用 Python 调度 ComfyUI 原生 `ImageCrop` 重叠分块（`768×768` 或 `1024×1024`，`overlap >= 128`）+ 羽化蒙版拼回，零第三方插件即可实现同等分块重绘。
  2. `4x-UltraSharp.pth` 已在 `TC-05` 实测胜出并正式封板为 4K 导出标准（见下方 `4K-S1`）；若新机器尚未下载该权重，可临时回退 `RealESRGAN_x4plus.safetensors` + `Lanczos`。
- **批处理显存铁律**：严禁单张来回切换大模型；必须按 **Stage 1 批量底图 → `/free` → Stage 2 批量 Z-Image 2K 精修+修脸 → Stage 3 批量 4K 导出** 分批执行。
- **时间账与质量优先双轨红线（ROI 裁决）**：
  - **日常出片 / 旗舰人像壁纸（质量优先档）**：采用 **`Qwen 20步+EasyCache (13.8分) + RealESRGAN 2K (15秒) + 同源 Qwen-Image-2.1+lenovo_qwen21 (0.85)+EasyCache 局部修脸（裁切 640×640，12 步，denoise=0.35，约 5–6 分钟）`**，总耗时约 **19–20 分钟**，保住东方骨相韵味与逆光融合度，彻底消灭数码锐化贴图感。
  - **纯风景 / 远景小剪影 / 快速出片档**：采用 `Z-Image Turbo` 局部修脸（`8` 步、`CFG 1.0`、`denoise=0.28–0.30`，并补充原图暖光/光影词压低生硬锐化感），耗时约 **3.7 分钟**。
  - **全图分块精修仅限封面级海报 / 重点单图**：优先验证 `1024×1024` `3×2 = 6 块` 方案以压缩耗时；`denoise` 降至 **`0.15–0.18`**，提示词**剥离所有具体物体名词**，仅保留纯光学与颗粒材质词（`cinematic film grain, subtle natural texture, sharp focus, balanced dynamic range`），防止非主体背景长出串扰纹理。

---

## 1. 测试用例矩阵

### TC-01：路线 A — `Z-Image Turbo` 1.0MP 单张意境抽卡（`ref_01` / `ref_02`）
- **目标**：验证纯单张东方美学、水晶折射与大光圈虚化场景，无需千问慢速出底图。
- **参数**：`1360×768`、`8` 步、`CFG 1.0`、`euler/simple`；提示词强制包含 `shot on 85mm f/1.2 lens, shallow depth of field, creamy bokeh background, translucent fabric subsurface scattering, Kodak Vision3 500T, subtle film grain`。
- **验收标准**：
  - 单张耗时 `< 120s`；
  - 暗部无死黑/紫边，高光冷暖对撞无色阶断层，焦外散景自然。

### TC-02：路线 B — `Qwen-Image-2.1` 系列角色一致性底图（`ref_03` / `ref_04`）
- **目标**：验证高饱和焰火/巨灯大场景下，`CFG 3.5`（对比 `CFG 5.0`）能否抑制色块过饱和溢出，并锁住同角色换景一致性。
- **参数**：`1360×768`、`20` 步 `euler/beta` + `EasyCache (0.2, 0.15-0.95)`、`CFG 3.5`，分别测试：
  - `B1`：裸模型对照；
  - `B2`：`lenovo_qwen21`（`0.85–1.0`）压塑料感；
  - `B3`：`qwen-image-2.1-outfit-swap` 多图/同角色换装换景联动。
- **验收标准**：
  - 焰火/星火高光不炸裂、暗部海面/夜空保留层次；
  - 同一主角面部轮廓与服饰特征跨场景稳定。

### TC-03：Stage 2 — `Z-Image Turbo` 真 2K 分块精修（`2688×1536`，仅限封面级海报）
- **目标**：对比纯 `RealESRGAN` 2K 与 `Z-Image Turbo` 分块重绘在纱衣纹理、水晶折射、星火边缘的微观质感差异，验证去物体名词纯光学提示词 + `denoise 0.15–0.18` 能否消除背景串扰，并测试不同 Tile 尺寸在 A750 8GB 上的稳定性。
- **参数**：先 `RealESRGAN_x4plus.safetensors` + `Lanczos` 建立 `2688×1536` 底图，随后 `/free` 切 `Z-Image Turbo`（`8` 步、`CFG 1.0`、`euler/simple`、启用 `VAEDecodeTiled` tile=`512`），提示词仅用纯光学/材质词（不含物体名词）：
  - `T1`：`768×768` 重叠分块（`4×3 = 12` 块），`denoise = 0.16`；
  - `T2`：`1024×1024` 重叠分块（`3×2 = 6` 块，`overlap >= 128`），`denoise = 0.18`。
- **验收标准**：
  - 全程不爆 8GB 显存、无 OOM；
  - 1:1 局部裁切拼图可见织物经纬线、发丝与水波微距纹理，接缝处肉眼不可见，非主体背景（石栏/水面/远景虚化）无多余物体纹理串扰；
  - `pixel_assert.py` 验证重绘有效发生且未破坏原图构图/色彩平衡。

### TC-04：Stage 2b — 局部人脸精修双轨对照（同源 Qwen 质量优先 vs `Z-Image Turbo` 快速档）
- **目标**：在远景/特写主角场景对比同源 `Qwen-Image-2.1` 质量优先修脸与 `Z-Image Turbo` 低重绘快速修脸的骨相、光影融合度与耗时比。
- **分组**：
  - `FD-Q`（旗舰人像质量优先默认）：裁切头部 → 缩放至 `640×640` → 同源 `Qwen-Image-2.1 + lenovo_qwen21 (0.85) + EasyCache`（`12` 步、`CFG 4.5`、`euler/beta`、`denoise = 0.35`）→ 羽化蒙版贴回 `2688×1536`（预期 `5–6` 分钟）。
  - `FD-Z`（快速/远景剪影对照）：裁切头部 → 缩放至 `768×768` → `Z-Image Turbo`（`8` 步、`CFG 1.0`、`denoise = 0.28`，补齐原图暖光/光影词）→ 羽化蒙版贴回 `2688×1536`（预期 `~3.7` 分钟，热模型更快）。
- **验收标准**：`FD-Q` 保留东方骨相韵味与逆光融合度且无贴图锐化感；`FD-Z` 在 `denoise = 0.28` 下压低生硬锐化，瞳孔、睫毛、发饰锐利且边缘融合无色差。

### TC-05：Stage 3 — 冲刺真 4K（`3840×2160`）策略裁决（`4K-S1` 正式封板）
- **实测结论**：`4K-S1`（`4x-UltraSharp.pth` → `Lanczos 3840×2160`，实测 `42–48s`）在发丝、睫毛与高光边缘明显胜出 `RealESRGAN_x4plus`；`4K-S2`（12 块 `1024×1024` `6` 步微重绘，实测 `2307.8s` / `38.5m`）肉眼提升微弱。**正式淘汰 `4K-S2`，全线封板使用 `4K-S1`（`4x-UltraSharp.pth`）导出 4K `PNG` / `WebP (q=95)`**。

### TC-06：Stage 4 — 2K 精修图喂给 `Wan 2.1 I2V 14B` 动态化（已封板 `wan_D` 验证）
- **目标**：验证将 `2688×1536` 精修图缩放到 `832×480`（严禁直接输入 4K）送入已封板 `wan_D` 参数（`8 步 / LightX2V 0.70 / CFG 1.0` + 动态速率提示词 + `20fps -> 32fps` 光流）时，高饱和星火与半透明纱衣的动态连贯性与防闪烁效果。
- **参数**：横版 `832×480` / 竖版 `480×832`（总像素完全一致）、`49` 帧、`shift=5.0`，直接沿用已封板 `wan_D`（`8` 步、`LightX2V 0.70`、`CFG 1.0`），导出 `20fps -> 32fps` 光流 MP4 与 `Lanczos` 2K 放大成片。
- **验收标准**：无明显色闪/星火频闪，运动指标 `start_to_end_diff >= 20` 且保持 `~36 min` 甜点耗时与完整动态幅度。

---

## 2. 后续排期与三引擎分流策略（Phase 2：Macro Documentary & 工业奇观）

> **极简分流口诀**：
> - 画面含 **东方人像 / 古风服饰 / 唯美绚丽光影** → 锁死 **`Qwen-Image-2.1` + `Z-Image Turbo`**，彻底不碰 `FLUX.3`；
> - 画面属 **纯风景空镜 / 宏大历史战争 / 工业机械科幻 / 欧美纪实风 / 英文排版道具** → 启用 **`FLUX.3 Klein`**（`16` 步、`CFG 1.0`、`euler/simple`，遵循 ADR-033 禁用 `*_sde`）出 `1.0MP` 底图，再接入同一套 `4x-UltraSharp` / `Z-Image` 纯光学 2K/4K 精修管线。

### 排期优先级
1. **P1（紧接本轮 2K/4K 审板后执行）：`TC-06` 2K 精修图 → `Wan 2.1 I2V (wan_D)` 动态化**
   - 从本轮 `TC-02` / `TC-03` 选出最优 2K 成品，验证星火粒子与半透明纱衣动态连贯性。
2. **P2（宏观纪录片 / 硬核工业专项）：`FLUX.3 Klein` 三大专属场景实测**
   - **`TC-07` 巨型机械与硬核工业/科幻奇观**：废土朋克巨型机械、精密涡轮引擎内部、赛博雨夜高楼群、末日方舟基地、硬核物理实验室（验证透视几何精度与金属拉丝/锈迹物理反射，避免线条糊团）。
   - **`TC-08` 纯自然宏大空镜（无人像史诗风景/历史纪录片）**：冰川雪崩、火山岩浆入海、沙漠驼队远景、暴风雨古战船舰队、历史战争全景俯瞰（验证高胶片动态宽容度与纪实摄影质感，无“唯美滤镜感”）。
   - **`TC-09` 复杂英文排版 / 现代纪实海报 / 商业道具特写**：带精确英文铭文的仪器仪表盘、老式报纸头版、现代金融/工业数据大屏（验证局部英文字符渲染与现代工业设计语言）。
   - **后续精修接力**：`TC-07`–`TC-09` 底图统一经 `4x-UltraSharp`（`2688×1536` / `3840×2160`）与按需纯光学词分块精修，全程保持阶段间 `/free` 清显存。

---

## 3. IMAX 电影级分镜提示词参考模板（仅针对此类史诗奇观壁纸，不强行锁死全项目）

仅当制作 `ref_01`–`ref_04` 这类东方超现实奇观壁纸/海报、需要避免“居中摆拍写真感”时，可参考以下 **5 模块分镜模板** 按需组合（普通剧情镜头、特写或写实纪录片镜头仍按各自叙事需求构图，不强制套用）：

1. **模块 1（电影机位与视线参考）**：视需要采用 `extreme wide shot`（史诗大远景，人物占画面约 `15%`）或 `low-angle ground-level shot`（贴地低机位仰拍），配合 `candid side profile, looking away / gazing up at the sky, never looking at camera`。
2. **模块 2（三层光学纵深与前景虚化）**：`shot on 85mm f/1.2 anamorphic lens, heavy out-of-focus foreground elements (blurred translucent silk / maple branches / glowing embers close to lens), razor-sharp subject, creamy bokeh background`。
3. **模块 3（超现实巨物 / 奇观意象示例）**：按需植入违背日常尺度的奇观与反物理材质（如 `colossal 100-meter glowing translucent sky lantern floating over dark mirror-like ocean, raining golden sparks`、`translucent crystalline sapphire blue lotus leaves with glowing gold dust`、`massive fiery golden explosion wave rising behind golden wildflower hill, wind-whipped metallic gold and crimson silk train`）。
4. **模块 4（物理动态与光影质感）**：`dramatic wind blowing long hair and flowing 10-meter silk fabrics, strong rim lighting, chiaroscuro high contrast, Kodak Vision3 500T film grain`。
5. **模块 5（大远景小人脸 `4K` 紧致救治规则 — 已实测封板）**：大远景人物占比 `< 5%` 时，**先直接 `4x-UltraSharp` 升到 `4K` 画布**，再紧贴五官裁出 `~280×280` 小框放大至 `768×768` 重绘（跳过 `RealESRGAN 2K` 中间糊化）：
   - **极速高锐度首选（`--face-scale tiny`，`fd-z-tiny`）**：`Z-Image Turbo`（`8` 步 / `CFG 1.0` / `denoise=0.52` + 微距侧颜提示词），热模型仅 **`63s`（冷启 `228.6s`）**，可直接重建逼真睫毛、鼻梁与发丝金边；
   - **千问骨相接力档（`relay`）**：`FD-Q (denoise=0.58)` → `Z-Image (denoise=0.22)`，约 `11–12` 分钟。

- **待执行验证（`TC-10`，紧接本轮 2K/4K 审板后重跑）**：使用上述 5 模块公式重跑一版 `ref_02`（幽潭琉璃蓝莲，`Z-Image Turbo`）与 `ref_04`（海上百米巨灯流火，`Qwen-Image-2.1` + `2K` + `FD-Q`），与本轮旧提示词版本做同台气质对比。

---

## 4. 2026-12-08 反“云顶天宫”去 AI 假感与流水线纠偏实测结论

1. **噪点根因（`clean-v5` 已验证）**：`Kodak Vision3 500T film grain` 会诱导 `Qwen-Image-2.1` 在 `1.0MP` 天空与肤色上生成粗大彩色噪点块；已从 `scripts/wallpaper_pipeline.py` 全局提示词中剥离并加入负向词。
2. **建筑错位与比例悬殊根因（`s01-t2i-ab` 已验证）**：
   - `EasyCache (0.2, 0.15-0.95)` 在 20 步中会跳过约 8 步，直接导致古建飞檐、柱梁、窗格错位；纯文生图关闭 `EasyCache` 后结构端正度显著恢复。
   - 对复杂大场景硬挂半身特写参考图（`char_03`）会绑架人物景别，导致人物过大、建筑被迫缩小；改用纯文生图+中景过渡+统一文字人设锚点后比例恢复自然。
3. **去“云顶天宫”AI 假感（`s01-cinema-antigloss` 已验证）**：
   - 遵循 `VISUAL_STYLE.md` 第 6 节铁律（单一物理逆光 + 暗部压黑不补光 + 实景局部构图 + `Arri Alexa LF 35mm f/2.0` 光学描述 + `euler/simple` + 无 `EasyCache`），`FLUX.3 Klein`（`type="flux3"`）与 `Qwen 2.1` 均已验证可稳定输出无“发光窗户/青绿假雾”的真实电影剧照质感。
