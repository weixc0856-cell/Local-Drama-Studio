#!/usr/bin/env python
"""Merge the research drafts into the canonical taxonomy. Pure data operation, no GPU.

Sources (read-only):
  config/style_taxonomy/research_global_styles.yaml   world art/photo/print styles
  config/style_taxonomy/research_cn_platform.yaml     Chinese-circle + platform styles

Output:
  config/style_taxonomy/taxonomy.yaml                 regenerated body, header preserved

Rules
  * Hand-authored entries (no `generated:` marker) are NEVER overwritten.
  * Research-derived entries carry `generated: true` and are replaced on every run, so a
    refreshed research file propagates without hand editing.
  * medium_style is authored here, never invented at runtime: the lead clause sets the
    medium. One-word style names get their L1 medium noun appended ("Sgraffito artwork").
  * visual_traits become color_texture: they are the style's material signature, and the
    compiler renders color_texture as a body sentence (no lead-clause grammar break).
  * The photoreal skin anchor is people-only (constraints_subject_kind), so landscape and
    product entries never receive "fine pores".

  python scripts/merge_style_research.py --check   # print the plan, write nothing
  python scripts/merge_style_research.py           # write the merged taxonomy
"""

from __future__ import annotations

import argparse
from collections import Counter
from pathlib import Path

import yaml

REPO = Path(__file__).resolve().parent.parent
CFG = REPO / "config" / "style_taxonomy"
TAXONOMY = CFG / "taxonomy.yaml"
GLOBAL = CFG / "research_global_styles.yaml"
CN = CFG / "research_cn_platform.yaml"
# Hand-authored additions. Merged LAST, so an id here beats any research entry.
AUTHORED = CFG / "authored_styles.yaml"

# ---------------------------------------------------------------- L1 authoring
# lighting/color_texture are the fallbacks every style of that medium inherits.
L1_AUTHORING = {
    "photoreal": {
        "zh": "真实摄影", "en": "Photorealistic photography",
        "medium_style": "photorealistic photograph shot on a full-frame camera",
        "lighting": "light shaped by a real photographic source, with visible direction, falloff and bounce",
        "constraints": "natural realistic skin texture with fine pores, no plastic smoothing",
        "constraints_subject_kind": "people",
    },
    "photo_alt_process": {
        "zh": "历史与另类摄影工艺", "en": "Historical and alternative photographic processes",
        "medium_style": "hand-coated alternative-process photographic print",
        "lighting": "flat even illumination that reveals emulsion density and the coated paper border",
        "color_texture": "monochrome metal-salt tonality on textured paper with visible brush-coated edges",
        "constraints": "visible hand-applied emulsion edges and paper fibre, no modern digital sharpness",
    },
    "traditional_media": {
        "zh": "传统手工媒介", "en": "Traditional wet and dry media",
        "medium_style": "hand-made traditional artwork on a physical support",
        "lighting": "even ambient illumination, pigment read as flat unlit material with no photographic light source",
        "color_texture": "visible paper or canvas grain, layered opaque pigment, flat unlit colour",
        "constraints": "visible hand-made surface texture, flat unlit pigment",
    },
    "east_ink": {
        "zh": "东亚水墨", "en": "East Asian brush and ink traditions",
        "medium_style": "East Asian brush painting in ink and mineral pigment on silk or paper",
        "lighting": "no painted light source, depth carried by ink dilution and untouched paper",
        "color_texture": "flat mineral pigment, visible brush fibre, empty paper serving as void",
        "constraints": "pigment stays flat and unlit, no photographic highlights",
    },
    "printmaking": {
        "zh": "版画与印刷", "en": "Printmaking and press printing",
        "medium_style": "hand-pulled print on paper from a carved, etched or stencilled matrix",
        "lighting": "flat even illumination with no cast shadows",
        "color_texture": "ink transferred under pressure, registration offset, visible plate mark",
        "constraints": "visible matrix texture and registration imprecision, no painted gradients",
    },
    "2d_digital": {
        "zh": "2D 数字绘画与动画", "en": "2D digital illustration and animation",
        "medium_style": "digital illustration",
        "lighting": "drawn light, shading resolved in flat colour steps or painted gradients",
        "color_texture": "clean digital line and fill, deliberate stylisation throughout",
        "constraints": "consistent illustrated rendering across the whole frame",
    },
    "3d_photoreal": {
        "zh": "3D 写实渲染", "en": "Photoreal 3D rendering",
        "medium_style": "physically based photoreal 3D render",
        "lighting": "area lights with ray-traced soft shadows and accurate specular reflection",
        "color_texture": "clean physically based materials, plausible reflection and subsurface",
        "constraints": "consistent physically based shading, no painterly brush marks",
    },
    "3d_stylized": {
        "zh": "3D 风格化渲染", "en": "Stylized 3D rendering",
        "medium_style": "stylized 3D render with soft global illumination",
        "lighting": "soft global illumination with gentle contact shadows",
        "color_texture": "simplified stylised materials with clean surfaces",
        "constraints": "consistent stylised shading across the whole frame",
    },
    "pixel_voxel": {
        "zh": "像素与体素艺术", "en": "Pixel and voxel grid art",
        "medium_style": "pixel-art image quantised to a visible grid",
        "lighting": "shading quantised into a small fixed palette, no smooth gradients",
        "color_texture": "hard pixel edges, indexed limited palette, deliberate dithering",
        "constraints": "no anti-aliasing and no photographic detail",
    },
    "graphic_design": {
        "zh": "平面设计与字体", "en": "Graphic design and typography",
        "medium_style": "flat graphic design artwork",
        "lighting": "flat even illumination with no cast shadows",
        "color_texture": "crisp vector edges and deliberate flat colour fields",
        "constraints": "crisp vector edges and deliberate flat colour fields",
    },
    "craft_object": {
        "zh": "实拍手工实物", "en": "Photographed handmade craft objects",
        "medium_style": "photograph of a real handmade physical craft object",
        "lighting": "soft directional light revealing material and handmade imperfection",
        "color_texture": "real material surface - clay, felt, thread, cut paper - with visible making marks",
        "constraints": "a photographed real object with visible handmade imperfection",
    },
    "mixed_2_5d": {
        "zh": "混合媒介与 2.5D", "en": "Mixed medium and 2.5D",
        "medium_style": "layered mixed-medium 2.5D composite",
        "lighting": "planes lit separately, depth cued by parallax and per-plane light",
        "color_texture": "distinct material treatment per plane with visible composite seams",
        "constraints": "keep the collision of media deliberate and legible",
    },
    "experimental_gen": {
        "zh": "实验与生成影像", "en": "Experimental and generative imagery",
        "medium_style": "process-driven experimental image",
        "lighting": "light treated as material of the process, not as scene illumination",
        "color_texture": "optical or procedural artefacts with irregular emergent structure",
        "constraints": "no conventional scene construction",
    },
    "aesthetic_bundle": {
        "zh": "跨媒介美学组合（非媒介）", "en": "Cross-medium aesthetic bundle (NOT a medium)",
        "medium_style": "cross-medium aesthetic composition",
        "lighting": "mood-first light that carries the aesthetic rather than a physical source",
        "color_texture": "palette and material texture defined by the named mood",
        "constraints": "every entry in this bundle must carry its own medium_style",
    },
}

L1_NOUN = {
    "photoreal": "photograph", "photo_alt_process": "photographic print",
    "traditional_media": "artwork", "east_ink": "brush painting",
    "printmaking": "print", "2d_digital": "illustration",
    "3d_photoreal": "render", "3d_stylized": "3D render",
    "pixel_voxel": "pixel-art scene", "graphic_design": "graphic design piece",
    "craft_object": "craft object", "mixed_2_5d": "2.5D composition",
    "experimental_gen": "experimental image", "aesthetic_bundle": "composition",
}

# The CN research used its own L1 vocabulary; map it onto the canonical set.
CN_L1_MAP = {
    "photography": "photoreal", "commercial_photo": "photoreal",
    "painterly_illustration": "2d_digital", "cel_animation": "2d_digital",
    "cg_3d": "3d_photoreal", "cg_2_5d": "mixed_2_5d",
    "graphic_pattern": "graphic_design", "graphic_design": "graphic_design",
    "hand_media": "craft_object", "traditional_media": "east_ink",
}
CN_L1_OVERRIDES = {
    "taohuawu_nianhua": "printmaking", "yangjiabu_nianhua": "printmaking",
    "yangliuqing_nianhua": "printmaking", "jianzhi_animation": "craft_object",
    "muou_stopmotion": "craft_object", "piying_shadow": "craft_object",
    "dunhuang_mural": "traditional_media", "toon_shaded_cg": "3d_stylized",
}
# Near-duplicates of a hand-authored style. They are KEPT (the user's rule is that no
# existing style is deleted) but annotated so the review board can A/B them and the
# report can list the pair. Merging is a later, evidence-backed decision.
NEAR_DUPLICATE = {
    "gongbi_zhongcai": "near-duplicate of hand-authored guofeng_gongbi; kept for A/B, merge after review",
    "shuimo_xieyi": "near-duplicate of hand-authored ink_wash; kept for A/B, merge after review",
    "cel_shading_anime": "near-duplicate of hand-authored cel_anime; kept for A/B, merge after review",
}

# Lead clause overrides where the research name is a process, not a medium phrase.
MEDIUM_OVERRIDES = {
    "cel_shading_anime": "cel-shaded Japanese anime frame",
    "cream_style": "cream-palette styled lifestyle photograph",
    "cream_yellow_neutral": "butter-yellow neutral styled lifestyle photograph",
    "dopamine_color": "high-saturation colour-blocked lifestyle photograph",
    "maillard_tone": "caramel-toned styled lifestyle photograph",
    "old_money_quiet": "quiet-luxury neutral lifestyle photograph",
    "new_money_sleek": "sleek tech-luxury product photograph",
    "ins_minimal_flat": "minimal flat-lay photograph",
    "film_grain_mood": "35mm film-grain atmospheric snapshot photograph",
    "ambient_portrait": "available-light environmental portrait photograph",
    "low_energy_dressing": "casual available-light fashion snapshot photograph",
    "terracotta_healing": "terracotta earth-tone styled lifestyle photograph",
    "shiwo_personal_mix": "eclectic personal-style lifestyle photograph",
    # "A scrapbook collage of ... of a woman" — the "of" tail duplicates the compiler's.
    "journal_collage": "paper-scrap scrapbook collage",
    "big_polka_dot": "oversized-polka-dot flat graphic pattern",
    "tempera_hatching": "egg tempera painting",
    "game_key_art": "game key art painting",
    # A research `en` that is an adjective phrase reads as "A High-speed sports action of …".
    "sports_action_freeze": "high-speed sports action photograph",
    "wildlife_telephoto": "wildlife telephoto photograph",
}

# Per-style field corrections, applied AFTER the merge so the research files stay
# verbatim and the correction survives every re-merge. Only for contradictions the
# research entry itself cannot express: a white-background product shot that inherited
# "a seamless dark studio sweep" from its subject needs the use case that owns the
# white sweep, not a competing scene written at style level.
STYLE_OVERRIDES = {
    "white_bg_product": {"use_case": "product_white"},
}

# Which standard subject makes the style legible. Phase 2 still crosses the full A-E set.
SUBJECT_BY_L1 = {
    "photoreal": "portrait_halfbody", "photo_alt_process": "portrait_halfbody",
    "traditional_media": "portrait_halfbody", "east_ink": "mountain_temple",
    "printmaking": "portrait_halfbody", "2d_digital": "portrait_halfbody",
    "3d_photoreal": "precision_camera", "3d_stylized": "precision_camera",
    "pixel_voxel": "precision_camera", "graphic_design": "pattern_panel",
    "craft_object": "portrait_halfbody", "mixed_2_5d": "portrait_halfbody",
    "experimental_gen": "mountain_temple", "aesthetic_bundle": "portrait_halfbody",
}
SUBJECT_BY_TAG = {
    "landscape": "mountain_temple", "waterscape": "mountain_temple",
    "marine": "mountain_temple", "sky": "mountain_temple",
    "city": "mountain_temple", "architecture": "mountain_temple",
    "interior": "mountain_temple", "garden": "mountain_temple",
    "product": "precision_camera", "still_life": "precision_camera",
    "food": "precision_camera", "vehicle": "precision_camera",
}
SUBJECT_OVERRIDES = {
    # A pattern medium must not be asked for "a pattern of a pattern panel".
    "xiangyun_pattern": "pattern_motifs", "chanzhilian_pattern": "pattern_motifs",
    "guofeng_pattern_composite": "pattern_motifs", "big_polka_dot": "pattern_motifs",
    "haishui_jiangya": "pattern_motifs",
    "flatlay_knolling": "precision_camera", "tilt_shift_miniature": "mountain_temple",
    "double_exposure_photo": "portrait_halfbody", "backlit_silhouette": "portrait_halfbody",
    "bigcharacter_cover": "bilingual_poster", "y2k_retro_digital": "pattern_panel",
    "white_bg_product": "precision_camera", "scene_still_life": "precision_camera",
    "food_ad_sunlit": "precision_camera", "beauty_lux_dark": "precision_camera",
    "beauty_water_reflection": "precision_camera", "beauty_texture_macro": "precision_camera",
    "auto_studio_eggshell": "precision_camera", "auto_night_location": "precision_camera",
    "hard_surface_3c": "precision_camera", "new_money_sleek": "precision_camera",
    "archviz_daylight": "mountain_temple", "archviz_blue_hour": "mountain_temple",
    "archviz_night": "mountain_temple", "archviz_interior": "modern_interior",
    # P0 subject audit: a landscape, an animal and a laboratory image were all being
    # rendered as a half-body portrait, which made those styles unreadable.
    "wildlife_telephoto": "wildlife_animal", "sports_action_freeze": "athlete_action",
    "schlieren_optics": "scientific_specimen", "photogram_rayograph": "precision_camera",
    "anime_background_art": "mountain_temple", "luminous_sky_anime": "mountain_temple",
    "ins_minimal_flat": "precision_camera", "low_key_noir": "rainy_night_pair",
    "interior_space_photo": "modern_interior", "underwater_photography": "underwater_reef",
    "macro_photography": "botanical_specimen",
}

# New use cases from the CN platform research. aspect -> pixel size keeps the frame honest.
ASPECT_SIZE = {"3:4": [896, 1152], "9:16": [768, 1360], "16:9": [1360, 768],
               "1:1": [1024, 1024], "4:3": [1152, 896], "4:5": [1024, 1280],
               "2:3": [832, 1248]}
CN_USE_CASE_EQUIV = {"xhs_cover", "douyin_first_frame", "x_timeline_single", "ec_main_white"}
USE_CASE_TEXT = {
    "xhs_inner_page": "山野来信 FROM THE HILLS",
    "tiktok_cover": "CREAM MOOD",
    "beauty_kv": "GLOW 光感",
    "auto_kv": "THE NEW EDGE 新境",
    "lightnovel_color_page": "夏之风 SUMMER WIND",
    "guofeng_gift_package": "礼遇 GIFT",
    "nianhua_festival_print": "新春 SPRING FESTIVAL",
}
TYPE_CONSTRAINT = "crisp accurate typography, clear title hierarchy and generous margins"


# Research `en` names are title case ("Aerial drone photography"). Mid-sentence inside
# "A <medium> of <subject>" the first word must be lower case unless it is a proper noun.
PROPER_FIRST = {"Chinese", "Japanese", "Korean", "Swiss", "Bauhaus", "Memphis",
                "Memphis-style", "Taohuawu", "Yangjiabu", "Yangliuqing", "Y2K",
                "Dunhuang", "HDR", "Kodachrome", "Polaroid", "Van", "Meiji"}


def lowercase_lead(phrase: str) -> str:
    head, sep, rest = phrase.partition(" ")
    if head in PROPER_FIRST or not head[:1].isupper():
        return phrase
    return head[0].lower() + head[1:] + sep + rest


def lead_medium(style: dict, l1: str) -> str:
    sid = style["id"]
    if sid in MEDIUM_OVERRIDES:
        return MEDIUM_OVERRIDES[sid]
    en = (style.get("en") or sid).strip()
    if len(en.split()) == 1:
        return lowercase_lead(f"{en} {L1_NOUN.get(l1, 'artwork')}")
    return lowercase_lead(en)


def subject_for(style: dict, l1: str) -> str:
    sid = style["id"]
    if sid in SUBJECT_OVERRIDES:
        return SUBJECT_OVERRIDES[sid]
    for tag in style.get("typical_subjects") or []:
        if isinstance(tag, str) and tag in SUBJECT_BY_TAG:
            return SUBJECT_BY_TAG[tag]
    return SUBJECT_BY_L1.get(l1, "portrait_halfbody")


def build_entry(style: dict, l1: str, origin: str) -> dict:
    entry = {
        "zh": style.get("zh", style["id"]),
        "en": style.get("en", style["id"]),
        "l1": l1,
        "medium_style": lead_medium(style, l1),
        "subjects": [subject_for(style, l1)],
        "niche": bool(style.get("niche")),
        "source_ids": style.get("source_ids") or [],
        "visual_traits": (style.get("visual_traits") or "").strip() or None,
        "generated": True,
        "origin": origin,
    }
    # visual_traits is the style's material signature; the compiler renders color_texture
    # as a body sentence, so it never breaks the "<medium> of <subject>" lead clause.
    if entry["visual_traits"]:
        entry["color_texture"] = entry["visual_traits"]
    for extra in ("traits_basis", "measured_risk", "axis_note", "capability_note", "note"):
        if style.get(extra):
            entry[extra] = style[extra]
    return {k: v for k, v in entry.items() if v is not None}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--check", action="store_true", help="print the merge plan, write nothing")
    args = ap.parse_args()

    text = TAXONOMY.read_text(encoding="utf-8")
    cut = text.index("\ndefaults:")
    header, body = text[: cut + 1], text[cut + 1:]
    tax = yaml.safe_load(body)

    g = yaml.safe_load(GLOBAL.read_text(encoding="utf-8"))
    c = yaml.safe_load(CN.read_text(encoding="utf-8"))
    a = yaml.safe_load(AUTHORED.read_text(encoding="utf-8")) if AUTHORED.exists() else {}

    mediums = tax["l1_mediums"]
    for m in g.get("l1_mediums") or []:
        mid = m["id"]
        if mid in mediums:
            # Keep the hand-authored canonical block; research only fills empty fields.
            for k in ("lighting", "color_texture"):
                if k not in mediums[mid] and L1_AUTHORING.get(mid, {}).get(k):
                    mediums[mid][k] = L1_AUTHORING[mid][k]
            continue
        authored = dict(L1_AUTHORING.get(mid, {}))
        authored.setdefault("zh", m.get("zh", mid))
        authored.setdefault("en", m.get("en", mid))
        authored.setdefault("medium_style", L1_NOUN.get(mid, "artwork"))
        mediums[mid] = authored

    # People-only medium constraints (photoreal skin anchor must not land in a landscape).
    for mid, spec in L1_AUTHORING.items():
        if mid in mediums and "constraints_subject_kind" in spec:
            mediums[mid]["constraints_subject_kind"] = spec["constraints_subject_kind"]

    # New L3 subjects used by non-figurative styles.
    subs = tax["l3_subjects"]
    for sid, spec in (a.get("l3_subjects") or {}).items():
        subs[sid] = {**spec, "authored": True}
    subs["pattern_panel"] = {
        "zh": "平铺纹样面板", "en": "Flat pattern panel",
        "kind": "square",
        "subject": "a flat decorative pattern panel of repeating motifs covering the frame edge to edge",
        # Starts with a preposition: the compiler only prepends one when it is missing.
        "scene": "on a plain studio surface with the panel filling the frame",
        "composition": "flat orthographic view, motifs evenly distributed, no perspective",
        "constraints": "no lettering anywhere in the frame",
        "generated": True,
    }

    # New L4 use cases from the platform research.
    uses = tax["l4_use_cases"]
    added_uc = []
    for u in c.get("use_cases") or []:
        uid = u["id"]
        if uid in uses or uid in CN_USE_CASE_EQUIV:
            continue
        entry = {"zh": u.get("zh", uid), "en": u.get("zh", uid), "aspect": u.get("aspect")}
        if u.get("aspect") in ASPECT_SIZE:
            entry["size"] = ASPECT_SIZE[u["aspect"]]
        if u.get("typography_needed"):
            entry["constraints"] = TYPE_CONSTRAINT
            if uid in USE_CASE_TEXT:
                entry["text_quote"] = USE_CASE_TEXT[uid]
        entry["platform"] = u.get("platform")
        entry["source_ids"] = u.get("source_ids") or []
        uses[uid] = {k: v for k, v in entry.items() if v}
        added_uc.append(uid)

    # L2 styles: hand-authored entries win; generated ones are rebuilt from research.
    styles = tax["l2_styles"]
    kept = {sid: s for sid, s in styles.items()
            if not s.get("generated")}
    for sid, spec in (a.get("l2_styles") or {}).items():
        kept[sid] = {**spec, "authored": True}
    rebuilt, added = {}, []
    for s in g["l2_styles"]:
        if s["id"] in kept:
            continue
        rebuilt[s["id"]] = build_entry(s, s["l1"], "research_global")
    for s in c["l2_styles"]:
        if s["id"] in kept or s["id"] in rebuilt:
            continue
        l1 = CN_L1_OVERRIDES.get(s["id"]) or CN_L1_MAP.get(s["l1"])
        if not l1:
            print(f"  SKIP {s['id']}: unmapped CN l1 '{s['l1']}'")
            continue
        rebuilt[s["id"]] = build_entry(s, l1, "research_cn")
    for sid, why in NEAR_DUPLICATE.items():
        if sid in rebuilt:
            rebuilt[sid]["note"] = why
    for sid in rebuilt:
        if sid not in styles:
            added.append(sid)
    tax["l2_styles"] = {**kept, **rebuilt}
    for sid, fields in STYLE_OVERRIDES.items():
        if sid in tax["l2_styles"]:
            tax["l2_styles"][sid].update(fields)
        else:
            print(f"  SKIP STYLE_OVERRIDES {sid}: style not in the taxonomy")

    dist = Counter(s["l1"] for s in tax["l2_styles"].values())
    print(f"L1 mediums: {len(tax['l1_mediums'])}   L2 styles: {len(tax['l2_styles'])} "
          f"(kept {len(kept)}, new {len(added)})")
    print("per L1:", dict(sorted(dist.items(), key=lambda kv: -kv[1])))
    print(f"niche: {sum(1 for s in tax['l2_styles'].values() if s.get('niche'))}")
    print(f"L3 subjects: {len(tax['l3_subjects'])}   L4 use cases: {len(tax['l4_use_cases'])} "
          f"(+{len(added_uc)} from research: {', '.join(added_uc)})")

    if args.check:
        for sid in added[:5]:
            print("  sample:", sid, "->", tax["l2_styles"][sid]["medium_style"])
        return 0

    out = header + yaml.safe_dump(tax, allow_unicode=True, sort_keys=False, width=110)
    TAXONOMY.write_text(out, encoding="utf-8")
    print(f"wrote {TAXONOMY} ({len(out)} chars)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
