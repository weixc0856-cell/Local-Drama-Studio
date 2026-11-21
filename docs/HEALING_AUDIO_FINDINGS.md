# 治愈系原创配乐 / 人声 / 环境声实测（纯 CPU）

run: `studio_data/experiments/healing_reel/audio/`
试听副本（统一响度，**非生产母版**）：`audio/audition/`
全部为**原创生成**，无第三方采样、无参考音克隆，许可门禁见 `docs/AUDIO_AND_LICENSING.md`。

## 一、三臂结果

| 臂 | 引擎 | 时长 | 采样率 | 加载 | 生成 | 步数 |
|---|---|---|---|---|---|---|
| 纯音乐 | ACE-Step 1.5 XL Turbo | 42.0s | 48kHz | 14.7s | **82.8s** | 8 |
| 中文人声 | ACE-Step 1.5 XL Turbo | 60.0s | 48kHz | 18.7s | **123.2s** | 8 |
| 夜间环境声 | Stable Audio Open 1.0 | 42.0s | 44.1kHz | 1.6s | **816.1s** | 100 |

音乐参数按 ACE-Step 自己的接口显式给定：**72 bpm / F major / 4-4**，
不是靠提示词散文暗示。turbo 是 guidance-distilled，`guidance_scale` 由 pipeline 强制为 1.0。
纯音乐 = `lyrics=""` ＋ caption 里写 "instrumental"（**这条 pipeline 没有 `[inst]` token**）。
人声 = 原创中文歌词（`[verse]`/`[chorus]`）＋ `vocal_language="zh"`。

## 二、最重要的运行时结论：dtype 决定能不能跑完

第一次用 `torch_dtype=torch.bfloat16` + `.to("cpu")`：
**2 小时 15 分钟、171 CPU 分钟，零输出**，平均只占 1.3 核。已终止。

本机 1024³ matmul 实测：**bf16 1262.33ms vs fp32 3.05ms，约 414 倍**。
改 fp32 后同一条 42s 乐曲 **82.8 秒**跑完。

**纯 CPU 音频 diffusion 一律 float32。** 详见 `docs/AUDIO_AND_LICENSING.md` §5.1。

## 三、客观测量（不是听感）

| 文件 | RMS | 峰值 | 99% 能量带宽 | 99.9% 能量带宽 |
|---|---|---|---|---|
| score_acestep.wav | −17.9 dBFS | −1.0 dBFS | 1180 Hz | 6643 Hz |
| song_acestep_zh.wav | −17.5 dBFS | −1.0 dBFS | 5552 Hz | 12604 Hz |
| ambience_stableaudio.wav | **−50.0 dBFS** | −27.2 dBFS | 1553 Hz | 2721 Hz |

三条都**非静音**、时长与采样率正确。

### 需要处理的问题

1. **环境声电平极低**（RMS −50 dBFS）。原始文件在正常音量下几乎听不见，
   必须增益归一化后才能试听/使用。已生成 −16 LUFS / TP −1.5 的试听副本。
2. **纯音乐带宽偏窄**：99% 能量在 1180Hz 以下，8kHz 以上基本为零。
   felt piano + pad + 无鼓的配器本来偏暗，但 glockenspiel 应该有高频亮点却没有。
   **听感会偏闷**，需要 EQ 提亮或在 caption 里显式要 air / shimmer / bright top end。
3. **人声反而是三条里带宽最宽的**（99.9% 到 12.6kHz），
   与 caption 里"副歌进 brushed drums"一致。
4. 音乐/人声峰值 −1.0 dBFS，**高于项目 −1.5 dBTP 规格**，生产前必须过限制器。

## 四、尚未验证 / 不得当作结论

- **我无法听。** 以上全部是波形与频谱测量。
  旋律是否好听、中文咬字是否清楚、人声是否自然、环境声是否像真实夜景，
  **一律未经验证**，必须人工试听。
- 客观测量只能证明"有声音、带宽多少、电平多少"，
  **不能证明"人声唱的是那几句歌词"**。
- 环境声 100 步耗时 816s，是 25 步的约 4 倍。
  100 步是否真的比 25 步好，**没有做 A/B，不得默认更好**。
- 三条都还没进 `assets/audio/manifest.json`，未登记、未过许可门禁，
  **不得直接进成片**。

## 五、试听入口

```
studio_data/experiments/healing_reel/audio/audition/
  score_acestep_audition.wav          纯音乐 42s
  song_acestep_zh_audition.wav        中文人声 60s
  ambience_stableaudio_audition.wav   夜间环境声 42s
```

三条统一归一化到 −16 LUFS / TP −1.5，**只为公平对比**，
不是生产响度（项目规格：对白 −16、垫乐 −26 LUFS）。