"""Audit / fix the anchors that suppress boldness in a style catalog — ADDITIVELY.

Measured root cause (boldness_ladder v1, 2026-11-23): boldness failed across MANY themes
because the suppressors live OUTSIDE `wardrobe`, in fields every image shares. Only three
kinds of anchor actually suppress scale:

  1. garment NOUN that locks the silhouette ("one-piece swimsuit", "corset over leotard")
  2. CLOSED body language in compositions[*].pose ("shoulders at ease", "relaxed elegant
     posture") — the pose, not the mood
  3. everyday/documentary GENRE in theme.photography, which is the FIRST clause of the
     compiled prompt ("candid environmental portrait", "premium resort lifestyle")

Mood vocabulary is NOT a suppressor. Serene, mysterious, elegant, poised, gentle describe
气质; boldness describes 尺度. They coexist — a figure can be cold and enigmatic AND barely
dressed. An earlier pass wrongly substituted mood words away; this pass keeps every mood
word and ADDS boldness on top.

Fix is surgical: bold_* composition variants (open body language, mood intact) applied only
to glamour themes. Healing (H series), kitsch/bizarre and non-sexualized body art keep their
own register — those genres are deliberate, not defects.

  python scripts/audit_boldness_register.py            # audit
  python scripts/audit_boldness_register.py --fix      # restore mood + add boldness
"""

from __future__ import annotations

import argparse
import re
from pathlib import Path

import yaml

CFG = Path(__file__).resolve().parent.parent / "config"
CATALOGS = ["visual_style_catalog.yaml", "visual_style_x_catalog.yaml"]

# Only genuine scale suppressors. Mood words are deliberately NOT here.
SUPPRESS = re.compile(
    r"candid environmental|documentary|fully clothed|fully lined|full-coverage|"
    r"opaque cover-up|torso fully covered|modest|reserved|demure|understated|"
    r"shoulders at ease|relaxed elegant posture|elegantly covered",
    re.I,
)
BOLD_MARKER = re.compile(r"bold|sensual|daring|commanding|magnetic|allure", re.I)
# Boldness is a CUT, not a garment category. A plunging backless gown is as bold as a bikini.
SWIM_NOUN = re.compile(r"bikini|monokini|swimsuit|swimwear|tankini", re.I)

# Pre-fix originals, so the additive pass rebuilds from the authored mood text rather than
# from the earlier substitutive pass. Themes absent here keep their current text.
ORIGINAL_APPEARANCE = {
    "A2": "a calm mysterious expression, a gentle over-the-shoulder glance, poised graceful presence",
    "A4": "a confident independent gaze, poised self-assured urban presence",
    "A5": "a relaxed confident expression, natural wind-blown hair, sunlit vitality",
    "A6": "a natural joyful smile, relaxed candid energy, sunlit summer vitality",
    "A7": "a relaxed sunlit expression, natural wind-blown hair, easy coastal vitality",
    "A8": "a serene contemplative expression, relaxed luxurious poised presence",
    "A9": "a mysterious gentle gaze, a graceful side profile, regal composed oriental presence",
    "A10": "a cool distant gentle gaze, ethereal graceful classical presence",
    "A13": "a contemplative mysterious gaze, wet wind-blown hair, cinematic poised presence",
    "A16": "a gentle soft smile, relaxed romantic natural presence",
    "M1": "a serene enigmatic expression, cool composed mysterious presence",
    "M2": "a mysterious half-lidded gaze, a subtle enigmatic smile, dangerous poised allure",
    "M4": "a serene relaxed expression, soft contemplative gaze, gentle poised presence",
    "M6": "a confident poised expression, sculptural commanding presence",
    "M7": "a confident elegant movie-star poise, a subtle glamorous smile, classic poised presence",
    "M8": "a cool confident gaze, solitary urban poised presence",
    "P1": "a relaxed confident expression, natural wind-blown hair, poised luxury resort presence",
    "P2": "a relaxed confident expression, natural wind-blown hair, sunlit resort vitality",
    "P3": "a natural joyful smile, relaxed candid social energy, sunlit summer vitality",
    "P4": "a serene confident expression, wet wind-blown hair, luminous night vitality",
    "P5": "a serene expression, wet wind-blown hair, golden sunlit vitality",
    "P7": "a relaxed confident expression, natural wind-blown hair, upscale beach vitality",
    "P8": "a serene relaxed expression, soft contemplative morning gaze, gentle poised presence",
}
ORIGINAL_PHOTOGRAPHY = {
    "A1": "editorial fashion photography, refined composition",
    "A2": "cinematic portrait photography, shallow depth of field, sophisticated visual storytelling",
    "A3": "classic studio beauty photography, refined glamour portraiture",
    "A4": "cinematic editorial fashion photography, sophisticated night portraiture",
    "A5": "premium lifestyle fashion photography, sophisticated composition",
    "A6": "premium resort lifestyle photography, candid editorial composition",
    "A7": "premium travel fashion editorial photography, coastal sophisticated composition",
    "A8": "refined lifestyle editorial photography, intimate luxury portraiture",
    "A9": "cinematic fine art portrait photography, refined composition",
    "A10": "cinematic oriental fine-art portrait photography, ethereal classical composition",
    "A11": "cinematic editorial fashion photography, mysterious ballroom portraiture",
    "A12": "cinematic dance editorial photography, dynamic movement portraiture",
    "A13": "neo-noir cinematic still photography, atmospheric rain portraiture",
    "A14": "vintage stage glamour photography, theatrical jazz-era portraiture",
    "A15": "editorial fashion photography, sophisticated power-dressing portraiture",
    "A16": "fine-art garden portrait photography, romantic shallow-depth composition",
    "M1": "cinematic gothic fantasy film still, refined magazine editorial aesthetic",
    "M2": "neo-noir cinematic still, 35mm anamorphic lens character",
    "M3": "dramatic theatrical editorial photography, high-fashion stage portraiture",
    "M4": "candid environmental portrait photograph, intimate soft-light portraiture",
    "M5": "cinematic dark romanticism film still, refined editorial portraiture",
    "M6": "high-fashion couture editorial photography, magazine cover aesthetic",
    "M7": "1950s Hollywood glamour studio portrait, Kodak analog film photography",
    "M8": "cinematic cyberpunk concept art, futuristic fashion editorial",
    "P1": "premium resort lifestyle photography, architectural sophisticated composition",
    "P2": "premium resort lifestyle photography, sophisticated yacht composition",
    "P3": "premium lifestyle editorial photography, candid social composition",
    "P4": "premium night lifestyle photography, cinematic pool composition",
    "P5": "premium lifestyle photography, cinematic golden-hour composition",
    "P6": "1960s retro poolside film photography, Kodak analog color",
    "P7": "premium beach club lifestyle photography, sophisticated resort composition",
    "P8": "refined resort lifestyle photography, intimate morning portraiture",
}

# Genre nouns only: everyday/lifestyle -> fashion editorial. Qualifiers stay untouched.
GENRE_FIX = [
    ("candid environmental portrait photograph, intimate soft-light portraiture",
     "intimate boudoir fashion editorial photograph, soft-light glamour portraiture"),
    ("premium resort lifestyle photography", "luxury resort fashion editorial photography"),
    ("premium night lifestyle photography", "night-pool glamour fashion editorial photography"),
    ("premium beach club lifestyle photography", "beach-club resort fashion editorial photography"),
    ("premium lifestyle editorial photography", "luxury lifestyle fashion editorial photography"),
    ("premium lifestyle photography", "luxury lifestyle fashion editorial photography"),
    ("refined resort lifestyle photography", "refined resort fashion editorial photography"),
    ("refined lifestyle editorial photography", "refined lifestyle fashion editorial photography"),
    ("candid editorial composition", "bold editorial composition"),
    ("candid social composition", "bold social composition"),
]

# Open body language; mood and expression vocabulary preserved.
BOLD_POSES = {
    "fullbody": (
        "full-figure fashion shot showing the complete garment cut and the full length of bare legs",
        "standing confidently, weight on one hip, shoulders back, graceful yet bold posture, the figure and garment cut fully visible",
    ),
    "medium": (
        "medium shot framed waist-up, close on the figure, garment cut and bare skin clearly visible, shallow depth of field",
        "poised yet confident sensual posture, shoulders back, collarbone and shoulder line open to the lens, a serene commanding gaze",
    ),
    "closeup": (
        "intimate face close-up, her face filling most of the frame, shallow depth of field",
        "half-lidded mysterious eyes toward the lens, a subtle confident smile, natural skin texture",
    ),
    "dynamic": (
        "dynamic fashion moment with fabric and hair in motion, the garment cut and figure read clearly",
        "a bold striking movement, graceful magnetic posture, an intense expressive gaze",
    ),
    "mirror": (
        "reflection composition using a mirror, creating a second visual space of the figure",
        "she meets her own reflection with a calm yet commanding gaze, shoulder line turned to the lens",
    ),
    "occlusion": (
        "foreground occlusion composition, a translucent curtain or prop partially framing her figure, negative space and layered depth",
        "she looks back over her shoulder through the foreground veil with a mysterious yet direct gaze",
    ),
    "silhouette": (
        "backlit silhouette composition, rim light outlining her figure and the garment cut against the light",
        "she stands against the backlight, back arched, profile and shoulder line outlined, graceful confident posture",
    ),
}


def enhance_appearance(text: str) -> str:
    return text if BOLD_MARKER.search(text) else text + ", bold sensual confidence"


def enhance_photography(text: str) -> str:
    for old, new in GENRE_FIX:
        text = text.replace(old, new)
    return text if re.match(r"^(bold|daring)\b", text, re.I) else "bold " + text


def is_glamour(tid: str, theme: dict) -> bool:
    if theme.get("kind", "people") != "people":
        return False
    if tid.startswith("H"):               # healing slice-of-life: gentle register is the genre
        return False
    return "non-sexualized" not in theme.get("constraints", "")


def audit(name: str, catalog: dict) -> int:
    hits = 0
    meta = catalog["meta"]
    for key in ("default_constraints", "swim_constraints"):
        if key in meta and SUPPRESS.search(meta[key]):
            hits += 1
            print(f"  SUPPRESS meta.{key}")
    for tid, t in catalog["themes"].items():
        if not is_glamour(tid, t):
            continue
        for field in ("appearance", "photography", "constraints", "wardrobe"):
            if SUPPRESS.search(t.get(field, "")):
                hits += 1
                print(f"  SUPPRESS {tid}.{field}: {t[field]}")
        if not BOLD_MARKER.search(t["appearance"] + " " + t["photography"]):
            hits += 1
            print(f"  NO-BOLDNESS {tid}: neither appearance nor photography carries a boldness marker")
        for ck in t["comps"]:
            if not ck.startswith("bold_"):
                hits += 1
                print(f"  CLOSED-POSE {tid}: comp {ck} -> {catalog['compositions'][ck]['pose']}")
        if t.get("swim") and not SWIM_NOUN.search(t["wardrobe"]):
            hits += 1
            print(f"  SWIM-LOCK {tid}: swim=true pulls in swim_constraints but the garment is not swimwear")
    series: dict[str, list[str]] = {}
    for tid, t in catalog["themes"].items():
        if is_glamour(tid, t):
            series.setdefault(t["series"], []).append(tid)
    for s, tids in series.items():
        swim = [t for t in tids if SWIM_NOUN.search(catalog["themes"][t]["wardrobe"])]
        if len(tids) >= 4 and len(swim) * 2 > len(tids):
            hits += 1
            print(f"  MONOCULTURE series {s}: {len(swim)}/{len(tids)} themes are swimwear "
                  f"({', '.join(swim)}) — vary the garment category, keep the cut bold")
    print(f"{name}: {hits} boldness suppressors in glamour themes")
    return hits


def fix(name: str, catalog: dict) -> None:
    """Line-based surgery on the raw YAML so comments and layout survive."""
    path = CFG / name
    raw = path.read_text(encoding="utf-8")
    raw = raw.replace("relaxed graceful posture", "graceful yet confident sensual posture")
    lines = raw.split("\n")
    targets = {tid: t for tid, t in catalog["themes"].items() if is_glamour(tid, t)}
    out, section, tid, comp_key, changed = [], None, None, None, 0
    for line in lines:
        top = re.match(r"^([A-Za-z_]+):", line)
        if top:
            section, tid, comp_key = top.group(1), None, None
        sub = re.match(r"^  ([A-Za-z0-9_]+):\s*$", line)
        if sub and section == "themes":
            tid = sub.group(1)
        if sub and section == "compositions":
            comp_key = sub.group(1)
        if comp_key and comp_key.startswith("bold_") and comp_key[5:] in BOLD_POSES:
            fld = re.match(r"^    (composition|pose): ", line)
            if fld:
                variant = BOLD_POSES[comp_key[5:]][0 if fld.group(1) == "composition" else 1]
                line = f"    {fld.group(1)}: {variant}"
        if tid in targets:
            fld = re.match(r"^    (appearance|photography): (.*)$", line)
            if fld:
                kind, cur = fld.group(1), fld.group(2)
                if kind == "appearance":
                    already = BOLD_MARKER.search(cur)
                    new = cur if already else enhance_appearance(ORIGINAL_APPEARANCE.get(tid, cur))
                else:
                    already = re.match(r"^(bold|daring)\b", cur)
                    new = cur if already else enhance_photography(ORIGINAL_PHOTOGRAPHY.get(tid, cur))
                assert ": " not in new, new
                if new != cur:
                    line, changed = f"    {kind}: {new}", changed + 1
            if re.match(r"^    comps: \[.*\]$", line):
                keys = [f"bold_{c}" if c in BOLD_POSES and not c.startswith("bold_") else c
                        for c in targets[tid]["comps"]]
                line = "    comps: [" + ", ".join(keys) + "]"
        out.append(line)
    idx = next(i for i, l in enumerate(out) if l.rstrip() == "compositions:")
    ins = []
    for ck, (composition, pose) in BOLD_POSES.items():
        if any(re.match(rf"^  {ck}:\s*$", l) for l in out) and not any(
                re.match(rf"^  bold_{ck}:\s*$", l) for l in out):
            ins += [f"  bold_{ck}:", f"    composition: {composition}", f"    pose: {pose}"]
    out[idx + 1:idx + 1] = ins
    path.write_text("\n".join(out), encoding="utf-8")
    print(f"{name}: {changed} fields restored+enhanced, {len(targets)} glamour themes on bold_* poses")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--fix", action="store_true")
    a = ap.parse_args()
    total = 0
    for name in CATALOGS:
        cat = yaml.safe_load((CFG / name).read_text(encoding="utf-8"))
        if a.fix:
            fix(name, cat)
            cat = yaml.safe_load((CFG / name).read_text(encoding="utf-8"))
        total += audit(name, cat)
    print("CLEAN" if total == 0 else f"{total} suppressors remain")