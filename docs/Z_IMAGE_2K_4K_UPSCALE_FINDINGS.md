# Z-Image Turbo 2K/4K 静帧放大实测结论 (Upscale Findings)

> 状态：`PASS_VERIFIED`（吞吐与成功率为实测；画面质量判断见第八节，**待人工复核**）。
> 原始数据与对比板：输出根 `experiments/image_2k_4k/20261121_133802/`
> （`REPORT.md` / `results.json` / `boards/comparison.png`），仓库内经 `studio_data/` 联接访问。
> 探测脚本：[scripts/test_image_2k_4k.py](../scripts/test_image_2k_4k.py)。
> 风格与提示词规范见 [Z_IMAGE_TURBO_STYLE_ATLAS.md](Z_IMAGE_TURBO_STYLE_ATLAS.md)。

## 一、本轮实测范围与条件

| 项目 | 值 |
| :-- | :-- |
| 日期 | 2026-11-21 |
| 引擎 | `z_image_turbo` · `z-image-turbo-Q4_K_M.gguf` · Qwen3-4B-Q4_K_M (lumina2) · `ae.safetensors` |
| 放大器 | `RealESRGAN_x4plus.safetensors`（RRDBNet） |
| 设备 | Intel Arc A750 8GB (XPU)，ComfyUI 0.43.0 / PyTorch 2.15.0+xpu |
| 锚图 | `01_shanghai_autumn_candid.png` · 768×1360 · seed 20268101 |
| refine 参数 | 8 steps · CFG 1.0 · **dpmpp_2m / beta** · denoise 0.33 · 同 seed |
| 分块 VAE | 仅 4K 臂启用：`tile_size=512` `overlap=64` `temporal_size=64` `temporal_overlap=8` |
| 结果 | **5 条路线全部成功，0 失败** |

对比板固定三行，保证"同视野"与"同像素"两种口径都能看：整图缩略、同视野裁切（画面宽度 18%，中心 0.50/0.28）、
**原生 1:1 像素裁切**（360px，不缩放）。第三行是判断"真细节 vs 空放大"的唯一硬口径。

## 二、五条路线实测结果

| 路线 | 分辨率 | 耗时 | 文件 | 说明 |
| :-- | :-- | --: | --: | :-- |
| `lanczos_2k` | 1152×2048 | 0.3s | 2.5MB | 纯 CPU 插值 + USM |
| `lanczos_4k` | 2304×4096 | 1.0s | 6.0MB | 纯 CPU 插值 + USM |
| `native_2k` | 1152×2048 | 384.5s | 2.5MB | 直接按 2K 原生出图，不吃锚图 |
| `esrgan_2k` | 1152×2048 | **297.4s** | 2.7MB | ESRGAN x4 → refine |
| `esrgan_4k` | 2304×4096 | **2138.5s** | 9.3MB | ESRGAN x4 → refine + 分块 VAE |

Lanczos 两臂复刻 `scripts/batch_upscale_to_2k.py` 的既有做法：LANCZOS 重采样 →
UnsharpMask(radius 1.2 / percent 125 / threshold 2) → 对比度 ×1.03。

## 三、三条路线的本质区别（不要混为一谈）

### 1. Lanczos「2K/4K」是空放大，不产生任何新信息

文件从 2.5MB 涨到 6.0MB，信息量与 768×1360 原图完全一致，只是把像素摊大。
**证据在对比板第三行**：`lanczos_4k` 的 360px 原生裁切只装得下两只眼睛，而且是糊的；
第二行同视野口径下，`lanczos_2k` 与 `lanczos_4k` 几乎看不出差别。
USM 只是把边缘描锐，不等于分辨率提升。

### 2. ESRGAN + refine 才是真的补出细节

链路：`LoadImage → UpscaleModelLoader → ImageUpscaleWithModel → ImageScale(lanczos)
→ VAEEncode → KSampler(refine) → VAEDecode → SaveImage`。

同像素口径下（第三行），`esrgan_4k` 与 `lanczos_4k` 裁的是同一区域、同样 360px：
前者眉毛单根毛、睫毛丝、眼周皮肤纹理俱在，后者是糊的。**同样的像素数，一个有信息一个没有**，
这是真 4K 与假 4K 的分界。2K 臂同理，相对锚图可见睫毛、眉毛与面部微观质感的增量。

必须说清楚：这些微观质感是模型**合成**出来的，不是从原图还原出来的。

### 3. 原生高分辨率 txt2img 不是放大，是重拍

`native_2k` 用同一条提示词、同一个 seed，只把画布改成 1152×2048，结果**构图整个变了**：
人物从中近景退成中景全身，带包带腿、街道占比更大，脸在画面里更小，**面部细节反而更少**。

因此原生出图不能用来"把已有照片变高清"。想要同一张照片的高清版，只能走 refine 路线。
这条与 [WIDESCREEN_VIDEO_GENERATION_GUIDELINES.md](WIDESCREEN_VIDEO_GENERATION_GUIDELINES.md)
的潜空间 Token 稀释是同一个机理：主体占画面比例下降，分到的 latent token 就下降。

## 四、生产建议

- **默认高清路线：ESRGAN + refine 2K**，约 5 分钟/张。细节增益最大的一段就在锚图 → 2K。
- **真 4K 可用但不作常规档**：35.6 分钟/张，7.2 倍时间换 4 倍像素（超线性），
  且第二行同视野口径下 **2K → 4K 的增益明显小于锚图 → 2K 的增益**。按需启用。
- **不要把 Lanczos 产物标注为「2K/4K 高清」**对外交付；它是插值，不是分辨率提升。
- 需要"更高清的同一张图"时不要改原生画布重摇，走 refine。

## 五、三个必须记住的运行时缺陷（本轮踩中并已修复）

### 1. `*_sde` 采样器在 Intel XPU 上会打死整个 ComfyUI 进程

ComfyUI 官方 `utility_z_image_turbo_2k_upscaler` 模板用的是 `dpmpp_2m_sde`。
在本机它触发 **Windows access violation**，栈为：

```
comfy/k_diffusion/sampling.py:116  in sort          (BatchedBrownianTree.sort)
comfy/k_diffusion/sampling.py:96   in __init__
comfy/k_diffusion/sampling.py:145  in __init__
comfy/k_diffusion/sampling.py:901  in sample_dpmpp_2m_sde
```

`BatchedBrownianTree` 是 **SDE 采样器专属**的噪声树。生产链路一直用 euler/simple，
根本不经过这段代码，所以这个坑此前从未暴露。

**修法**：改用非 SDE 的 `dpmpp_2m` + `beta`，8 步（官方模板为 5 步，此处为偏离并记录）。
**在得到反证之前，本机一律视所有 `*_sde` 采样器为不安全。**

### 2. 分块 VAE 节点缺 `temporal_*` 必填参数 → 提交即 400

本版 ComfyUI 的 `VAEEncodeTiled` / `VAEDecodeTiled` 把 `temporal_size`、`temporal_overlap`
列为必填。经 `/object_info` 核实：默认值分别为 **64** 与 **8**，tooltip 明写
"Only used for video VAEs"——对图像 VAE 是惰性参数，但 schema 上必须给。

漏给会在**提交阶段**返回 HTTP 400 `prompt_outputs_failed_validation`，
`node_errors` 指名节点 14/16，与显存、分辨率毫无关系。

### 3. 提示词裸字符串替换进 JSON 模板 → 带双引号就提交失败

`src/produce.py` 用 `raw_str.replace("{{positive_prompt}}", prompt)` 把提示词塞进
工作流模板，再 `json.loads`。提示词里只要出现一个双引号、反斜杠或换行，JSON 就非法。

**这条踩中的是文档推荐的写法**：atlas 规范要求画面文字写在 `"double quotes"` 里，
所以"按规范写提示词"必然触发。多风格扫描的 `swiss_9x16` 臂就是这么死的
（`JSONDecodeError: Expecting ',' delimiter`）。

三处同病：Z-Image、FLUX、Wan 视频路径。已统一改为 `_json_escape()`
（`json.dumps(value, ensure_ascii=False)[1:-1]`），数字/枚举占位符原样通过。
回归测试：`tests/test_workflow_prompt_escaping.py`，10 例（双引号 / 反斜杠 / 换行 /
中文引号 / 制表符 × Z-Image、FLUX），已验证**去掉修复即复现原报错**。

## 六、崩溃余波：一次崩溃会伪装成三次不同的失败

首次运行 5 臂只成功 2 臂（两条纯 CPU 的 Lanczos），GPU 臂全灭，报告长这样：

| 臂 | 表象 | 真相 |
| :-- | :-- | :-- |
| `esrgan_2k` | 88.3s `TimeoutError: timed out` | 采样器 segfault 发生的那一刻 |
| `native_2k` | 1805.6s 客户端 1800s 超时 | prompt 已被接受（日志有 `got prompt`），但工作线程已死，永不执行 |
| `esrgan_4k` | 2.0s `WinError 10061` 连接被拒 | 进程最终退出 |

**segfault 杀掉工作线程后，HTTP 端口还会继续应答一段时间**，于是后续每一臂都要白等一个完整客户端超时。
探测脚本现在在每个 GPU 臂前用 `produce.check_comfy_live()` 闸门，服务不可达就记 `SKIPPED`，不再空耗。

另修一个排障障碍：`produce.submit_workflow` 过去丢弃 HTTP 400 的响应体，
工作流校验失败只能看到一句 `Bad Request`；现在会带出 ComfyUI 的 `node_errors` 明细。
本轮第 2 个缺陷就是靠这个改动才定位到的。

## 七、预判修正（如实记录）

运行前的判断是"4K 很可能在采样阶段 OOM，因为分块只解决 VAE、解决不了 DiT 注意力"。
**这个预判两次都错了**：第一次失败是采样器 segfault，第二次失败是节点 schema 缺参数，
**显存全程没有成为瓶颈**，8GB 顺利完成了 2304×4096 的 refine。

结论：本机静帧放大的分辨率上限高于此前估计；真正的风险在采样器与节点契约，不在 VRAM。
后续排障应先看崩溃栈与 400 明细，不要先假设 OOM。

## 八、单张锚图的模型观感（未经人工复核）

- 4K 臂的皮肤微观质感出现**不均匀斑驳感**，可能是 refine 合成的假质感而非可信皮肤。
  这是**单张样本的模型观感**，未经人工复核，不构成结论。
- 2K 臂新增的毛孔/斑点是否处处可信，同样需要人工判读。
- 本轮只测了一个人像锚图。不同风格与不同画幅的 refine 行为见第九节的多风格扫描。

## 九、多风格 × 多画幅 2K 扫描（8 组，8 组成功）

条件：原生 base → 2K ESRGAN+refine，同 seed 同提示词，A750 独占。
run: `studio_data/experiments/upscale_2k_sweep/20261121_144317/`（7 组）
＋ `20261121_172214/`（swiss 修复后重跑）

| 组合 | 风格 | 画幅 | base → 2K | refine 秒 | 判读 |
|---|---|---|---|---|---|
| beauty_1x1 | beauty_skincare | 1:1 | 1024² → 2048² | 709.0 | **明显收益**：毛孔与高光结构被补出 |
| food_4x5 | food_photography | 4:5 | 1024x1280 → 1632x2040 | 535.1 | **收益最大**：巧克力碎屑、糖粒、镜面高光 |
| fashion_4x5 | editorial_fashion | 4:5 | 1024x1280 → 1632x2040 | 556.3 | 有收益，但**质感是合成的**：base 偏塑料，refine 凭空长出雀斑/毛孔 |
| street_9x16 | street_documentary | 9:16 | 720x1280 → 1152x2048 | 288.4 | **有限收益**：发丝、睫毛、虹膜边缘变清楚，但脸本身仍不锐 |
| luxury_1x1 | luxury_product | 1:1 | 1024² → 2048² | 736.1 | **有风险**：金边更干净、噪点被抹掉，但**品牌结形笔画被改写** |
| shinkai_16x9 | shinkai_scenery | 16:9 | 1280x720 → 2048x1152 | 351.6 | **有害**：平涂云被重绘发糊，右缘凭空多出物件 |
| ink_16x9 | chinese_ink_wash | 16:9 | 1280x720 → 2048x1152 | 354.5 | **有害**：水墨晕染被硬化成块状墨斑＋溅点，宣纸渗化感丢失 |
| swiss_9x16 | swiss_style | 9:16 | 720x1280 → 1152x2048 | 327.7 | **有收益**：字形边缘更硬更干净，**没有改写笔画、没有幻觉物件**（修复后重跑，base 225.4s） |

### 结论：refine 的收益由**边缘性质**决定，不是分辨率，也不单是"平涂 vs 摄影"

第一版结论写的是"平涂介质不要 refine"。**swiss 重跑推翻了这条**：
Swiss 平面同样是平涂，但它是**硬边**的，ESRGAN 把黑白边缘锐化得很干净，
字形完全没有被改写。而新海诚/水墨是**软渐变**的平涂，ESRGAN 把渐变当噪声重绘。

修正后的判据：

- **硬边 + 高对比**（Swiss 平面、矢量感图形、美妆微距、美食颗粒）→ refine 有收益。
- **软渐变 + 大面积晕染**（新海诚云、水墨渗化）→ **不要 refine**，会幻觉出物件、硬化晕染。
  这类要高分辨率就走**原生高分 txt2img 重拍**。
- **含品牌标识的商业图**（luxury）→ 仍有风险：luxury 的金色结形笔画被改写了，
  而 swiss 的大字没有。差别可能在**笔画复杂度与尺寸**——粗大字重扛得住，
  细密交织的品牌图形扛不住。**refine 之后必须复核字形**，不能默认无损。

### 附带验证：`--text` 锁定字形是有效的

atlas 已知失败模式记的是"Swiss 海报文字必糊"。本轮用 `text_quote` 锁定
`"LESS IS MORE"` 后，**字形完全正确、没有乱码**。
所以那条失败模式的准确表述是"**未锁定**的文字会糊"，锁定后可靠。

### 关于"主体占比小就不值得 refine"的修正

上一轮的口头判断是"人物占比小 → 2K 脸还是糊 → 不值得"。重新对准裁切区后
（street 的原始 focus `(0.50,0.28)` 落在树上，实际人脸在 `(0.50,0.36)`）：
**小脸也有可测量的收益**（发丝/睫毛/虹膜），只是收益上限低——base 没有的皮肤微观信息
补不回来。所以准确的说法是**收益递减**，不是"无收益"。

### 方法论缺陷（如实记录）

8 组里有 **3 组**（street、luxury、swiss）的细节裁切点落在虚化背景 / 纯色液体 / 版面留白上，
**第一版对比图对这三组完全没有判读价值**。已用 CPU 重裁修正
（`scripts/recrop_sweep_boards.py --run … --tags … --focus …`
→ `boards/recrop_overview.png`、`boards/recrop_detail.png`）。
教训：**对比图必须先验证裁切点落在主体上**，否则会把"裁错了"误读成"refine 没用"。
本轮 3/8 的误判率说明这不是偶发，应当成为出图对比的固定前置步骤。

## 十、待人工确认（不得当作已验证结论）

- 第九节"判读"一列全部是**模型看图观感**（board-first），不是人工评分。
  按项目规则，rubric 分数只能由人工录入（`atlas score`），此处不落任何分数。
- fashion 臂 refine 长出的雀斑/毛孔是否"可信皮肤"还是"合成质感"，需要人工定夺。
- luxury 臂被改写的品牌笔画是否可接受，需要人工定夺。
- swiss_9x16 已修复重跑成功（8/8），但"细密品牌笔画会被改写、粗大字重不会"
  这条差别只有 luxury 与 swiss **两个样本**，不足以当规律，需要更多字形样本。