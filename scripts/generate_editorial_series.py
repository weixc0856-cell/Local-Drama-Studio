#!/usr/bin/env python3
"""Generate 2K 3:4 editorial portrait series + magazine prompt breakdown cards + review boards.

Final issues go under deliver/editorial_portrait_series/<issue>/.
Use --draft to write review assets under experiments/editorial_portrait_series/<issue>/.
All paths resolve through drama_studio.paths.
  - portraits/   : Clean 2K (1536x2048) Z-Image Turbo native portraits
  - covers/      : Clean portraits with minimal corner editorial stamp (never touching face)
  - cards/       : 1536x2048 magazine-style structured prompt breakdown cards (SIL OFL 1.1 fonts)
  - boards/      : Contact sheets for board-first review
  - manifest.json: Full metadata, prompts, seeds, and timing
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import sys
import time
from pathlib import Path
from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageFont, ImageOps

REPO_ROOT = Path(__file__).resolve().parents[1]
SRC_DIR = REPO_ROOT / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

import produce  # noqa: E402
from drama_studio.paths import dated_output, output_location, resolve_asset  # noqa: E402

WIDTH = 1536
HEIGHT = 2048

ISSUES: dict[str, list[dict]] = {
    "issue_01": [
    {
        "id": "01_warm_sunlight",
        "title_cn": "01 / 暖阳树影 · 日杂胶片",
        "tags_cn": ["暖阳树影", "日杂氛围", "清透逆光"],
        "seed": 20261201,
        "prompt": (
            "A candid editorial portrait of a radiant young East Asian woman with a unique "
            "harmonious facial structure, natural effortless beauty, glowing skin with fine pores "
            "and subtle freckles, warm genuine smile, wind-blown dark hair strands catching sunlight. "
            "Wearing a cream linen shirt, minimalist gold jewelry. Bathed in golden hour sunlight, "
            "dappled tree shadows across her face, sunlit balcony with soft blurred greenery. "
            "Shot on medium format film, Kodak Portra 400, 85mm f/1.4, shallow depth of field, "
            "soft film grain, Kinfolk magazine editorial style, warm color grading, sharp focus on eyes."
        ),
        "breakdown": [
            ("主体与神态", "Radiant young East Asian woman, glowing skin with fine pores & subtle freckles, warm genuine smile, wind-blown dark hair"),
            ("服装与造型", "Cream linen shirt, minimalist gold jewelry"),
            ("光影与环境", "Golden hour sunlight, dappled tree shadows across her face, sunlit balcony with soft blurred greenery"),
            ("镜头与质感", "Medium format film, Kodak Portra 400, 85mm f/1.4, shallow DoF, Kinfolk editorial style"),
        ],
    },
    {
        "id": "02_summer_coast",
        "title_cn": "02 / 盛夏海风 · 法式电影",
        "tags_cn": ["盛夏海风", "法式胶片", "松弛抓拍"],
        "seed": 20261202,
        "prompt": (
            "Cinematic film still of a charming young East Asian woman by the sunlit coast, "
            "bright expressive eyes, subtle warm blush, healthy sun-kissed glow, carefree joyful expression, messy updo "
            "with loose tendrils blowing in the sea breeze. Wearing a vintage white cotton sundress. "
            "Sparkling turquoise ocean bokeh in the background, bright afternoon sun flare. "
            "Shot on 35mm Arriflex cinema camera, Kodak Vision3 500T, anamorphic lens flare, "
            "vibrant natural colors, authentic film texture, Wong Kar-wai and French New Wave aesthetic."
        ),
        "breakdown": [
            ("主体与神态", "Charming young East Asian woman, bright expressive eyes, subtle warm blush & sun-kissed glow, messy updo in sea breeze"),
            ("服装与造型", "Vintage white cotton sundress"),
            ("光影与环境", "Sunlit coast, sparkling turquoise ocean bokeh, bright afternoon sun flare"),
            ("镜头与质感", "35mm Arriflex, Kodak Vision3 500T, anamorphic lens flare, French New Wave aesthetic"),
        ],
    },
    {
        "id": "03_bookstore_afternoon",
        "title_cn": "03 / 午后书店 · 知性文艺",
        "tags_cn": ["午后书店", "知性高级", "柔光质感"],
        "seed": 20261203,
        "prompt": (
            "High fashion magazine portrait of an elegant young East Asian woman sitting near a large "
            "sunlit window in a vintage bookstore, serene confident gaze, delicate bone structure, "
            "clean dewy makeup. Wearing an oversized beige cashmere sweater, resting her chin lightly on "
            "one hand, a closed vintage book on the wooden table. Warm afternoon sunbeams illuminating "
            "floating dust motes, rich wooden bookshelves softly out of focus. Hasselblad X2D 100C, "
            "90mm lens, f/2.0, natural window lighting, editorial color palette, unretouched candid "
            "editorial photography, natural skin texture, organic film grain."
        ),
        "breakdown": [
            ("主体与神态", "Elegant young East Asian woman, serene confident gaze, delicate bone structure, clean dewy makeup"),
            ("服装与造型", "Oversized beige cashmere sweater, resting chin on hand, closed vintage book on table"),
            ("光影与环境", "Large sunlit bookstore window, warm afternoon sunbeams & dust motes, wooden bookshelves"),
            ("镜头与质感", "Hasselblad X2D 100C, 90mm f/2.0, natural window lighting, organic film grain"),
        ],
    },
    {
        "id": "04_after_rain",
        "title_cn": "04 / 雨后檐下 · 清冷胶片",
        "tags_cn": ["雨后檐下", "清冷胶片", "松弛抓拍"],
        "seed": 20261204,
        "prompt": (
            "Candid 35mm film portrait of a quiet young East Asian woman standing under a cafe awning "
            "after rain, soft natural overcast daylight on her face, unretouched skin with natural "
            "texture, gentle thoughtful expression, slightly tousled dark hair. Wearing an oversized "
            "washed cotton shirt. Softly blurred wet street and green leaves in the background. "
            "Shot on Leica M6, 50mm f/2, Kodak Portra 400, organic film grain, muted natural tones, "
            "unposed editorial snapshot."
        ),
        "breakdown": [
            ("主体与神态", "Quiet young East Asian woman, unretouched natural skin texture, thoughtful expression, tousled hair"),
            ("服装与造型", "Oversized washed cotton shirt"),
            ("光影与环境", "Under cafe awning after rain, overcast daylight, softly blurred wet street & green leaves"),
            ("镜头与质感", "Leica M6, 50mm f/2, Kodak Portra 400, organic film grain, unposed editorial snapshot"),
        ],
    },
    {
        "id": "05_coastal_sunset",
        "title_cn": "05 / 日落海边 · 法式胶片",
        "tags_cn": ["日落海边", "逆光发丝", "法式胶片"],
        "seed": 20261205,
        "prompt": (
            "Editorial medium close-up portrait of a graceful young East Asian woman leaning casually "
            "against a white seaside railing at sunset, soft gentle smile, serene expressive eyes "
            "looking slightly off-camera, warm golden rim light glowing along her hair and shoulders, "
            "wind-blown loose dark hair strands. Wearing an effortless oversized cream linen shirt over "
            "a white camisole, delicate gold necklace. Softly blurred shimmering ocean waves and pastel "
            "orange-pink twilight sky in the background. Shot on medium format film camera, 85mm f/1.4 "
            "lens, Kodak Portra 400, shallow depth of field, natural skin texture, organic film grain, "
            "Kinfolk and French New Wave editorial aesthetic."
        ),
        "breakdown": [
            ("主体与神态", "Graceful young East Asian woman, soft gentle smile, serene expressive eyes, wind-blown loose hair"),
            ("服装与造型", "Oversized cream linen shirt over white camisole, delicate gold necklace"),
            ("光影与环境", "Leaning against seaside railing at sunset, golden rim light on hair, blurred shimmering ocean"),
            ("镜头与质感", "Medium format film, 85mm f/1.4, Kodak Portra 400, shallow DoF, French New Wave aesthetic"),
        ],
    },
    {
        "id": "06_morning_flower_shop",
        "title_cn": "06 / 晨光花店 · 法式田园",
        "tags_cn": ["晨光花店", "高调明媚", "法式田园"],
        "seed": 20261206,
        "prompt": (
            "Editorial portrait of a lovely young East Asian woman standing amidst fresh colorful blooms "
            "in a Parisian-style flower shop, warm radiant smile, delicate features. Wearing a clean "
            "tailored pastel yellow linen dress. Strong directional morning sunbeams streaming through "
            "glass doors, high contrast shadows, creamy bokeh of roses and eucalyptus. "
            "Contax 645, Carl Zeiss Planar 80mm f/2, Kodak Portra 400, organic film grain, Vogue lifestyle editorial."
        ),
        "breakdown": [
            ("主体与神态", "Lovely young East Asian woman amidst fresh blooms, warm radiant smile, delicate features"),
            ("服装与造型", "Clean tailored pastel yellow linen dress"),
            ("光影与环境", "Parisian flower shop, strong directional morning sunbeams, high contrast shadows"),
            ("镜头与质感", "Contax 645, Zeiss Planar 80mm f/2, Kodak Portra 400, organic film grain"),
        ],
    },
    {
        "id": "07_rooftop_sunset",
        "title_cn": "07 / 都市天台 · 千禧晚霞",
        "tags_cn": ["天台晚霞", "千禧胶片", "氛围侧颜"],
        "seed": 20261207,
        "prompt": (
            "Cinematic side-profile portrait of a captivating young East Asian woman on an urban rooftop "
            "at sunset, glowing warm rim light outlining her hair and profile, calm hopeful expression, "
            "natural skin texture. Wearing a minimalist black camisole and denim jacket draped over "
            "shoulders. Soft pastel pink and orange twilight sky with blurred city skyline lights "
            "starting to glow. Shot on 35mm film, Fujifilm Superia 400, 85mm lens, authentic grain, "
            "atmospheric depth, modern cinema still."
        ),
        "breakdown": [
            ("主体与神态", "Captivating young East Asian woman in side-profile, calm hopeful expression, natural skin texture"),
            ("服装与造型", "Minimalist black camisole with denim jacket draped over shoulders"),
            ("光影与环境", "Urban rooftop at sunset, glowing warm rim light, pastel pink-orange twilight & city lights"),
            ("镜头与质感", "35mm film, Fujifilm Superia 400, 85mm lens, authentic grain, modern cinema still"),
        ],
    },
    {
        "id": "08_art_gallery",
        "title_cn": "08 / 艺术画廊 · 极简光影",
        "tags_cn": ["极简光影", "艺术画廊", "高级时装"],
        "seed": 20261208,
        "prompt": (
            "Minimalist high-fashion editorial portrait of a poised young East Asian woman inside a "
            "modern concrete and glass art gallery, striking sharp sunlight and geometric architectural "
            "shadows across the wall behind her, bright confident eyes, clean natural beauty. "
            "Wearing a tailored white blazer and trousers, hands tucked loosely in trouser pockets. "
            "Crisp bright daylight, high dynamic range, clean composition with generous negative space. "
            "Phase One IQ4 150MP, Schneider 80mm LS, crisp editorial lighting, Harper's Bazaar aesthetic."
        ),
        "breakdown": [
            ("主体与神态", "Poised young East Asian woman, bright confident eyes, clean natural beauty"),
            ("服装与造型", "Tailored white blazer & trousers, hands tucked loosely in trouser pockets"),
            ("光影与环境", "Concrete & glass art gallery, sharp geometric architectural shadows, generous negative space"),
            ("镜头与质感", "Phase One IQ4 150MP, Schneider 80mm LS, crisp editorial lighting, Harper's Bazaar aesthetic"),
        ],
    },
    ],
    "issue_02": [
        {
            "id": "01_ginkgo_amber",
            "title_cn": "01 / 银杏暖金 · 秋日电影",
            "tags_cn": ["银杏暖金", "秋日电影", "逆光发丝"],
            "seed": 20261211,
            "prompt": (
                "Editorial medium close-up portrait of a radiant young East Asian woman standing beneath "
                "sunlit golden ginkgo trees in autumn, warm genuine smile, clear expressive eyes, golden "
                "afternoon sunlight creating a glowing halo along her wind-blown dark hair. Wearing a soft "
                "camel turtleneck sweater and minimalist gold hoop earrings. Creamy bokeh of bright yellow "
                "ginkgo leaves in the background, warm dappled light on her face. Shot on medium format "
                "film camera, Kodak Portra 400, 85mm f/1.4 lens, shallow depth of field, natural skin "
                "texture, organic film grain, Kinfolk autumn editorial style."
            ),
            "breakdown": [
                ("主体与神态", "Radiant young East Asian woman, warm genuine smile, clear expressive eyes, wind-blown dark hair"),
                ("服装与造型", "Soft camel turtleneck sweater, minimalist gold hoop earrings"),
                ("光影与环境", "Sunlit golden ginkgo trees, afternoon rim light halo, creamy yellow bokeh"),
                ("镜头与质感", "Medium format film, Kodak Portra 400, 85mm f/1.4, shallow DoF, Kinfolk editorial style"),
            ],
        },
        {
            "id": "02_retro_cafe",
            "title_cn": "02 / 复古咖啡馆 · 琥珀窗光",
            "tags_cn": ["复古咖啡馆", "琥珀窗光", "法式慵懒"],
            "seed": 20261212,
            "prompt": (
                "Candid 35mm film portrait of an effortless young East Asian woman seated by a vintage "
                "Parisian cafe window in late afternoon, serene gentle gaze looking out the glass, warm "
                "amber sunlight illuminating half of her face, natural skin texture with subtle freckles, "
                "loose low bun with soft face-framing tendrils. Wearing an oversized dark brown corduroy "
                "blazer over a cream silk blouse. Warm blurred wooden interior and soft street reflections "
                "outside. Shot on Leica M6, 50mm Summilux f/1.4, Kodak Gold 200 aesthetic, rich warm tones, "
                "authentic film grain, French New Wave cinema still."
            ),
            "breakdown": [
                ("主体与神态", "Effortless young East Asian woman, serene gentle gaze, loose low bun with soft tendrils"),
                ("服装与造型", "Oversized dark brown corduroy blazer over cream silk blouse"),
                ("光影与环境", "Vintage Parisian cafe window, warm amber directional sunlight, blurred wooden interior"),
                ("镜头与质感", "Leica M6, 50mm Summilux f/1.4, Kodak Gold 200, rich warm tones, French New Wave still"),
            ],
        },
        {
            "id": "03_sunset_overpass",
            "title_cn": "03 / 落日天桥 · 王家卫胶片风",
            "tags_cn": ["落日天桥", "港风胶片", "迷离光影"],
            "seed": 20261213,
            "prompt": (
                "Cinematic film still of a captivating young East Asian woman standing on an urban "
                "pedestrian overpass at dusk, looking back over her shoulder with a calm nostalgic "
                "expression, warm orange sunset glow and early neon city lights reflecting softly in her "
                "eyes, wind-swept dark hair. Wearing a vintage washed black leather jacket over a ribbed "
                "white tank top. Blurred warm traffic light trails and twilight city skyline in the "
                "background. Shot on 35mm Arriflex cinema camera, Cinestill 800T film stock, 85mm lens, "
                "subtle halation, organic grain, Wong Kar-wai movie aesthetic."
            ),
            "breakdown": [
                ("主体与神态", "Captivating young East Asian woman, looking back over shoulder, nostalgic expression, wind-swept hair"),
                ("服装与造型", "Vintage washed black leather jacket over ribbed white tank top"),
                ("光影与环境", "Urban overpass at dusk, warm sunset & early neon reflections, blurred twilight city lights"),
                ("镜头与质感", "35mm cinema camera, Cinestill 800T, 85mm lens, subtle halation, Wong Kar-wai aesthetic"),
            ],
        },
        {
            "id": "04_misty_tea_terrace",
            "title_cn": "04 / 晨雾茶园 · 清透日系胶片",
            "tags_cn": ["晨雾茶园", "清透日系", "森系呼吸感"],
            "seed": 20261224,
            "prompt": (
                "Airy editorial medium close-up portrait of a graceful young East Asian woman standing on "
                "a misty hillside tea terrace in early morning, soft gentle smile, radiant translucent skin, "
                "soft airy dark hair with loose strands catching the golden dawn light. Wearing a refined "
                "sage green ribbed knit cardigan and delicate minimalist gold earrings. Soft golden morning "
                "sunbeams breaking through cool mist over lush green hills in the background. Shot on "
                "Fujifilm GFX 100S, Fujifilm Pro 400H color profile, 85mm f/1.4 lens, creamy bokeh, "
                "clean pastel tones, Kinfolk lifestyle editorial photography."
            ),
            "breakdown": [
                ("主体与神态", "Graceful young East Asian woman, soft gentle smile, airy dark hair in dawn light"),
                ("服装与造型", "Refined sage green ribbed knit cardigan, delicate minimalist gold earrings"),
                ("光影与环境", "Misty hillside tea terrace at dawn, golden sunbeams breaking through cool mist"),
                ("镜头与质感", "Fujifilm GFX 100S, Pro 400H profile, 85mm f/1.4, pastel tones, Kinfolk editorial"),
            ],
        },
        {
            "id": "05_stone_balcony",
            "title_cn": "05 / 老洋房露台 · 复古油画质感",
            "tags_cn": ["老洋房露台", "复古油画", "优雅静谧"],
            "seed": 20261215,
            "prompt": (
                "High-fashion editorial portrait of a poised young East Asian woman on a classic stone "
                "balcony with climbing ivy at golden hour, gentle confident expression, warm directional "
                "sunlight sculpting her delicate cheekbones, hair styled in soft natural waves. Wearing an "
                "off-white vintage lace-trimmed blouse and pearl stud earrings. Warm aged stucco wall and "
                "dappled sunlight shadows behind her. Shot on Hasselblad X2D 100C, 90mm f/2.5 lens, Kodak "
                "Portra 160 aesthetic, painterly warm shadows, Vogue editorial portrait."
            ),
            "breakdown": [
                ("主体与神态", "Poised young East Asian woman, gentle confident expression, soft natural wavy hair"),
                ("服装与造型", "Off-white vintage lace-trimmed blouse, pearl stud earrings"),
                ("光影与环境", "Classic stone balcony with ivy, golden hour directional sunlight, aged stucco wall"),
                ("镜头与质感", "Hasselblad X2D 100C, 90mm f/2.5, Kodak Portra 160, painterly warm shadows, Vogue portrait"),
            ],
        },
        {
            "id": "06_library_corridor",
            "title_cn": "06 / 图书馆长廊 · 学院知性风",
            "tags_cn": ["图书馆长廊", "学院知性", "静谧光影"],
            "seed": 20261226,
            "prompt": (
                "Editorial portrait of an intellectual young East Asian woman standing in a sunlit "
                "classical library corridor, calm thoughtful gaze toward the camera, natural unretouched "
                "skin texture, neat half-up dark hair. Wearing a tailored dark espresso wool blazer "
                "over a soft ivory cashmere turtleneck, minimalist gold stud earrings. Tall arched "
                "windows casting soft geometric daylight beams across dark oak bookshelves in the "
                "background. Shot on Contax 645, Carl Zeiss Planar 80mm f/2, Kodak Portra 400, crisp "
                "focus on eyes, timeless academic editorial aesthetic."
            ),
            "breakdown": [
                ("主体与神态", "Intellectual young East Asian woman, calm thoughtful gaze, neat half-up dark hair"),
                ("服装与造型", "Tailored dark espresso wool blazer over soft ivory cashmere turtleneck, gold studs"),
                ("光影与环境", "Sunlit classical library corridor, arched window daylight beams, dark oak bookshelves"),
                ("镜头与质感", "Contax 645, Zeiss Planar 80mm f/2, Kodak Portra 400, timeless academic editorial"),
            ],
        },
        {
            "id": "07_pampas_sunset",
            "title_cn": "07 / 芦苇荡日落 · 旷野松弛感",
            "tags_cn": ["芦苇荡日落", "旷野松弛", "暖调逆光"],
            "seed": 20261227,
            "prompt": (
                "Candid outdoor film portrait of a carefree young East Asian woman amidst tall golden "
                "pampas grass at sunset, soft gentle closed-lip smile, serene expressive eyes, glowing "
                "amber backlight illuminating flying hair strands and golden reeds around her. Wearing a "
                "cozy oatmeal chunky knit sweater. Soft blurred sunset horizon with warm peach and gold "
                "sky tones. Shot on 35mm film camera, 85mm f/1.4 lens, Kodak Ektar 100 warm tones, shallow "
                "depth of field, authentic film grain, poetic cinema still."
            ),
            "breakdown": [
                ("主体与神态", "Carefree young East Asian woman, soft gentle smile, glowing hair strands in breeze"),
                ("服装与造型", "Cozy oatmeal chunky knit sweater"),
                ("光影与环境", "Tall golden pampas grass at sunset, amber backlight, soft peach-gold horizon"),
                ("镜头与质感", "35mm film, 85mm f/1.4, Kodak Ektar 100, shallow DoF, poetic cinema still"),
            ],
        },
        {
            "id": "08_gallery_plaster",
            "title_cn": "08 / 美术馆白墙 · 冷暖撞色大片",
            "tags_cn": ["美术馆白墙", "冷暖撞色", "极简高级"],
            "seed": 20261228,
            "prompt": (
                "Minimalist high-fashion editorial portrait of an elegant young East Asian woman against "
                "a clean gallery plaster wall, striking warm late-afternoon sunbeam cutting diagonally "
                "across the cool shaded wall behind her, serene poised expression, sleek low ponytail. "
                "Wearing a minimalist burgundy silk turtleneck top. Clean architectural composition with "
                "generous negative space and sharp light-shadow contrast. Shot on Phase One IQ4 150MP, "
                "Schneider 80mm LS, crisp editorial lighting, clean minimalist fashion photography, "
                "no text, no magazine title."
            ),
            "breakdown": [
                ("主体与神态", "Elegant young East Asian woman, serene poised expression, sleek low ponytail"),
                ("服装与造型", "Minimalist burgundy silk turtleneck top"),
                ("光影与环境", "Clean gallery plaster wall, diagonal warm sunbeam vs cool shadow, generous negative space"),
                ("镜头与质感", "Phase One IQ4 150MP, Schneider 80mm LS, crisp lighting, minimalist fashion photography"),
            ],
        },
    ],
    "issue_03": [
        {
            "id": "01_glass_lobby",
            "title_cn": "01 / 玻璃大堂 · 冷银晨光",
            "tags_cn": ["冷银晨光", "炭灰西装", "通勤开场"],
            "seed": 20261241,
            "prompt": (
                "Adult East Asian office professional in her early thirties, composed expression, walking naturally across the polished stone lobby with a slim document folder. "
                "She wears a charcoal fitted blazer, white poplin shirt and charcoal knee-length pencil skirt, sheer matte black tights from below the skirt hem to the toes, closed-toe black pumps. "
                "Location: a glass office lobby with silver morning light and brushed steel columns. Lighting: cool silver daylight, restrained Portra 400 palette. "
                "Vertical full-length fashion portrait, shoes visible, eye-level 50mm lens, realistic skin texture and fine film grain."
            ),
            "breakdown": [
                ("主体与神态", "Adult East Asian office professional in her early thirties, composed expression, walking naturally across the polished stone lobby with a slim document folder"),
                ("服装与造型", "a charcoal fitted blazer, white poplin shirt and charcoal knee-length pencil skirt, sheer matte black tights from below the skirt hem to the toes, closed-toe black pumps"),
                ("光影与环境", "a glass office lobby with silver morning light and brushed steel columns; cool silver daylight, restrained Portra 400 palette"),
                ("镜头与质感", "Vertical full-length fashion portrait, shoes visible, eye-level 50mm lens, realistic skin texture and fine film grain"),
            ],
        },
        {
            "id": "02_meeting_room",
            "title_cn": "02 / 会议室 · 百叶窗光",
            "tags_cn": ["百叶窗光", "深蓝套装", "午前会议"],
            "seed": 20261242,
            "prompt": (
                "Adult East Asian office professional in her early thirties, composed expression, standing beside the conference table, one hand resting lightly on a closed notebook. "
                "She wears a navy tailored skirt suit and pale blue silk blouse, sheer matte black tights from below the skirt hem to the toes, closed-toe black pumps. "
                "Location: a quiet boardroom with walnut furniture and striped light from venetian blinds. Lighting: warm striped sunlight and muted navy shadows. "
                "Vertical full-length fashion portrait, shoes visible, eye-level 50mm lens, realistic skin texture and fine film grain."
            ),
            "breakdown": [
                ("主体与神态", "Adult East Asian office professional in her early thirties, composed expression, standing beside the conference table, one hand resting lightly on a closed notebook"),
                ("服装与造型", "a navy tailored skirt suit and pale blue silk blouse, sheer matte black tights from below the skirt hem to the toes, closed-toe black pumps"),
                ("光影与环境", "a quiet boardroom with walnut furniture and striped light from venetian blinds; warm striped sunlight and muted navy shadows"),
                ("镜头与质感", "Vertical full-length fashion portrait, shoes visible, eye-level 50mm lens, realistic skin texture and fine film grain"),
            ],
        },
        {
            "id": "03_elevator",
            "title_cn": "03 / 电梯厅 · 金属反光",
            "tags_cn": ["金属反光", "黑色剪裁", "镜面纵深"],
            "seed": 20261243,
            "prompt": (
                "Adult East Asian office professional in her early thirties, composed expression, waiting casually at the elevator, slim leather work tote at her side. "
                "She wears a black single-breasted blazer and knee-length straight skirt with a pearl-gray blouse, sheer matte black tights from below the skirt hem to the toes, closed-toe black pumps. "
                "Location: a brushed bronze elevator foyer with a matte limestone floor. Lighting: warm bronze reflections and soft neutral skin tones. "
                "Vertical full-length fashion portrait, shoes visible, eye-level 50mm lens, realistic skin texture and fine film grain."
            ),
            "breakdown": [
                ("主体与神态", "Adult East Asian office professional in her early thirties, composed expression, waiting casually at the elevator, slim leather work tote at her side"),
                ("服装与造型", "a black single-breasted blazer and knee-length straight skirt with a pearl-gray blouse, sheer matte black tights from below the skirt hem to the toes, closed-toe black pumps"),
                ("光影与环境", "a brushed bronze elevator foyer with a matte limestone floor; warm bronze reflections and soft neutral skin tones"),
                ("镜头与质感", "Vertical full-length fashion portrait, shoes visible, eye-level 50mm lens, realistic skin texture and fine film grain"),
            ],
        },
        {
            "id": "04_window_desk",
            "title_cn": "04 / 窗边工位 · 午后暖影",
            "tags_cn": ["午后暖影", "米灰西装", "窗边静帧"],
            "seed": 20261244,
            "prompt": (
                "Adult East Asian office professional in her early thirties, composed expression, seated upright sideways at the desk, both feet grounded and a notebook in hand. "
                "She wears a greige tailored jacket, ivory blouse and dark brown knee-length skirt, sheer matte black tights from below the skirt hem to the toes, closed-toe black pumps. "
                "Location: a corner office with a linen shade, oak desk and a skyline beyond the window. Lighting: soft afternoon light and warm honey highlights. "
                "Vertical full-length fashion portrait, shoes visible, eye-level 50mm lens, realistic skin texture and fine film grain."
            ),
            "breakdown": [
                ("主体与神态", "Adult East Asian office professional in her early thirties, composed expression, seated upright sideways at the desk, both feet grounded and a notebook in hand"),
                ("服装与造型", "a greige tailored jacket, ivory blouse and dark brown knee-length skirt, sheer matte black tights from below the skirt hem to the toes, closed-toe black pumps"),
                ("光影与环境", "a corner office with a linen shade, oak desk and a skyline beyond the window; soft afternoon light and warm honey highlights"),
                ("镜头与质感", "Vertical full-length fashion portrait, shoes visible, eye-level 50mm lens, realistic skin texture and fine film grain"),
            ],
        },
        {
            "id": "05_rain_crossing",
            "title_cn": "05 / 雨后街口 · 霓虹倒影",
            "tags_cn": ["霓虹倒影", "灰褐风衣", "雨后通勤"],
            "seed": 20261245,
            "prompt": (
                "Adult East Asian office professional in her early thirties, composed expression, crossing the street with a closed umbrella and structured work bag. "
                "She wears a taupe belted trench over a charcoal knee-length skirt and white blouse, sheer matte black tights from below the skirt hem to the toes, closed-toe black pumps. "
                "Location: a downtown crosswalk at blue hour with rain-dark pavement and subtle storefront reflections. Lighting: blue ambient light, muted amber reflections, cinematic 35mm color. "
                "Vertical full-length fashion portrait, shoes visible, eye-level 50mm lens, realistic skin texture and fine film grain."
            ),
            "breakdown": [
                ("主体与神态", "Adult East Asian office professional in her early thirties, composed expression, crossing the street with a closed umbrella and structured work bag"),
                ("服装与造型", "a taupe belted trench over a charcoal knee-length skirt and white blouse, sheer matte black tights from below the skirt hem to the toes, closed-toe black pumps"),
                ("光影与环境", "a downtown crosswalk at blue hour with rain-dark pavement and subtle storefront reflections; blue ambient light, muted amber reflections, cinematic 35mm color"),
                ("镜头与质感", "Vertical full-length fashion portrait, shoes visible, eye-level 50mm lens, realistic skin texture and fine film grain"),
            ],
        },
        {
            "id": "06_stone_arcade",
            "title_cn": "06 / 石廊 · 斜阳过肩",
            "tags_cn": ["斜阳过肩", "细纹套装", "建筑光影"],
            "seed": 20261246,
            "prompt": (
                "Adult East Asian office professional in her early thirties, composed expression, pausing mid-stride and glancing toward late sunlight. "
                "She wears a charcoal pinstripe blazer, ivory shirt and matching knee-length skirt, sheer matte black tights from below the skirt hem to the toes, closed-toe black pumps. "
                "Location: a limestone arcade outside the office, long shadows repeating between columns. Lighting: low golden sidelight and cool stone shadows. "
                "Vertical full-length fashion portrait, shoes visible, eye-level 50mm lens, realistic skin texture and fine film grain."
            ),
            "breakdown": [
                ("主体与神态", "Adult East Asian office professional in her early thirties, composed expression, pausing mid-stride and glancing toward late sunlight"),
                ("服装与造型", "a charcoal pinstripe blazer, ivory shirt and matching knee-length skirt, sheer matte black tights from below the skirt hem to the toes, closed-toe black pumps"),
                ("光影与环境", "a limestone arcade outside the office, long shadows repeating between columns; low golden sidelight and cool stone shadows"),
                ("镜头与质感", "Vertical full-length fashion portrait, shoes visible, eye-level 50mm lens, realistic skin texture and fine film grain"),
            ],
        },
        {
            "id": "07_office_lounge",
            "title_cn": "07 / 办公休息区 · 琥珀灯",
            "tags_cn": ["琥珀灯", "酒红衬衫", "暮色室内"],
            "seed": 20261247,
            "prompt": (
                "Adult East Asian office professional in her early thirties, composed expression, seated with a closed portfolio resting beside her and feet naturally together. "
                "She wears a burgundy silk blouse, black tailored knee-length skirt and a charcoal blazer draped over the bench, sheer matte black tights from below the skirt hem to the toes, closed-toe black pumps. "
                "Location: an office lounge with a walnut bench and amber wall sconces. Lighting: tungsten practicals against deep brown shadows. "
                "Vertical full-length fashion portrait, shoes visible, eye-level 50mm lens, realistic skin texture and fine film grain."
            ),
            "breakdown": [
                ("主体与神态", "Adult East Asian office professional in her early thirties, composed expression, seated with a closed portfolio resting beside her and feet naturally together"),
                ("服装与造型", "a burgundy silk blouse, black tailored knee-length skirt and a charcoal blazer draped over the bench, sheer matte black tights from below the skirt hem to the toes, closed-toe black pumps"),
                ("光影与环境", "an office lounge with a walnut bench and amber wall sconces; tungsten practicals against deep brown shadows"),
                ("镜头与质感", "Vertical full-length fashion portrait, shoes visible, eye-level 50mm lens, realistic skin texture and fine film grain"),
            ],
        },
        {
            "id": "08_night_bridge",
            "title_cn": "08 / 天桥夜景 · 冷暖交界",
            "tags_cn": ["冷暖交界", "墨灰长外套", "下班夜色"],
            "seed": 20261248,
            "prompt": (
                "Adult East Asian office professional in her early thirties, composed expression, standing near the glass rail, turning toward the city lights with her work tote. "
                "She wears a dark gray wool coat worn open over a black knee-length skirt suit, sheer matte black tights from below the skirt hem to the toes, closed-toe black pumps. "
                "Location: an enclosed glass skybridge with the night skyline softly glowing behind it. Lighting: cold blue window light and soft warm interior light. "
                "Vertical full-length fashion portrait, shoes visible, eye-level 50mm lens, realistic skin texture and fine film grain."
            ),
            "breakdown": [
                ("主体与神态", "Adult East Asian office professional in her early thirties, composed expression, standing near the glass rail, turning toward the city lights with her work tote"),
                ("服装与造型", "a dark gray wool coat worn open over a black knee-length skirt suit, sheer matte black tights from below the skirt hem to the toes, closed-toe black pumps"),
                ("光影与环境", "an enclosed glass skybridge with the night skyline softly glowing behind it; cold blue window light and soft warm interior light"),
                ("镜头与质感", "Vertical full-length fashion portrait, shoes visible, eye-level 50mm lens, realistic skin texture and fine film grain"),
            ],
        },
    ],
}


def _resolve_font(rel_path: str, size: int, fallback: ImageFont.ImageFont | None = None) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    path = resolve_asset(rel_path, REPO_ROOT)
    if path.is_file():
        return ImageFont.truetype(str(path), size)
    return fallback if fallback is not None else ImageFont.load_default()


def _load_fonts() -> dict[str, ImageFont.ImageFont]:
    serif_bold = _resolve_font("assets/fonts/source-han-serif-cn/SourceHanSerifCN-Bold.otf", 52)
    sans_reg = _resolve_font("assets/fonts/source-han-sans-cn/SourceHanSansCN-Regular.otf", 30)
    sans_med = _resolve_font("assets/fonts/source-han-sans-cn/SourceHanSansCN-Medium.otf", 30, sans_reg)
    return {
        "masthead": _resolve_font("assets/fonts/playfairdisplay/PlayfairDisplay.ttf", 32, serif_bold),
        "title": serif_bold,
        "tag": _resolve_font("assets/fonts/source-han-sans-cn/SourceHanSansCN-Medium.otf", 30, sans_med),
        "section": _resolve_font("assets/fonts/source-han-serif-cn/SourceHanSerifCN-Bold.otf", 28, serif_bold),
        "label": _resolve_font("assets/fonts/source-han-sans-cn/SourceHanSansCN-Medium.otf", 28, sans_med),
        "body": _resolve_font("assets/fonts/source-han-sans-cn/SourceHanSansCN-Regular.otf", 28, sans_reg),
        "footer": _resolve_font("assets/fonts/source-han-sans-cn/SourceHanSansCN-Regular.otf", 24, sans_reg),
        "cover_stamp": _resolve_font("assets/fonts/playfairdisplay/PlayfairDisplay.ttf", 28, serif_bold),
    }


def _wrap_text(draw: ImageDraw.ImageDraw, text: str, font: ImageFont.ImageFont, max_w: int) -> list[str]:
    lines: list[str] = []
    for paragraph in text.split("\n"):
        words = paragraph.split(" ")
        current = ""
        for word in words:
            candidate = f"{current} {word}".strip()
            bbox = draw.textbbox((0, 0), candidate, font=font)
            if (bbox[2] - bbox[0]) <= max_w:
                current = candidate
            else:
                if current:
                    lines.append(current)
                current = word
        if current:
            lines.append(current)
    return lines


def apply_film_finish(src_path: Path, dst_path: Path, grain_alpha: float = 0.14, black_lift: int = 4) -> None:
    """Apply subtle ISO 800 organic film grain (Overlay) and +4 black-point lift."""
    img = Image.open(src_path).convert("RGB")
    if black_lift > 0:
        scale = (255.0 - black_lift) / 255.0
        lut = [int(round(black_lift + i * scale)) for i in range(256)] * 3
        img = img.point(lut)

    w, h = img.size
    grain_l = Image.effect_noise((max(1, w // 2), max(1, h // 2)), 18.0).resize(
        (w, h), Image.Resampling.BILINEAR
    )
    grain_rgb = Image.merge("RGB", (grain_l, grain_l, grain_l))
    overlaid = ImageChops.overlay(img, grain_rgb)
    finished = Image.blend(img, overlaid, grain_alpha)
    dst_path.parent.mkdir(parents=True, exist_ok=True)
    finished.save(dst_path)


def generate_cover_stamp(image_path: Path, output_path: Path, issue_text: str, fonts: dict) -> None:
    """Create a minimal corner-stamped cover with a subtle bottom 8% gradient for contrast."""
    img = Image.open(image_path).convert("RGB")
    if img.size != (WIDTH, HEIGHT):
        img = ImageOps.fit(img, (WIDTH, HEIGHT), method=Image.Resampling.LANCZOS, centering=(0.5, 0.12))

    overlay = Image.new("RGBA", (WIDTH, HEIGHT), (0, 0, 0, 0))
    draw = ImageDraw.Draw(overlay)

    # Bottom 8% subtle dark gradient so white corner text stays crisp over bright waves/clothes
    grad_h = int(HEIGHT * 0.08)
    for dy in range(grad_h):
        alpha = int(125 * (dy / max(1, grad_h - 1)) ** 1.4)
        y = HEIGHT - grad_h + dy
        draw.line([(0, y), (WIDTH, y)], fill=(12, 12, 14, alpha))

    stamp = issue_text.upper()
    bbox = draw.textbbox((0, 0), stamp, font=fonts["cover_stamp"])
    tw = bbox[2] - bbox[0]
    th = bbox[3] - bbox[1]
    pad_x, pad_y = 24, 12
    x0 = WIDTH - 64 - tw - pad_x * 2
    y0 = HEIGHT - 56 - th - pad_y * 2
    draw.rounded_rectangle(
        [(x0, y0), (x0 + tw + pad_x * 2, y0 + th + pad_y * 2)],
        radius=12,
        fill=(18, 18, 20, 145),
    )
    draw.text((x0 + pad_x, y0 + pad_y - 2), stamp, font=fonts["cover_stamp"], fill=(248, 246, 242, 245))

    out = Image.alpha_composite(img.convert("RGBA"), overlay).convert("RGB")
    output_path.parent.mkdir(parents=True, exist_ok=True)
    out.save(output_path, quality=95, subsampling=0)


def generate_magazine_prompt_card(
    image_path: Path,
    output_path: Path,
    issue_text: str,
    title_cn: str,
    tags_cn: list[str],
    breakdown: list[tuple[str, str]],
    seed: int,
    watermark_text: str,
    fonts: dict,
    use_blur_bg: bool = True,
) -> None:
    """Generate 1536x2048 (3:4) magazine-style structured prompt breakdown card."""
    paper_rgb = (246, 244, 239)
    src_img = Image.open(image_path).convert("RGB")

    if use_blur_bg:
        bg = ImageOps.fit(src_img, (WIDTH, HEIGHT), method=Image.Resampling.LANCZOS)
        bg = bg.filter(ImageFilter.GaussianBlur(radius=60))
        overlay = Image.new("RGBA", (WIDTH, HEIGHT), (*paper_rgb, 228))
        canvas = Image.alpha_composite(bg.convert("RGBA"), overlay).convert("RGB")
    else:
        canvas = Image.new("RGB", (WIDTH, HEIGHT), paper_rgb)

    draw = ImageDraw.Draw(canvas)
    c_ink = (30, 30, 30)
    c_sub = (110, 106, 99)
    c_line = (210, 204, 194)
    c_pill_bg = (232, 227, 218)
    c_pill_txt = (55, 52, 48)
    c_card_bg = (240, 236, 229)

    margin_x = 120

    # Top masthead bar
    draw.text((margin_x, 96), issue_text.upper(), font=fonts["masthead"], fill=c_sub)
    title_bbox = draw.textbbox((0, 0), title_cn, font=fonts["title"])
    title_w = title_bbox[2] - title_bbox[0]
    draw.text((WIDTH - margin_x - title_w, 82), title_cn, font=fonts["title"], fill=c_ink)
    draw.line([(margin_x, 168), (WIDTH - margin_x, 168)], fill=c_line, width=2)

    # Central portrait preview
    preview_w = WIDTH - margin_x * 2
    preview_h = 720
    preview_x, preview_y = margin_x, 212
    preview_img = ImageOps.fit(
        src_img, (preview_w, preview_h), method=Image.Resampling.LANCZOS, centering=(0.5, 0.12)
    )
    radius = 20
    mask = Image.new("L", (preview_w, preview_h), 0)
    ImageDraw.Draw(mask).rounded_rectangle([(0, 0), (preview_w, preview_h)], radius=radius, fill=255)
    draw.rounded_rectangle(
        [(preview_x - 2, preview_y - 2), (preview_x + preview_w + 2, preview_y + preview_h + 2)],
        radius=radius + 2,
        outline=c_line,
        width=2,
    )
    canvas.paste(preview_img, (preview_x, preview_y), mask)

    # Chinese tag pills
    cur_x = margin_x
    cur_y = 975
    pill_pad_x, pill_pad_y, pill_gap = 26, 12, 18
    for tag in tags_cn:
        tag_str = f"# {tag}"
        t_bbox = draw.textbbox((0, 0), tag_str, font=fonts["tag"])
        tw = t_bbox[2] - t_bbox[0]
        th = t_bbox[3] - t_bbox[1]
        pw = tw + pill_pad_x * 2
        ph = th + pill_pad_y * 2
        draw.rounded_rectangle([(cur_x, cur_y), (cur_x + pw, cur_y + ph)], radius=ph // 2, fill=c_pill_bg)
        draw.text((cur_x + pill_pad_x, cur_y + pill_pad_y - 4), tag_str, font=fonts["tag"], fill=c_pill_txt)
        cur_x += pw + pill_gap

    # Structured prompt formula breakdown
    draw.text((margin_x, 1082), "PROMPT FORMULA // 画面结构配方", font=fonts["section"], fill=c_sub)
    y = 1140
    max_body_w = WIDTH - margin_x * 2 - 48
    for idx, (label, text) in enumerate(breakdown):
        lines = _wrap_text(draw, text, fonts["body"], max_body_w)[:2]
        block_h = 44 + len(lines) * 40 + 22
        draw.rounded_rectangle(
            [(margin_x, y), (WIDTH - margin_x, y + block_h)],
            radius=14,
            fill=c_card_bg,
        )
        draw.text((margin_x + 24, y + 14), f"0{idx + 1} · {label}", font=fonts["label"], fill=c_sub)
        ty = y + 54
        for line in lines:
            draw.text((margin_x + 24, ty), line, font=fonts["body"], fill=c_ink)
            ty += 40
        y += block_h + 16

    # CTA & Footer
    cta_text = "完整工作流 & 节点参数见主页合集"
    cta_bbox = draw.textbbox((0, 0), cta_text, font=fonts["footer"])
    cta_w = cta_bbox[2] - cta_bbox[0]
    draw.text(((WIDTH - cta_w) // 2, 1848), cta_text, font=fonts["footer"], fill=c_sub)

    draw.line([(margin_x, 1904), (WIDTH - margin_x, 1904)], fill=c_line, width=2)
    left_footer = f"Z-IMAGE TURBO · {WIDTH}×{HEIGHT} · 8 STEPS · SEED {seed}"
    draw.text((margin_x, 1930), left_footer, font=fonts["footer"], fill=c_sub)
    wm_bbox = draw.textbbox((0, 0), watermark_text, font=fonts["footer"])
    wm_w = wm_bbox[2] - wm_bbox[0]
    draw.text((WIDTH - margin_x - wm_w, 1930), watermark_text, font=fonts["footer"], fill=c_sub)

    output_path.parent.mkdir(parents=True, exist_ok=True)
    canvas.save(output_path, quality=95, subsampling=0)


def build_contact_sheet(image_paths: list[tuple[str, Path]], out_path: Path, title: str,
                        tile_size: tuple[int, int] = (420, 560), cols: int = 4) -> None:
    """Create a contact sheet for board-first review (default 4x2 portrait tiles).

    tile_size/cols are overridable so landscape sources are not side-cropped by ImageOps.fit.
    """
    tile_w, tile_h = tile_size
    rows = max(1, -(-len(image_paths) // cols))
    pad, label_h, head_h = 20, 38, 60
    board_w = pad + cols * (tile_w + pad)
    board_h = head_h + pad + rows * (tile_h + label_h + pad)
    canvas = Image.new("RGB", (board_w, board_h), (22, 24, 28))
    draw = ImageDraw.Draw(canvas)
    font = _resolve_font("assets/fonts/source-han-sans-cn/SourceHanSansCN-Medium.otf", 22)
    head_font = _resolve_font("assets/fonts/source-han-serif-cn/SourceHanSerifCN-Bold.otf", 28, font)
    draw.text((pad, 16), title, font=head_font, fill=(240, 240, 240))

    for i, (label, path) in enumerate(image_paths[: cols * rows]):
        r, c = divmod(i, cols)
        x = pad + c * (tile_w + pad)
        y = head_h + pad + r * (tile_h + label_h + pad)
        if path.is_file():
            im = ImageOps.fit(Image.open(path).convert("RGB"), (tile_w, tile_h), method=Image.Resampling.LANCZOS)
            canvas.paste(im, (x, y))
        draw.text((x, y + tile_h + 6), label, font=font, fill=(215, 215, 215))

    out_path.parent.mkdir(parents=True, exist_ok=True)
    canvas.save(out_path, quality=92)


def main() -> int:
    parser = argparse.ArgumentParser(description="Generate 2K 3:4 editorial portrait series and magazine cards.")
    parser.add_argument("--issue", default="issue_01", choices=sorted(ISSUES.keys()), help="Series issue folder name (default: issue_01)")
    parser.add_argument("--watermark", default="AI VISUAL ARCHIVE", help="Card footer watermark text")
    parser.add_argument("--cards-only", action="store_true", help="Regenerate cards and boards from existing portraits")
    parser.add_argument("--draft", action="store_true", help="Write the issue to experiments for review")
    parser.add_argument("--dry-run", action="store_true", help="Print plan without calling ComfyUI")
    args = parser.parse_args()

    series_items = ISSUES[args.issue]
    output_area = "experiments" if args.draft else "deliver"
    previous = output_location(output_area, "editorial_portrait_series", args.issue)
    if previous.is_dir():
        out_dir = previous
    elif args.draft:
        out_dir = dated_output("experiments", f"editorial-portraits-{args.issue}")
    else:
        out_dir = dated_output("deliver", args.issue, "images", series="editorial-portraits")
    images_dir = out_dir / "images" if args.draft else out_dir
    raw_dir = images_dir / ("raw" if args.draft else "portraits_raw")
    portraits_dir = images_dir / "portraits"
    covers_dir = images_dir / "covers"
    cards_dir = images_dir / "cards"
    boards_dir = out_dir / "boards"
    records_dir = out_dir / "records" if args.draft else out_dir
    prompts_dir = out_dir / "prompts" / "series"
    if args.dry_run:
        print(f"[DRY-RUN] Output dir: {out_dir}")
        for item in series_items:
            print(f"  - {item['id']} ({WIDTH}x{HEIGHT}, seed={item['seed']}): {item['title_cn']}")
        return 0

    for d in (raw_dir, portraits_dir, covers_dir, cards_dir, boards_dir, records_dir):
        d.mkdir(parents=True, exist_ok=True)
    if args.draft:
        prompts_dir.mkdir(parents=True, exist_ok=True)
        (out_dir / "workflows").mkdir(exist_ok=True)
        produce._initialize_experiment(out_dir)

    if not args.cards_only and not produce.check_comfy_live():
        raise RuntimeError(f"ComfyUI is offline at {produce.COMFY_URL}")

    fonts = _load_fonts()
    issue_label = f"{args.issue.replace('_', ' ').upper()} // FILM ARCHIVE"
    manifest: list[dict] = []
    portrait_tiles: list[tuple[str, Path]] = []
    card_tiles: list[tuple[str, Path]] = []

    for item in series_items:
        pid = item["id"]
        if args.draft:
            (prompts_dir / f"{pid}_prompt.txt").write_text(item["prompt"] + "\n", encoding="utf-8")
        raw_path = raw_dir / f"{pid}.png"
        portrait_path = portraits_dir / f"{pid}.png"
        cover_path = covers_dir / f"{pid}_cover.jpg"
        card_path = cards_dir / f"{pid}_card.jpg"

        elapsed = 0.0
        if not args.cards_only:
            if raw_path.is_file():
                print(f"[SKIP] Existing raw portrait: {raw_path}")
            elif portrait_path.is_file():
                print(f"[MIGRATE] Preserving existing raw portrait -> {raw_path}")
                shutil.copyfile(portrait_path, raw_path)
            else:
                t0 = time.time()
                print(f"[GEN] {pid} ({WIDTH}x{HEIGHT}, seed={item['seed']})...")
                comfy_out = produce.produce_z_image_turbo(
                    prompt=item["prompt"],
                    width=WIDTH,
                    height=HEIGHT,
                    seed=item["seed"],
                    prefix=f"editorial_{args.issue}_{pid}",
                    workflow_path=(out_dir / "workflows" / f"{pid}.json") if args.draft else None,
                )
                shutil.copyfile(comfy_out, raw_path)
                elapsed = round(time.time() - t0, 1)
                print(f"[OK] {pid} raw saved ({elapsed}s) -> {raw_path}")

        if raw_path.is_file():
            apply_film_finish(raw_path, portrait_path)
        elif portrait_path.is_file() and not raw_path.is_file():
            shutil.copyfile(portrait_path, raw_path)
            apply_film_finish(raw_path, portrait_path)

        if portrait_path.is_file():
            generate_cover_stamp(portrait_path, cover_path, issue_label, fonts)
            generate_magazine_prompt_card(
                image_path=portrait_path,
                output_path=card_path,
                issue_text=issue_label,
                title_cn=item["title_cn"],
                tags_cn=item["tags_cn"],
                breakdown=item["breakdown"],
                seed=item["seed"],
                watermark_text=args.watermark,
                fonts=fonts,
                use_blur_bg=True,
            )

        portrait_tiles.append((item["title_cn"], portrait_path))
        card_tiles.append((item["title_cn"], card_path))
        manifest.append(
            {
                "id": pid,
                "title_cn": item["title_cn"],
                "tags_cn": item["tags_cn"],
                "seed": item["seed"],
                "width": WIDTH,
                "height": HEIGHT,
                "elapsed_sec": elapsed,
                "portrait": str(portrait_path),
                "cover": str(cover_path),
                "card": str(card_path),
                "prompt": item["prompt"],
            }
        )

    build_contact_sheet(portrait_tiles, boards_dir / f"{args.issue}_portraits_board.jpg", f"EDITORIAL PORTRAITS // {args.issue.upper()} (2K 3:4)")
    build_contact_sheet(card_tiles, boards_dir / f"{args.issue}_cards_board.jpg", f"MAGAZINE PROMPT CARDS // {args.issue.upper()} (3:4)")
    (records_dir / ("series-manifest.json" if args.draft else "manifest.json")).write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8",
    )
    print(f"[DONE] Series complete: {out_dir}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
