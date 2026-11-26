# Local-Drama-Studio · YouTube Shorts 9:16 视听生产与工程交付 SOP

> **配合顶层策略**：[`D:/EngineeringTransition/YOUTUBE_SHORTS_VIRAL_PERSONA_STRATEGY.md`](file:///D:/EngineeringTransition/YOUTUBE_SHORTS_VIRAL_PERSONA_STRATEGY.md)  
> **适用硬件**：Intel Core i7-13700K · 64GB DDR5 · Intel Arc A750 (8GB VRAM) · 纯本地离线生产

---

## 一、 竖屏 9:16 视频生成核心技术链路

在 A750 8GB 显存约束下，全流程遵循“低显存潜空间采样 $\rightarrow$ CPU/XPU 无损后处理”的极速链路：

```
[步骤 1: 视觉生成]
  ├── 人物与场景: Z-Image Turbo (832x1472 竖屏原图, 8 steps, ~36s)
  └── 工业切块图: FLUX.3 Klein (工业机械截面 / 芯片微观 / 832x1472)
       │
       ▼
[步骤 2: 动态视频]
  Wan 2.2-14B I2V (ComfyUI-GGUF, 480x832 竖屏, 49帧, 16fps)
  - 显存控制在 6.5GB，耗时 ~28-30 min/镜
       │
       ▼
[步骤 3: 画面超分与光流插帧 (FFmpeg)]
  2x Lanczos 超分至 960x1664 -> Padding 填充至 1080x1920 -> minterpolate 32fps
       │
       ▼
[步骤 4: 声音设计与自动化混音]
  VoxCPM2 旁白 + ACE-Step 脉冲 BGM + Stable Audio 瞬态音效 -> 自动 Ducking 侧链压限
       │
       ▼
[步骤 5: 母带输出]
  1080x1920 · 32fps · AAC 48kHz · H.264 MP4 (faststart)
```

---

## 二、 镜头与画面生产执行规范

### 1. 竖屏构图防崩铁律（9:16 Vertical Guard）
- **景别选择**：
  - 严禁全身远景（竖屏 480P 下人脸仅 10-15 像素，必糊成面具）；
  - 主力采用 **胸像特写 (Medium Close-Up)** 或 **大特写 (Intimate Close-Up)**，人脸占画面高度 35%~50%，确保眼珠高光与毛孔细节锐利。
- **光影增强（吸收最新光影心法）**：
  - 提示词显式引入：`overhead directional light casting subtle butterfly shadow beneath the nose, gentle side fill, sculpted cheekbones, no plastic skin, no harsh rim light`。
- **安全区布局**：
  - 核心主体置于垂直 Y 轴 20%~75% 之间；
  - 底部 25% 预留给大字号动态字幕；
  - 顶部 15% 预留给反直觉核心悬念大标题（如：【暴利真相】）。

### 2. 动效与数据图表的工程化解法（代码生成 > AI 生成）
商业科技视频不可避免需要展示股价波动、毛利对比、百分比饼图。**绝对不能用扩散模型去碰数字和文字**，必须由代码流水线生成透明图层并叠加：
- **方案**：使用 Python `matplotlib` 或轻量 HTML/CSS 页面录制 3 秒动效透明 WebM/MOV。
- **合成命令**：
  ```bash
  # 将动态图表 overlay 居中叠加在 AI 背景视频上
  ffmpeg -i ai_bg_video.mp4 -i chart_animation.mov -filter_complex "[0:v][1:v]overlay=x=(W-w)/2:y=(H-h)/2-100" -c:a copy output_shot.mp4
  ```

---

## 三、 音频设计与动态 Ducking 侧链混音

商业短视频“完播率靠视觉，信任度靠声音”。声音工程标准：

### 1. 轨道规划
1. **VO 轨（对白/旁白）**：VoxCPM2 合成，要求中性、干练、声调沉稳；目标响度 `-16.0 LUFS`。
2. **BGM 轨（垫乐）**：ACE-Step 生成科技脉冲电子（`modular synthesizer pulse, precise rhythmic tick, 116 bpm`），未避让时 `-24.0 LUFS`。
3. **SFX 轨（音效）**：
   - 00s 开场：Sub-bass hit 重低音下潜（S05，建立悬念）
   - 数据/切镜点：Clean transient click / whoosh riser（S04）

### 2. FFmpeg 自动 Ducking 脚本参数
在 `scripts/auto_audio_master.py` 中预置侧链压限滤镜链，保证**对白发声时 BGM 自动下沉 14dB，对白结束后 250ms 内平滑淡出恢复**：

```bash
# 侧链压限标准指令模板
ffmpeg -i voiceover.wav -i bgm.wav -filter_complex \
"[1:a][0:a]sidechaincompress=threshold=0.08:ratio=4:attack=20:release=250[ducked_bgm]; \
 [0:a][ducked_bgm]amix=inputs=2:duration=first:dropout_transition=2, loudnorm=I=-16:TP=-1.5:LRA=11[out]" \
-map "[out]" master_audio.wav
```

---

## 四、 自动化组装与双语分发标准流水线

针对一次制作、出海（YouTube）与国内双发的打包流程：

```powershell
# 1. 运行生产脚本导出分镜与旁白
.venv\Scripts\python.exe src/produce.py image --project bte_01 --type portrait --async
.venv\Scripts\python.exe src/produce.py video --project bte_01 --image studio_data/deliver/bte_01/anchor.png --aspect 9:16 --async

# 2. 导出 YouTube 英文母带 (带大字号英文高亮字幕)
ffmpeg -y -i final_video.mp4 -i master_en_audio.wav \
  -vf "subtitles=subs_en.srt:force_style='FontName=Montserrat Black,FontSize=20,PrimaryColour=&H00FFFFFF,OutlineColour=&H00000000,BorderStyle=3,Outline=2,Alignment=2,MarginV=180'" \
  -c:v libx264 -crf 18 -preset fast -c:a aac -b:a 192k -movflags +faststart \
  studio_data/deliver/bte_01/shorts_youtube_en.mp4

# 3. 导出国内中文母带 (带思源黑体中文字幕)
ffmpeg -y -i final_video.mp4 -i master_zh_audio.wav \
  -vf "subtitles=subs_zh.srt:force_style='FontName=Source Han Sans CN Heavy,FontSize=18,PrimaryColour=&H0000FFFF,OutlineColour=&H00000000,BorderStyle=3,Outline=2,Alignment=2,MarginV=180'" \
  -c:v libx264 -crf 18 -preset fast -c:a aac -b:a 192k -movflags +faststart \
  studio_data/deliver/bte_01/shorts_domestic_zh.mp4
```

---

## 五、 质量验收清单（发布前 3 分钟检查）

- [ ] **前 3 秒 Hook 检验**：首帧是否有高反差大标题？前 3 秒是否出现数字冲突或反直觉指控？
- [ ] **视觉安全区**：关键字幕与数据是否完全避开底部 25% 与右侧 15%？
- [ ] **音画同步与 Ducking**：旁白进入时 BGM 是否干净避让？有无人声被淹没？
- [ ] **首尾无缝 Loop**：最后一句文案能否与第一句话无缝拼接？视频结尾是否留有 0.5s 自然气口？
- [ ] **合规与版权**：`ASSET_PROVENANCE.json` 是否生成？BGM 是否为 100% 可商用模型生成？
