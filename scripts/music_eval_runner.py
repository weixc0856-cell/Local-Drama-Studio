"""Local-Drama-Studio · Music & Audio Evaluation V1.0 Runner (music_eval_runner.py)

Strictly CPU float32 contract (zero VRAM contention with ComfyUI/GPU jobs).
Follows all constraints from Local-Drama-Studio · Music & Audio Evaluation V1.0 Specification.

Commands:
    init:         Initialize test matrix, prompts docs, reports templates, and directory tree.
    probe:        Run M01_seed1 (ACE-Step) & S01 (Stable Audio) calibration smoke tests.
    run-all:      Serial batch execution of remaining 20 samples on CPU float32.
    qc-and-blind: Run non-destructive FFmpeg QC, filter to rejected/, and create blind listening copies.
"""

from __future__ import annotations

import argparse
import csv
import json
import os
import random
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT / "src"))

import yaml  # noqa: E402
from drama_studio.paths import output_root, repo_root  # noqa: E402

EVAL_DIR = output_root() / "experiments" / "music_evaluation"
PROMPTS_DIR = EVAL_DIR / "prompts"
RAW_ACE_DIR = EVAL_DIR / "raw" / "ace_step"
RAW_STABLE_DIR = EVAL_DIR / "raw" / "stable_audio"
BLIND_DIR = EVAL_DIR / "blind"
REPORTS_DIR = EVAL_DIR / "reports"
REJECTED_DIR = EVAL_DIR / "rejected"

MATRIX_CSV = EVAL_DIR / "test_matrix.csv"
GEN_LOG_CSV = REPORTS_DIR / "generation_log.csv"
QC_CSV = REPORTS_DIR / "technical_qc.csv"
BLIND_MAP_CSV = REPORTS_DIR / "blind_mapping.csv"
SCORES_CSV = REPORTS_DIR / "listening_scores.csv"

# ---------------------------------------------------------------------------
# Path & Model Helpers
# ---------------------------------------------------------------------------

def audio_models_root() -> Path:
    cfg = repo_root() / "config" / "local-paths.yaml"
    paths = yaml.safe_load(cfg.read_text(encoding="utf-8")) if cfg.exists() else {}
    raw = (paths.get("models") or {}).get("audio_models") or "models/audio"
    p = Path(raw)
    return p if p.is_absolute() else repo_root() / p


def get_raw_path(item: dict) -> Path:
    engine = item["engine"]
    case_id = item["case_id"]
    if "ace" in engine.lower():
        return RAW_ACE_DIR / f"{case_id}.wav"
    return RAW_STABLE_DIR / f"{case_id}.wav"


# ---------------------------------------------------------------------------
# Subcommand: init
# ---------------------------------------------------------------------------

def cmd_init():
    print("=" * 80)
    print("Initializing Local-Drama-Studio Music & Audio Evaluation V1.0 Workspace")
    print("=" * 80)

    for d in [PROMPTS_DIR, RAW_ACE_DIR, RAW_STABLE_DIR, BLIND_DIR, REPORTS_DIR, REJECTED_DIR]:
        d.mkdir(parents=True, exist_ok=True)

    # 1. Prompts for ACE-Step Instrumental
    p_ace_inst = PROMPTS_DIR / "ace_step_instrumental.md"
    p_ace_inst.write_text(
        """# ACE-Step 1.5 XL Turbo · 纯器乐测试提示词档案 (M01–M05)

## M01 · 极简治愈钢琴 (Minimalist Healing Piano)
- **目标时长**: 30s
- **验证重点**: 琴键质感、自然残响、旋律舒缓度
- **参数**: 72 bpm, F major, 4/4
- **Prompt**:
  `healing minimalist solo piano, gentle felt piano keys, soft intimate touch, delicate melodic motifs, warm wooden resonance, natural spacious room reverb, emotional, calm, reflective, peaceful morning light, instrumental, high acoustic fidelity`

## M02 · 新中式民乐 (New Chinese Traditional Instrumental)
- **目标时长**: 45s
- **验证重点**: 古筝拨弦颗粒感、箫之克制气声、五声音阶意境、民族韵味留白，严禁西方流行鼓组
- **参数**: 68 bpm, G major (五声羽/角调式意象), 4/4
- **Prompt**:
  `traditional Chinese chamber music, new oriental aesthetics, elegant guzheng plucking with clear articulate timbre, soulful xiao bamboo flute with airy breathing dynamics, pentatonic melody, gentle erhu accents, spacious artistic white space, poetic, graceful, misty river landscape, pure acoustic instruments, no modern drums, no western synth, instrumental`

## M03 · 武侠史诗管弦 (Wuxia Epic Orchestral)
- **目标时长**: 45s
- **验证重点**: 大鼓打击乐、铜管/唢呐主题旋律、动态张力（前段克制 -> 中段展开 -> 后段高潮）
- **参数**: 96 bpm, D minor, 4/4
- **Prompt**:
  `cinematic wuxia epic orchestral score, heroic and melancholic, powerful Chinese battle drums percussion, poignant suona and heroic brass melody, sweeping dynamic strings crescendo, rising tension, martial arts master standing on lonely mountain peak, grand cinematic development, intense emotional climax, instrumental`

## M04 · 科技纪录片脉冲电子 (Tech Documentary Pulsing Electronic)
- **目标时长**: 45s
- **验证重点**: 节奏精密稳定、纯净电子脉冲音色、低频可控无混浊
- **参数**: 116 bpm, C minor, 4/4
- **Prompt**:
  `science and technology documentary soundtrack, modular synthesizer pulse, clean electronic arpeggios, precise steady rhythmic tick, deep controlled sub bass, crisp transient clicks, futuristic data flow, intelligent, analytical, neutral, sophisticated production, instrumental`

## M05 · 暗黑悬疑铺底 (Dark Suspense Underscore)
- **目标时长**: 30s
- **验证重点**: 悬疑低频衬底、氛围压迫感、不抢对白的陪衬能力
- **参数**: 60 bpm, A minor, 4/4
- **Prompt**:
  `dark cinematic suspense underscore, deep cello drone, uneasy bowed strings harmonics, subtle metallic sub rumble, distant clock ticking, ominous atmospheric tension, psychological thriller background, restrained dynamic, minimal melodic movement, instrumental`
""",
        encoding="utf-8",
    )

    # 2. Prompts for ACE-Step Vocal
    p_ace_vocal = PROMPTS_DIR / "ace_step_vocal.md"
    p_ace_vocal.write_text(
        """# ACE-Step 1.5 XL Turbo · 中文人声测试提示词与原创歌词档案 (V01–V03)

## V01 · 新中式抒情慢歌 (New Chinese Lyric Ballad)
- **目标时长**: 60s
- **验证重点**: 中文普通话咬字、气声、声调与旋律走向、古风自然断句
- **参数**: 68 bpm, D minor, 4/4, vocal_language="zh"
- **Prompt**:
  `Chinese traditional poetic ballad, graceful female Mandarin vocal, breathy mezzo-soprano, intimate close-mic delivery, acoustic guzheng and warm acoustic guitar, delicate strings pad, poetic melancholy, emotional depth`
- **原创测试歌词**:
```text
[verse]
青石板 细雨润苔痕
阶前落花 掩过柴门
炉上新茶 初生薄温
静听江渚 渔火微昏

[chorus]
山色如旧 浮云自卷自舒
不必问归途 风抚翠竹
案前研墨 偷得半日清福
把浮生心事 尽付草木
```

## V02 · 现代流行爆发 (Modern Pop Emotional Climax)
- **目标时长**: 60s
- **验证重点**: 高音爆发力、动态强弱对比、高音失真度、人声音色一致性
- **参数**: 78 bpm, C major, 4/4, vocal_language="zh"
- **Prompt**:
  `modern emotional pop anthem, female Mandarin lead vocal, beginning with intimate acoustic piano, building up with driving drums and soaring rock orchestra, powerful belted vocal high notes on chorus, wide dynamic range, passionate, inspiring`
- **原创测试歌词**:
```text
[verse]
时钟在空白墙面 滴答走动
那些没有回答的梦 沉在眼中
握紧手心冰冷的雨 逆风而冲
长夜的尽头 还有微风

[chorus]
就算跌入沉沦 无人相拥
我也要击碎 所有的平庸
在暴风雨中 撕开苍穹
用燃烧的光 照亮这片天空
```

## V03 · 快节奏叙事 (Fast-Paced Narrative Pop)
- **目标时长**: 45s
- **验证重点**: 吞字漏字、前后鼻音、平翘舌咬字、语速与歌词完整性
- **参数**: 108 bpm, G major, 4/4, vocal_language="zh"
- **Prompt**:
  `upbeat modern urban pop, male Mandarin vocal, rhythmic phrasing, crisp clean articulation, punchy acoustic rhythm guitar, bright electric bass, tight drum kit, cheerful, determined morning commute vibe`
- **原创测试歌词**:
```text
[verse]
穿过晨光照亮的街角 晨雾散开正好
闪烁的信号灯下 脚步匆匆奔跑
穿过喧嚣的人群 整理背包向车站靠
列车准点启动 飞驰穿过隧道

[chorus]
车窗倒映着城市的轮廓 晨风在呼啸
翻开崭新的一页 不必停步迟疑
向着远方地平线 奔跑迎着晨曦
每一声车轮轰鸣 都是前行轨迹
```
""",
        encoding="utf-8",
    )

    # 3. Prompts for Stable Audio SFX
    p_stable_sfx = PROMPTS_DIR / "stable_audio_sfx.md"
    p_stable_sfx.write_text(
        """# Stable Audio Open 1.0 · 声音设计与环境音效提示词档案 (S01–S06)

## S01 · 雨声与远雷 (Rain & Distant Thunder)
- **目标时长**: 15s
- **验证重点**: 弱信号环境音、雨点自然水滴声、低频远雷真实度
- **Prompt**: `natural ambient rain falling on leaves and wooden eaves, distant deep rolling thunder rumbling, calm atmospheric stormy nature sound, authentic field recording, high quality`
- **Negative Prompt**: `speech, music, clipping, buzzing, high frequency distortion`

## S02 · 森林风声与竹叶 (Bamboo Forest Breeze)
- **目标时长**: 15s
- **验证重点**: 避免塑料摩擦假音、自然木质竹叶沙沙声
- **Prompt**: `peaceful mountain wind blowing through a dense bamboo forest, gentle rustling bamboo leaves, soft organic wood clicks, airy natural mountain atmosphere, clean foley`
- **Negative Prompt**: `plastic noise, white noise hiss, digital artifact, music, singing`

## S03 · 赛博机械低频运转 (Cyberpunk Mechanical Hum)
- **目标时长**: 15s
- **验证重点**: 工业低频下潜、纯净机械共鸣、无相位混乱
- **Prompt**: `deep industrial sci-fi machinery hum, low frequency power generator drone, subtle rhythmic mechanical valve hiss, clean electromagnetic resonance, spaceship engine room ambience`
- **Negative Prompt**: `distortion, loud clipping, screeching, music, melody`

## S04 · 电影转场上升音 Riser (Cinematic Transition Riser)
- **目标时长**: 10s
- **验证重点**: 动态爬升曲线、高频张力无毛刺刺耳感
- **Prompt**: `cinematic transition riser, slow building sonic tension, ascending pitch crescendo, airy whoosh buildup, suspense trailer sound design element, ending on abrupt cut`
- **Negative Prompt**: `muddy low end, harsh metal scraping, music, vocal`

## S05 · 重低音冲击 Hit (Sub-bass Impact Hit)
- **目标时长**: 10s
- **验证重点**: 低频冲击能量瞬态、下潜干净、无破音数字削波
- **Prompt**: `cinematic deep sub-bass impact hit, powerful low frequency trailer slam, clean low-end boom punch with gentle sub rumble decay, movie title accent boom sound effect`
- **Negative Prompt**: `digital clipping, distorted crackle, treble harshness, speech`

## S06 · 深夜城市底噪 (Late Night City Room Tone)
- **目标时长**: 15s
- **验证重点**: 室内底噪质感、极微弱远方交通声、真实空间感
- **Prompt**: `late night urban apartment room tone, muffled distant city traffic hum through closed glass windows, subtle quiet air conditioning drift, dark peaceful solitude ambience`
- **Negative Prompt**: `loud horn, music, voices, hiss, clicks`
""",
        encoding="utf-8",
    )

    # 4. Matrix CSV: 22 Samples
    matrix_rows = [
        # M01-M05 ACE Instrumental (10)
        {"case_id": "M01_seed1", "engine": "acestep_1_5_xl", "category": "ace_instrumental", "scene": "极简治愈钢琴", "duration_s": "30", "seed": "20261124", "steps": "8", "bpm": "72", "key": "F major", "timesig": "4", "vocal_lang": "en", "lyrics": "", "prompt": "healing minimalist solo piano, gentle felt piano keys, soft intimate touch, delicate melodic motifs, warm wooden resonance, natural spacious room reverb, emotional, calm, reflective, peaceful morning light, instrumental, high acoustic fidelity", "negative_prompt": ""},
        {"case_id": "M01_seed2", "engine": "acestep_1_5_xl", "category": "ace_instrumental", "scene": "极简治愈钢琴", "duration_s": "30", "seed": "42", "steps": "8", "bpm": "72", "key": "F major", "timesig": "4", "vocal_lang": "en", "lyrics": "", "prompt": "healing minimalist solo piano, gentle felt piano keys, soft intimate touch, delicate melodic motifs, warm wooden resonance, natural spacious room reverb, emotional, calm, reflective, peaceful morning light, instrumental, high acoustic fidelity", "negative_prompt": ""},
        {"case_id": "M02_seed1", "engine": "acestep_1_5_xl", "category": "ace_instrumental", "scene": "新中式民乐", "duration_s": "45", "seed": "20261124", "steps": "8", "bpm": "68", "key": "G major", "timesig": "4", "vocal_lang": "en", "lyrics": "", "prompt": "traditional Chinese chamber music, new oriental aesthetics, elegant guzheng plucking with clear articulate timbre, soulful xiao bamboo flute with airy breathing dynamics, pentatonic melody, gentle erhu accents, spacious artistic white space, poetic, graceful, misty river landscape, pure acoustic instruments, no modern drums, no western synth, instrumental", "negative_prompt": ""},
        {"case_id": "M02_seed2", "engine": "acestep_1_5_xl", "category": "ace_instrumental", "scene": "新中式民乐", "duration_s": "45", "seed": "42", "steps": "8", "bpm": "68", "key": "G major", "timesig": "4", "vocal_lang": "en", "lyrics": "", "prompt": "traditional Chinese chamber music, new oriental aesthetics, elegant guzheng plucking with clear articulate timbre, soulful xiao bamboo flute with airy breathing dynamics, pentatonic melody, gentle erhu accents, spacious artistic white space, poetic, graceful, misty river landscape, pure acoustic instruments, no modern drums, no western synth, instrumental", "negative_prompt": ""},
        {"case_id": "M03_seed1", "engine": "acestep_1_5_xl", "category": "ace_instrumental", "scene": "武侠史诗管弦", "duration_s": "45", "seed": "20261124", "steps": "8", "bpm": "96", "key": "D minor", "timesig": "4", "vocal_lang": "en", "lyrics": "", "prompt": "cinematic wuxia epic orchestral score, heroic and melancholic, powerful Chinese battle drums percussion, poignant suona and heroic brass melody, sweeping dynamic strings crescendo, rising tension, martial arts master standing on lonely mountain peak, grand cinematic development, intense emotional climax, instrumental", "negative_prompt": ""},
        {"case_id": "M03_seed2", "engine": "acestep_1_5_xl", "category": "ace_instrumental", "scene": "武侠史诗管弦", "duration_s": "45", "seed": "42", "steps": "8", "bpm": "96", "key": "D minor", "timesig": "4", "vocal_lang": "en", "lyrics": "", "prompt": "cinematic wuxia epic orchestral score, heroic and melancholic, powerful Chinese battle drums percussion, poignant suona and heroic brass melody, sweeping dynamic strings crescendo, rising tension, martial arts master standing on lonely mountain peak, grand cinematic development, intense emotional climax, instrumental", "negative_prompt": ""},
        {"case_id": "M04_seed1", "engine": "acestep_1_5_xl", "category": "ace_instrumental", "scene": "科技纪录片脉冲电子", "duration_s": "45", "seed": "20261124", "steps": "8", "bpm": "116", "key": "C minor", "timesig": "4", "vocal_lang": "en", "lyrics": "", "prompt": "science and technology documentary soundtrack, modular synthesizer pulse, clean electronic arpeggios, precise steady rhythmic tick, deep controlled sub bass, crisp transient clicks, futuristic data flow, intelligent, analytical, neutral, sophisticated production, instrumental", "negative_prompt": ""},
        {"case_id": "M04_seed2", "engine": "acestep_1_5_xl", "category": "ace_instrumental", "scene": "科技纪录片脉冲电子", "duration_s": "45", "seed": "42", "steps": "8", "bpm": "116", "key": "C minor", "timesig": "4", "vocal_lang": "en", "lyrics": "", "prompt": "science and technology documentary soundtrack, modular synthesizer pulse, clean electronic arpeggios, precise steady rhythmic tick, deep controlled sub bass, crisp transient clicks, futuristic data flow, intelligent, analytical, neutral, sophisticated production, instrumental", "negative_prompt": ""},
        {"case_id": "M05_seed1", "engine": "acestep_1_5_xl", "category": "ace_instrumental", "scene": "暗黑悬疑铺底", "duration_s": "30", "seed": "20261124", "steps": "8", "bpm": "60", "key": "A minor", "timesig": "4", "vocal_lang": "en", "lyrics": "", "prompt": "dark cinematic suspense underscore, deep cello drone, uneasy bowed strings harmonics, subtle metallic sub rumble, distant clock ticking, ominous atmospheric tension, psychological thriller background, restrained dynamic, minimal melodic movement, instrumental", "negative_prompt": ""},
        {"case_id": "M05_seed2", "engine": "acestep_1_5_xl", "category": "ace_instrumental", "scene": "暗黑悬疑铺底", "duration_s": "30", "seed": "42", "steps": "8", "bpm": "60", "key": "A minor", "timesig": "4", "vocal_lang": "en", "lyrics": "", "prompt": "dark cinematic suspense underscore, deep cello drone, uneasy bowed strings harmonics, subtle metallic sub rumble, distant clock ticking, ominous atmospheric tension, psychological thriller background, restrained dynamic, minimal melodic movement, instrumental", "negative_prompt": ""},

        # V01-V03 ACE Vocal (6)
        {"case_id": "V01_seed1", "engine": "acestep_1_5_xl", "category": "ace_vocal", "scene": "新中式抒情慢歌", "duration_s": "60", "seed": "20261124", "steps": "8", "bpm": "68", "key": "D minor", "timesig": "4", "vocal_lang": "zh", "lyrics": "[verse]\n青石板 细雨润苔痕\n阶前落花 掩过柴门\n炉上新茶 初生薄温\n静听江渚 渔火微昏\n\n[chorus]\n山色如旧 浮云自卷自舒\n不必问归途 风抚翠竹\n案前研墨 偷得半日清福\n把浮生心事 尽付草木", "prompt": "Chinese traditional poetic ballad, graceful female Mandarin vocal, breathy mezzo-soprano, intimate close-mic delivery, acoustic guzheng and warm acoustic guitar, delicate strings pad, poetic melancholy, emotional depth", "negative_prompt": ""},
        {"case_id": "V01_seed2", "engine": "acestep_1_5_xl", "category": "ace_vocal", "scene": "新中式抒情慢歌", "duration_s": "60", "seed": "42", "steps": "8", "bpm": "68", "key": "D minor", "timesig": "4", "vocal_lang": "zh", "lyrics": "[verse]\n青石板 细雨润苔痕\n阶前落花 掩过柴门\n炉上新茶 初生薄温\n静听江渚 渔火微昏\n\n[chorus]\n山色如旧 浮云自卷自舒\n不必问归途 风抚翠竹\n案前研墨 偷得半日清福\n把浮生心事 尽付草木", "prompt": "Chinese traditional poetic ballad, graceful female Mandarin vocal, breathy mezzo-soprano, intimate close-mic delivery, acoustic guzheng and warm acoustic guitar, delicate strings pad, poetic melancholy, emotional depth", "negative_prompt": ""},
        {"case_id": "V02_seed1", "engine": "acestep_1_5_xl", "category": "ace_vocal", "scene": "现代流行爆发", "duration_s": "60", "seed": "20261124", "steps": "8", "bpm": "78", "key": "C major", "timesig": "4", "vocal_lang": "zh", "lyrics": "[verse]\n时钟在空白墙面 滴答走动\n那些没有回答的梦 沉在眼中\n握紧手心冰冷的雨 逆风而冲\n长夜的尽头 还有微风\n\n[chorus]\n就算跌入沉沦 无人相拥\n我也要击碎 所有的平庸\n在暴风雨中 撕开苍穹\n用燃烧的光 照亮这片天空", "prompt": "modern emotional pop anthem, female Mandarin lead vocal, beginning with intimate acoustic piano, building up with driving drums and soaring rock orchestra, powerful belted vocal high notes on chorus, wide dynamic range, passionate, inspiring", "negative_prompt": ""},
        {"case_id": "V02_seed2", "engine": "acestep_1_5_xl", "category": "ace_vocal", "scene": "现代流行爆发", "duration_s": "60", "seed": "42", "steps": "8", "bpm": "78", "key": "C major", "timesig": "4", "vocal_lang": "zh", "lyrics": "[verse]\n时钟在空白墙面 滴答走动\n那些没有回答的梦 沉在眼中\n握紧手心冰冷的雨 逆风而冲\n长夜的尽头 还有微风\n\n[chorus]\n就算跌入沉沦 无人相拥\n我也要击碎 所有的平庸\n在暴风雨中 撕开苍穹\n用燃烧的光 照亮这片天空", "prompt": "modern emotional pop anthem, female Mandarin lead vocal, beginning with intimate acoustic piano, building up with driving drums and soaring rock orchestra, powerful belted vocal high notes on chorus, wide dynamic range, passionate, inspiring", "negative_prompt": ""},
        {"case_id": "V03_seed1", "engine": "acestep_1_5_xl", "category": "ace_vocal", "scene": "快节奏叙事", "duration_s": "45", "seed": "20261124", "steps": "8", "bpm": "108", "key": "G major", "timesig": "4", "vocal_lang": "zh", "lyrics": "[verse]\n穿过晨光照亮的街角 晨雾散开正好\n闪烁的信号灯下 脚步匆匆奔跑\n穿过喧嚣的人群 整理背包向车站靠\n列车准点启动 飞驰穿过隧道\n\n[chorus]\n车窗倒映着城市的轮廓 晨风在呼啸\n翻开崭新的一页 不必停步迟疑\n向着远方地平线 奔跑迎着晨曦\n每一声车轮轰鸣 都是前行轨迹", "prompt": "upbeat modern urban pop, male Mandarin vocal, rhythmic phrasing, crisp clean articulation, punchy acoustic rhythm guitar, bright electric bass, tight drum kit, cheerful, determined morning commute vibe", "negative_prompt": ""},
        {"case_id": "V03_seed2", "engine": "acestep_1_5_xl", "category": "ace_vocal", "scene": "快节奏叙事", "duration_s": "45", "seed": "42", "steps": "8", "bpm": "108", "key": "G major", "timesig": "4", "vocal_lang": "zh", "lyrics": "[verse]\n穿过晨光照亮的街角 晨雾散开正好\n闪烁的信号灯下 脚步匆匆奔跑\n穿过喧嚣的人群 整理背包向车站靠\n列车准点启动 飞驰穿过隧道\n\n[chorus]\n车窗倒映着城市的轮廓 晨风在呼啸\n翻开崭新的一页 不必停步迟疑\n向着远方地平线 奔跑迎着晨曦\n每一声车轮轰鸣 都是前行轨迹", "prompt": "upbeat modern urban pop, male Mandarin vocal, rhythmic phrasing, crisp clean articulation, punchy acoustic rhythm guitar, bright electric bass, tight drum kit, cheerful, determined morning commute vibe", "negative_prompt": ""},

        # S01-S06 Stable Audio SFX (6)
        {"case_id": "S01", "engine": "stable_audio_open_1_0", "category": "stable_sfx", "scene": "雨声与远雷", "duration_s": "15", "seed": "20261124", "steps": "25", "bpm": "", "key": "", "timesig": "", "vocal_lang": "", "lyrics": "", "prompt": "natural ambient rain falling on leaves and wooden eaves, distant deep rolling thunder rumbling, calm atmospheric stormy nature sound, authentic field recording, high quality", "negative_prompt": "speech, music, clipping, buzzing, high frequency distortion"},
        {"case_id": "S02", "engine": "stable_audio_open_1_0", "category": "stable_sfx", "scene": "森林风声与竹叶", "duration_s": "15", "seed": "20261124", "steps": "25", "bpm": "", "key": "", "timesig": "", "vocal_lang": "", "lyrics": "", "prompt": "peaceful mountain wind blowing through a dense bamboo forest, gentle rustling bamboo leaves, soft organic wood clicks, airy natural mountain atmosphere, clean foley", "negative_prompt": "plastic noise, white noise hiss, digital artifact, music, singing"},
        {"case_id": "S03", "engine": "stable_audio_open_1_0", "category": "stable_sfx", "scene": "赛博机械低频运转", "duration_s": "15", "seed": "20261124", "steps": "25", "bpm": "", "key": "", "timesig": "", "vocal_lang": "", "lyrics": "", "prompt": "deep industrial sci-fi machinery hum, low frequency power generator drone, subtle rhythmic mechanical valve hiss, clean electromagnetic resonance, spaceship engine room ambience", "negative_prompt": "distortion, loud clipping, screeching, music, melody"},
        {"case_id": "S04", "engine": "stable_audio_open_1_0", "category": "stable_sfx", "scene": "电影转场上升音 Riser", "duration_s": "10", "seed": "20261124", "steps": "25", "bpm": "", "key": "", "timesig": "", "vocal_lang": "", "lyrics": "", "prompt": "cinematic transition riser, slow building sonic tension, ascending pitch crescendo, airy whoosh buildup, suspense trailer sound design element, ending on abrupt cut", "negative_prompt": "muddy low end, harsh metal scraping, music, vocal"},
        {"case_id": "S05", "engine": "stable_audio_open_1_0", "category": "stable_sfx", "scene": "重低音冲击 Hit", "duration_s": "10", "seed": "20261124", "steps": "25", "bpm": "", "key": "", "timesig": "", "vocal_lang": "", "lyrics": "", "prompt": "cinematic deep sub-bass impact hit, powerful low frequency trailer slam, clean low-end boom punch with gentle sub rumble decay, movie title accent boom sound effect", "negative_prompt": "digital clipping, distorted crackle, treble harshness, speech"},
        {"case_id": "S06", "engine": "stable_audio_open_1_0", "category": "stable_sfx", "scene": "深夜城市底噪", "duration_s": "15", "seed": "20261124", "steps": "25", "bpm": "", "key": "", "timesig": "", "vocal_lang": "", "lyrics": "", "prompt": "late night urban apartment room tone, muffled distant city traffic hum through closed glass windows, subtle quiet air conditioning drift, dark peaceful solitude ambience", "negative_prompt": "loud horn, music, voices, hiss, clicks"},
    ]

    with open(MATRIX_CSV, "w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=list(matrix_rows[0].keys()))
        writer.writeheader()
        writer.writerows(matrix_rows)
    print(f"[+] Wrote 22 test matrix cases to: {MATRIX_CSV}")

    # 5. README.md
    readme_path = EVAL_DIR / "README.md"
    readme_path.write_text(
        """# Local-Drama-Studio · Music & Audio Evaluation V1.0

验证现有纯 CPU 商业许可音乐模型（ACE-Step 1.5 XL Turbo & Stable Audio Open 1.0）能否生产可用于正式短视频的原创配乐、人声与音效资产。

## 规格概述
- **计划测试样本**: 22 条
  - ACE-Step 纯器乐: 10 条 (5 场景 × 2 Seeds)
  - ACE-Step 中文人声: 6 条 (3 场景 × 2 Seeds，含原创歌词)
  - Stable Audio 声音设计: 6 条 (短音效 / 环境音)
- **执行环境**: 纯 CPU (`torch.float32`)，使用 `runtime\\ComfyUI\\.venv\\Scripts\\python.exe`
- **严禁**: 严禁占用 Intel Arc A750 GPU (保留给生图/视频)，严禁使用 `bfloat16` (CPU 下会劣化 400x)

## 目录结构
```
studio_data/experiments/music_evaluation/
├── README.md                  # 本说明
├── test_matrix.csv            # 22 条基线参数总表
├── prompts/                   # 提示词与歌词归档
│   ├── ace_step_instrumental.md
│   ├── ace_step_vocal.md
│   └── stable_audio_sfx.md
├── raw/                       # 原始未修改音频 (单点真理)
│   ├── ace_step/
│   └── stable_audio/
├── blind/                     # 盲听平衡副本 (-16 LUFS 规范化)
├── reports/                   # 执行报告与质检数据
│   ├── generation_log.csv     # 生成耗时与状态日志
│   ├── technical_qc.csv       # FFmpeg 硬素质检表
│   ├── blind_mapping.csv      # 盲听编号映射 (保密)
│   ├── listening_scores.csv   # 人工盲听评分表
│   └── video_mix_review.md    # 真实视频模板混音验收报告
└── rejected/                  # 质检未通过文件隔离区
```

## 执行流程
```powershell
# 1. 运行首批探测校准样本 (M01_seed1 与 S01)
runtime\\ComfyUI\\.venv\\Scripts\\python.exe scripts/music_eval_runner.py probe

# 2. 串行运行剩余 20 条样本 (纯 CPU float32)
runtime\\ComfyUI\\.venv\\Scripts\\python.exe scripts/music_eval_runner.py run-all

# 3. 运行技术质检与盲听集构建
runtime\\ComfyUI\\.venv\\Scripts\\python.exe scripts/music_eval_runner.py qc-and-blind
```
""",
        encoding="utf-8",
    )

    # 6. video_mix_review.md template
    vm_review = REPORTS_DIR / "video_mix_review.md"
    vm_review.write_text(
        """# 第三关：真实视频实战混音验收报告 (Video Mix Review)

从盲听候选池（总分 ≥12 分或 9-11 分特异音效）中精选 4–5 条候选音频，放入三大标准视频模板进行真实混音实测。

## 验收视频模板

### 1. 科普视频 (Knowledge / Documentary)
- **候选配乐 ID**:
- **对白清晰度**: 对白是否被音乐频段遮蔽？
- **背景耐听度**: 循环或长时间播放是否疲劳？
- **实战结论**: [通过 / 需 EQ 调整 / 淘汰]

### 2. 古风剧情 (Traditional / Historical Drama)
- **候选配乐 ID**:
- **民乐画面贴合度**: 箫/筝与山水仕女画面的意境协调度如何？
- **情绪推动力**: 剧情起承转合是否成立？
- **实战结论**: [通过 / 需剪辑调整 / 淘汰]

### 3. 科技短片 (Tech / Industrial Reel)
- **候选配乐 ID**:
- **节奏与转场**: 电子脉冲、Riser 与 Hit 切镜点是否咬合？
- **低频干净度**: 在手机与监听耳机下的低频表现如何？
- **实战结论**: [通过 / 需压限调整 / 淘汰]

---

## 最终入库注册记录 (入 assets/audio/manifest.json)
通过第三关实战验收的资产方可登入 `assets/audio/manifest.json`，结论同步更新至 `docs/HEALING_AUDIO_FINDINGS.md`。
""",
        encoding="utf-8",
    )

    # 7. Blank listening scores template
    blank_scores = [
        {"blind_id": f"BLIND_{i:02d}", "semantic_fit": "", "timbre_authenticity": "", "structure_completeness": "", "total_score": "", "vocal_missing_words": "", "vocal_tone_errors": "", "vocal_swallowed": "", "vocal_distortion": "", "vocal_masking": "", "lyrics_melody_fit": "", "decision": "PENDING", "notes": ""}
        for i in range(1, 23)
    ]
    with open(SCORES_CSV, "w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=list(blank_scores[0].keys()))
        writer.writeheader()
        writer.writerows(blank_scores)

    print("[+] Workspace initialized successfully.")


# ---------------------------------------------------------------------------
# Generation Engines (CPU float32)
# ---------------------------------------------------------------------------

_ACE_PIPE = None
_STABLE_PIPE = None


def get_ace_pipe():
    global _ACE_PIPE
    if _ACE_PIPE is None:
        import torch
        from diffusers import AceStepPipeline

        model_dir = audio_models_root() / "acestep-v15-xl-turbo-diffusers"
        if not model_dir.exists():
            raise SystemExit(f"ACE-Step model not found at {model_dir}")
        print(f"[Load] Loading ACE-Step 1.5 XL Turbo on CPU (torch.float32)...", flush=True)
        t0 = time.time()
        _ACE_PIPE = AceStepPipeline.from_pretrained(str(model_dir), torch_dtype=torch.float32)
        _ACE_PIPE = _ACE_PIPE.to("cpu")
        print(f"[Load] ACE-Step loaded in {time.time() - t0:.1f}s", flush=True)
    return _ACE_PIPE


def get_stable_pipe():
    global _STABLE_PIPE
    if _STABLE_PIPE is None:
        import torch
        from diffusers import StableAudioPipeline

        model_dir = audio_models_root() / "stable-audio-open-1.0"
        if not model_dir.exists():
            raise SystemExit(f"Stable Audio Open model not found at {model_dir}")
        print(f"[Load] Loading Stable Audio Open 1.0 on CPU (torch.float32)...", flush=True)
        t0 = time.time()
        _STABLE_PIPE = StableAudioPipeline.from_pretrained(str(model_dir), torch_dtype=torch.float32)
        _STABLE_PIPE = _STABLE_PIPE.to("cpu")
        print(f"[Load] Stable Audio loaded in {time.time() - t0:.1f}s", flush=True)
    return _STABLE_PIPE


def run_acestep_sample(item: dict) -> dict:
    import torch
    import soundfile as sf

    out_path = get_raw_path(item)
    pipe = get_ace_pipe()
    seconds = float(item["duration_s"])
    steps = int(item.get("steps") or 8)
    seed = int(item["seed"])
    bpm = int(item.get("bpm") or 72)
    key = item.get("key") or "C major"
    timesig = str(item.get("timesig") or "4")
    vocal_lang = item.get("vocal_lang") or "en"
    lyrics = item.get("lyrics") or ""
    prompt = item["prompt"]

    print(f"\n>>> Running ACE-Step [{item['case_id']}] · {item['scene']} · {seconds}s · Seed {seed} · {bpm}bpm {key} (CPU float32)", flush=True)
    t0 = time.time()
    generator = torch.Generator(device="cpu").manual_seed(seed)

    kwargs = dict(
        prompt=prompt,
        lyrics=lyrics,
        vocal_language=vocal_lang,
        audio_duration=seconds,
        num_inference_steps=steps,
        bpm=bpm,
        keyscale=key,
        timesignature=timesig,
        task_type="text2music",
        generator=generator,
    )

    result = pipe(**kwargs)
    gen_s = time.time() - t0
    audio = result.audios[0]
    sr = getattr(pipe.vae, "sampling_rate", 48000)

    out_path.parent.mkdir(parents=True, exist_ok=True)
    sf.write(str(out_path), audio.T.float().cpu().numpy(), sr)

    print(f"[+] Output: {out_path.name} ({gen_s:.1f}s, {out_path.stat().st_size / 1024 / 1024:.2f}MB, {sr}Hz)", flush=True)
    rec = {
        "case_id": item["case_id"],
        "engine": "acestep_1_5_xl",
        "path": str(out_path),
        "duration_s": seconds,
        "sample_rate": sr,
        "steps": steps,
        "seed": seed,
        "generate_s": round(gen_s, 1),
        "status": "SUCCESS",
    }
    log_generation(rec)
    return rec


def run_stable_sample(item: dict) -> dict:
    import torch
    import soundfile as sf

    out_path = get_raw_path(item)
    pipe = get_stable_pipe()
    seconds = float(item["duration_s"])
    steps = int(item.get("steps") or 25)
    seed = int(item["seed"])
    prompt = item["prompt"]
    neg_prompt = item.get("negative_prompt") or "clipping, glitch, distortion, buzzing"

    print(f"\n>>> Running Stable Audio [{item['case_id']}] · {item['scene']} · {seconds}s · {steps} steps · Seed {seed} (CPU float32)", flush=True)
    t0 = time.time()
    generator = torch.Generator(device="cpu").manual_seed(seed)

    result = pipe(
        prompt=prompt,
        negative_prompt=neg_prompt,
        num_inference_steps=steps,
        audio_end_in_s=seconds,
        generator=generator,
    )
    gen_s = time.time() - t0
    audio = result.audios[0]
    sr = 44100

    out_path.parent.mkdir(parents=True, exist_ok=True)
    sf.write(str(out_path), audio.T.float().cpu().numpy(), sr)

    print(f"[+] Output: {out_path.name} ({gen_s:.1f}s, {out_path.stat().st_size / 1024 / 1024:.2f}MB, {sr}Hz)", flush=True)
    rec = {
        "case_id": item["case_id"],
        "engine": "stable_audio_open_1_0",
        "path": str(out_path),
        "duration_s": seconds,
        "sample_rate": sr,
        "steps": steps,
        "seed": seed,
        "generate_s": round(gen_s, 1),
        "status": "SUCCESS",
    }
    log_generation(rec)
    return rec


def log_generation(rec: dict):
    GEN_LOG_CSV.parent.mkdir(parents=True, exist_ok=True)
    fieldnames = ["timestamp", "case_id", "engine", "duration_s", "sample_rate", "steps", "seed", "generate_s", "status", "path"]
    exists = GEN_LOG_CSV.exists()
    with open(GEN_LOG_CSV, "a", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        if not exists:
            writer.writeheader()
        writer.writerow({
            "timestamp": time.strftime("%Y-%m-%d %H:%M:%S"),
            **rec
        })


def load_matrix() -> list[dict]:
    if not MATRIX_CSV.exists():
        cmd_init()
    with open(MATRIX_CSV, "r", encoding="utf-8-sig") as f:
        return list(csv.DictReader(f))


# ---------------------------------------------------------------------------
# Subcommand: probe
# ---------------------------------------------------------------------------

def cmd_probe(force: bool = False):
    print("=" * 80)
    print("Running Calibration Probe Tests (M01_seed1 & S01)")
    print("=" * 80)
    matrix = load_matrix()
    m01 = next(m for m in matrix if m["case_id"] == "M01_seed1")
    s01 = next(m for m in matrix if m["case_id"] == "S01")

    # M01_seed1
    out_m01 = get_raw_path(m01)
    if out_m01.exists() and not force:
        print(f"[Skip] {m01['case_id']} already generated at {out_m01.name}")
    else:
        run_acestep_sample(m01)

    # S01
    out_s01 = get_raw_path(s01)
    if out_s01.exists() and not force:
        print(f"[Skip] {s01['case_id']} already generated at {out_s01.name}")
    else:
        run_stable_sample(s01)

    print("\n[+] Calibration Probe completed. Review reports/generation_log.csv for exact timings.")


# ---------------------------------------------------------------------------
# Subcommand: run-all
# ---------------------------------------------------------------------------

def cmd_run_all(force: bool = False):
    print("=" * 80)
    print("Running Serial Batch Generation of Remaining Samples on CPU float32")
    print("=" * 80)
    matrix = load_matrix()

    for item in matrix:
        out_path = get_raw_path(item)
        if out_path.exists() and not force:
            print(f"[Skip] {item['case_id']} exists, skipping.")
            continue

        if "ace" in item["engine"].lower():
            run_acestep_sample(item)
        else:
            run_stable_sample(item)

    print("\n[+] All 22 samples generation batch completed.")


# ---------------------------------------------------------------------------
# Subcommand: qc-and-blind
# ---------------------------------------------------------------------------

def cmd_qc_and_blind():
    print("=" * 80)
    print("Executing Non-Destructive FFmpeg QC & Blind Audition Set Creation")
    print("=" * 80)
    matrix = load_matrix()

    qc_results = []
    temp_dir = EVAL_DIR / "_qc_temp"
    temp_dir.mkdir(parents=True, exist_ok=True)
    qualified_items = []

    for item in matrix:
        raw_path = get_raw_path(item)
        case_id = item["case_id"]
        if not raw_path.exists():
            continue

        print(f"QC checking [{case_id}] {raw_path.name}...")
        # 1. ffprobe
        probe_cmd = [
            "ffprobe", "-v", "error", "-show_entries",
            "format=duration,size,bit_rate:stream=sample_rate,channels,codec_name",
            "-of", "json", str(raw_path)
        ]
        probe_proc = subprocess.run(probe_cmd, capture_output=True, text=True)
        if probe_proc.returncode != 0:
            rejection_path = REJECTED_DIR / raw_path.name
            shutil.copy2(raw_path, rejection_path)
            qc_results.append({
                "case_id": case_id, "engine": item["engine"], "scene": item["scene"],
                "target_duration_s": item["duration_s"], "actual_duration_s": 0,
                "sample_rate": 0, "channels": 0, "integrated_lufs": -99, "true_peak_dbtp": 0,
                "loudness_range_lu": 0, "verdict": "REJECTED",
                "notes": f"Corrupted file: {probe_proc.stderr[:80]}"
            })
            continue

        probe_data = json.loads(probe_proc.stdout)
        fmt = probe_data.get("format", {})
        stream = (probe_data.get("streams") or [{}])[0]
        actual_dur = float(fmt.get("duration", 0))
        sr = int(stream.get("sample_rate", 0))
        channels = int(stream.get("channels", 0))

        # 2. EBU R128 Loudness & True Peak
        ebur_cmd = [
            "ffmpeg", "-nostats", "-i", str(raw_path),
            "-filter_complex", "ebur128=peak=true", "-f", "null", "-"
        ]
        ebur_proc = subprocess.run(ebur_cmd, capture_output=True, text=True)
        ebur_out = ebur_proc.stderr

        i_lufs = re.search(r"Integrated loudness:\s+I:\s+([-\d.]+)\s+LUFS", ebur_out)
        tp_dbtp = re.search(r"True peak:\s+Peak:\s+([-\d.]+)\s+dBFS", ebur_out)
        lra_lu = re.search(r"Loudness range:\s+LRA:\s+([-\d.]+)\s+LU", ebur_out)

        i_val = float(i_lufs.group(1)) if i_lufs else -99.0
        tp_val = float(tp_dbtp.group(1)) if tp_dbtp else 0.0
        lra_val = float(lra_lu.group(1)) if lra_lu else 0.0

        # 3. Low energy silence check via temp +30dB gain copy
        temp_gain = temp_dir / f"gain_{case_id}.wav"
        gain_cmd = [
            "ffmpeg", "-y", "-i", str(raw_path),
            "-af", "volume=30dB", "-c:a", "pcm_s16le", str(temp_gain)
        ]
        subprocess.run(gain_cmd, capture_output=True)

        silence_cmd = [
            "ffmpeg", "-nostats", "-i", str(temp_gain),
            "-af", "silencedetect=noise=-25dB:d=1.0", "-f", "null", "-"
        ]
        silence_proc = subprocess.run(silence_cmd, capture_output=True, text=True)
        silence_found = "silence_start" in silence_proc.stderr

        if temp_gain.exists():
            temp_gain.unlink()

        verdict = "PASS"
        notes = []
        if tp_val > 0.5:
            verdict = "REJECTED"
            notes.append(f"HardClipping(TP={tp_val}dBTP > 0.5)")
            shutil.copy2(raw_path, REJECTED_DIR / raw_path.name)
        elif tp_val > 0.0:
            notes.append(f"TruePeakWarning({tp_val}dBTP)")

        target_dur = float(item["duration_s"])
        if abs(actual_dur - target_dur) > 3.0:
            notes.append(f"DurationMismatch({actual_dur:.1f}s vs {target_dur}s)")

        if silence_found:
            notes.append("LowEnergySilenceDetected(ReviewContext)")

        if not notes:
            notes.append("Clean")

        qc_results.append({
            "case_id": case_id,
            "engine": item["engine"],
            "scene": item["scene"],
            "target_duration_s": target_dur,
            "actual_duration_s": round(actual_dur, 2),
            "sample_rate": sr,
            "channels": channels,
            "integrated_lufs": i_val,
            "true_peak_dbtp": tp_val,
            "loudness_range_lu": lra_val,
            "verdict": verdict,
            "notes": "; ".join(notes),
        })

        if verdict == "PASS":
            qualified_items.append((item, raw_path))

    if temp_dir.exists():
        shutil.rmtree(temp_dir, ignore_errors=True)

    # Save QC CSV
    if qc_results:
        with open(QC_CSV, "w", encoding="utf-8-sig", newline="") as f:
            writer = csv.DictWriter(f, fieldnames=list(qc_results[0].keys()))
            writer.writeheader()
            writer.writerows(qc_results)
    print(f"[+] Technical QC Report written to: {QC_CSV}")

    # Create Blind Audition Set
    if not qualified_items:
        print("[!] No qualified samples found for blind audition.")
        return

    BLIND_DIR.mkdir(parents=True, exist_ok=True)
    shuffled = list(qualified_items)
    random.seed(20261124)
    random.shuffle(shuffled)

    mappings = []
    print(f"Creating blind audition set for {len(shuffled)} qualified samples (-16 LUFS balanced)...")
    for idx, (item, raw_path) in enumerate(shuffled, start=1):
        blind_id = f"BLIND_{idx:02d}"
        blind_wav = BLIND_DIR / f"{blind_id}.wav"

        # -16 LUFS / TP -1.5 loudnorm
        cmd = [
            "ffmpeg", "-y", "-i", str(raw_path),
            "-af", "loudnorm=I=-16:TP=-1.5:LRA=11",
            "-ar", "48000", str(blind_wav)
        ]
        subprocess.run(cmd, capture_output=True)

        mappings.append({
            "blind_id": blind_id,
            "case_id": item["case_id"],
            "engine": item["engine"],
            "category": item["category"],
            "scene": item["scene"],
            "seed": item["seed"],
            "blind_path": str(blind_wav),
            "raw_path": str(raw_path),
        })

    with open(BLIND_MAP_CSV, "w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=list(mappings[0].keys()))
        writer.writeheader()
        writer.writerows(mappings)

    print(f"[+] Blind audition files saved to: {BLIND_DIR}")
    print(f"[+] Private Blind Mapping saved to: {BLIND_MAP_CSV} (Keep hidden during evaluation!)")
    print(f"[+] Blank Listening Scores table ready at: {SCORES_CSV}")


# ---------------------------------------------------------------------------
# CLI Entrypoint
# ---------------------------------------------------------------------------

def main():
    parser = argparse.ArgumentParser(description="Local-Drama-Studio Audio Evaluation V1.0 Runner")
    subparsers = parser.add_subparsers(dest="command", required=True)

    subparsers.add_parser("init", help="Generate 22 test matrix cases, prompts docs, reports templates, and directory tree")

    probe_p = subparsers.add_parser("probe", help="Run calibration probe on M01_seed1 & S01")
    probe_p.add_argument("--force", action="store_true", help="Force regenerate probe files")

    run_all_p = subparsers.add_parser("run-all", help="Serial batch generation of remaining 20 samples on CPU float32")
    run_all_p.add_argument("--force", action="store_true", help="Force regenerate existing files")

    subparsers.add_parser("qc-and-blind", help="Execute non-destructive QC, isolate rejected files, and build blind audition set")

    args = parser.parse_args()

    if args.command == "init":
        cmd_init()
    elif args.command == "probe":
        cmd_probe(force=args.force)
    elif args.command == "run-all":
        cmd_run_all(force=args.force)
    elif args.command == "qc-and-blind":
        cmd_qc_and_blind()


if __name__ == "__main__":
    main()
