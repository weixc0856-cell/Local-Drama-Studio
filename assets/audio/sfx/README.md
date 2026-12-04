# SFX 资产（自生成，2026-11-04）

四条程序化音效，使用 FFmpeg 合成，无第三方采样：

| 文件 | 用途 | 时长 | 状态 |
|---|---|---|---|
| `sfx_wind_soft_30s.wav` | 高空/云海风声 | 30 s | `APPROVED`（听感 PENDING） |
| `sfx_water_flow_20s.wav` | 江面/水声 | 20 s | `APPROVED`（听感 PENDING） |
| `sfx_chime_single_6s.wav` | 单声钟磬 | 6 s | `APPROVED`（听感 PENDING） |
| `sfx_whoosh_2s.wav` | 转场风声 | 2 s | `APPROVED`（听感 PENDING） |

- 48 kHz / mono / PCM s16le；SHA-256 在 `assets/audio/manifest.json`。
- 由 `scripts/make_sfx.py` 重建；WAV 本地保留。
- `APPROVED` 只代表权利清晰；人工听感与与 BGM/旁白的相对响度仍待审。

## 环境底噪扩充（2026-12-03，Stable Audio Open 1.0）

模型生成，非第三方采样。Stability Community License，年营收 <100 万美元商用免费。
纯 CPU float32，25 步。**全部 `PENDING`，人工听感通过后才可改 `APPROVED` 进成片。**

| 文件 | 场景 | 时长 | 状态 |
|---|---|---|---|
| `amb_rainy_bookstore_30s.wav` | 雨天书店 | 30 s | `PENDING`（听感待审） |
| `amb_street_cafe_30s.wav` | 街头咖啡馆 | 30 s | `PENDING`（听感待审） |
| `amb_ginkgo_bench_30s.wav` | 银杏长椅 | 30 s | `PENDING`（听感待审） |
| `amb_vintage_tram_30s.wav` | 老式电车 | 30 s | `PENDING`（听感待审） |
| `amb_flower_shop_door_30s.wav` | 花店木门 | 30 s | `PENDING`（听感待审） |
| `amb_seaside_lighthouse_30s.wav` | 海边灯塔 | 30 s | `PENDING`（听感待审） |
| `amb_afternoon_bakery_30s.wav` | 午后烘焙店 | 30 s | `PENDING`（听感待审） |
| `amb_dusk_footbridge_30s.wav` | 黄昏天桥 | 30 s | `PENDING`（听感待审） |
