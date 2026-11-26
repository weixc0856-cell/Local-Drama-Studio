"""Diversity audit: catch any dimension that collapsed to a single value.

Recurring failure in this project (2026-11-23): pushing one quality flattens another.
Boldness was reached by making every P theme swimwear; mood was reached by replacing
气质 words; and the same boldness TRIPLE (plunging + open back + thigh slit) got pasted
onto almost every theme. Each is the same bug — a dimension with one value is not a range.

This benchmark exists to map aesthetic RANGE, so a collapsed dimension is a defect even
when every individual image looks good.

  python scripts/audit_style_diversity.py
"""

from __future__ import annotations

import re
from collections import Counter
from pathlib import Path

import yaml

CFG = Path(__file__).resolve().parent.parent / "config"
CATALOGS = ["visual_style_catalog.yaml", "visual_style_x_catalog.yaml"]

# First match wins; ordered specific -> general.
GARMENTS = [
    ("swimwear", r"bikini|monokini|swimsuit|tankini"),
    ("body-art", r"body paint|marble sculpture|pure backlit silhouette"),
    ("traditional", r"qipao|hanfu|kimono"),
    ("leather/harness", r"leather|harness|bustier"),
    ("robe/loungewear", r"\brobe\b|pyjama|camisole"),
    ("slip dress", r"slip dress"),
    ("tailoring", r"blazer|pencil skirt|trench coat"),
    ("dance/stage", r"flamenco|cabaret|burlesque|showgirl"),
    ("evening gown", r"evening gown|court gown|couture gown|satin gown|velvet gothic gown|\bgown\b"),
    ("day dress", r"summer dress|cotton dress|floral long dress|mini dress|beach dress|chiffon gown"),
    ("knit/casual", r"knit sweater|linen trousers"),
]
LIGHTS = [
    ("hard chiaroscuro/spot", r"chiaroscuro|spotlight|hard side key|narrow beam"),
    ("neon", r"neon"),
    ("candle/lantern", r"candlelight|lantern"),
    ("golden hour", r"golden hour|golden afternoon|golden sea|sunset|golden backlight"),
    ("soft window", r"window light"),
    ("daylight", r"daylight|diffused backlight|morning ocean light"),
    ("moonlight", r"moonlight"),
]
ENVIRONMENTS = [
    ("interior", r"interior|suite|doorway|bedroom|boudoir|cabin|hall|room|studio"),
    ("stage", r"stage|theatrical|ballroom|cabaret"),
    ("garden/nature", r"garden|forest|foliage|grove|hillside|terrace|meadow"),
    ("urban", r"street|city|alley|rooftop|urban|balcony"),
    ("water", r"pool|sea\b|ocean|beach|yacht|shoreline|coastal|water"),
]
# Known failure mode: naming lighting EQUIPMENT puts the equipment in frame.
EQUIPMENT = re.compile(r"softbox|light stand|lamp head|\bspotlight\b|umbrella light|beauty dish", re.I)
BOLD_TRIPLE = [r"plunging", r"open back", r"slit"]


def bucket(text: str, table) -> str:
    for name, pat in table:
        if re.search(pat, text, re.I):
            return name
    return "other"


def audit(name: str, cat: dict) -> int:
    hits = 0
    themes = cat["themes"]
    people = {t: v for t, v in themes.items() if v.get("kind", "people") == "people"}
    print(f"\n### {name}  ({len(themes)} themes, {len(people)} people)")

    bases = Counter(v["base"] for v in themes.values())
    print(f"  base recipes used: {len(bases)} — {bases.most_common(3)}")
    for b, n in bases.items():
        if n * 2 > len(themes):
            hits += 1
            print(f"  COLLAPSE base: {b} covers {n}/{len(themes)} themes")

    series: dict[str, list] = {}
    for tid, v in people.items():
        series.setdefault(v["series"], []).append(tid)
    for s, tids in sorted(series.items()):
        if len(tids) < 4:
            continue
        for label, table, field in (("garment", GARMENTS, "wardrobe"),
                                    ("lighting", LIGHTS, "lighting"),
                                    ("environment", ENVIRONMENTS, "environment")):
            counts = Counter(bucket(themes[t][field], table) for t in tids)
            top, n = counts.most_common(1)[0]
            print(f"  series {s} {label}: {dict(counts)}")
            if top != "other" and n * 2 > len(tids):
                hits += 1
                print(f"  COLLAPSE series {s} {label}: {top} = {n}/{len(tids)}")
        sb = Counter(themes[t]["base"] for t in tids)
        top, n = sb.most_common(1)[0]
        if n * 2 > len(tids):
            # base is INERT here: build_prompt overrides all 7 dimensions, so swapping the
            # recipe leaves the compiled prompt byte-identical (verified 2026-11-23).
            print(f"  INFO series {s} base label: {top} = {n}/{len(tids)} (does not reach the prompt)")

    triple = [t for t, v in people.items()
              if all(re.search(p, v["wardrobe"], re.I) for p in BOLD_TRIPLE)]
    print(f"  boldness triple (plunging+open back+slit): {len(triple)}/{len(people)} people themes")
    if len(triple) * 2 > len(people):
        hits += 1
        print(f"  COLLAPSE boldness vocabulary: {', '.join(triple)}")
    feats = ["plunging", "open back", "slit", "sheer", "high-cut", "bare midriff",
             "cut-away", "off-shoulder", "bare shoulders", "thin-strap", "wet"]
    hist = {f: sum(1 for v in people.values() if re.search(f, v["wardrobe"], re.I)) for f in feats}
    print(f"  boldness feature spread: {hist}")
    dominant = [f for f, n in hist.items() if n * 2 > len(people)]
    if dominant:
        hits += 1
        print(f"  COLLAPSE boldness feature: {dominant} used in over half the people themes")

    for tid, v in people.items():
        if EQUIPMENT.search(v["lighting"]):
            hits += 1
            print(f"  EQUIPMENT-IN-FRAME {tid}.lighting: {v['lighting']}")

    seen: dict[str, str] = {}
    for tid, v in people.items():
        w = v["wardrobe"].strip()
        if w in seen:
            hits += 1
            print(f"  DUPLICATE wardrobe: {tid} == {seen[w]}")
        seen[w] = tid
    seen = {}
    for tid, v in people.items():
        col = v["color"].strip()
        if col in seen:
            hits += 1
            print(f"  DUPLICATE color: {tid} == {seen[col]}")
        seen[col] = tid
    return hits


if __name__ == "__main__":
    total = 0
    for name in CATALOGS:
        total += audit(name, yaml.safe_load((CFG / name).read_text(encoding="utf-8")))
    print(f"\n{total} collapsed dimensions / defects")