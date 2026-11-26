"""Regression guards for the taxonomy-driven image benchmark.

The defect these exist to prevent: the older style-range runner passed all 7 compiler
dimensions, so its `base` atlas recipe never reached the prompt (verified 2026-11-23).
A style library that silently ignores its own recipes is not a capability map.
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

import pytest
import yaml

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "scripts"))

from benchmark_image_styles import (CFG, VARIATIONS, Taxonomy, case_id, expand,  # noqa: E402
                                    select_styles)


PHASE1 = next(p for p in yaml.safe_load(
    (CFG / "image_benchmark_plan.yaml").read_text(encoding="utf-8"))["phases"]
    if p["id"] == "phase1")


@pytest.fixture(scope="module")
def tax() -> Taxonomy:
    return Taxonomy(CFG / "style_taxonomy" / "taxonomy.yaml")


def case(tax: Taxonomy, style: str, **over) -> dict:
    st = tax.style(style)
    base = {
        "style": style,
        "subject": (st.get("subjects") or ["portrait_halfbody"])[0],
        "use_case": st.get("use_case", "neutral"),
        "engine": "z_image_turbo", "seed_letter": "A", "seed": 7101,
        "attributes": st.get("attributes", {}), "phase": "test",
    }
    return {**base, **over}


def test_shipped_taxonomy_is_valid(tax):
    assert tax.validate() == []


def test_base_recipe_reaches_the_prompt(tmp_path):
    """Swapping the atlas recipe must change the prompt for any dimension left open.

    A style that specifies all 7 dimensions overrides the recipe completely — correct
    precedence, but it makes `base` decorative, so this test uses a minimal style.
    """
    raw = yaml.safe_load((CFG / "style_taxonomy" / "taxonomy.yaml").read_text(encoding="utf-8"))
    # Leave lighting/color_texture open on the medium so the recipe has something to fill.
    raw["l1_mediums"]["traditional_media"] = {"medium_style": "hand-made traditional artwork"}
    raw["l2_styles"]["minimal"] = {
        "zh": "最小条目", "en": "Minimal", "l1": "traditional_media",
        "medium_style": "cyanotype contact print", "subjects": ["mountain_temple"],
    }
    path = tmp_path / "taxonomy.yaml"
    path.write_text(yaml.safe_dump(raw, allow_unicode=True), encoding="utf-8")
    t = Taxonomy(path)
    c = case(t, "minimal")
    assert len(t.resolve(c)) < 7, "fixture must leave dimensions open"
    assert t.compile(c) != t.compile({**c, "base": "luxury_product"})


def test_fully_specified_style_overrides_the_recipe(tax):
    """Explicit data wins; documented so curators know when base contributes nothing."""
    c = case(tax, "ink_wash")
    assert len(tax.resolve(c)) == 7
    assert tax.compile(c) == tax.compile({**c, "base": "luxury_product"})


def test_style_medium_leads_the_prompt(tax):
    """The lead clause sets the medium; a generic L1 phrase there renders the wrong medium."""
    prompt = tax.compile(case(tax, "ink_wash"))
    assert prompt.startswith("A Chinese ink-wash painting")


def test_constraints_compose_across_layers(tax):
    """Subject boundary and use-case typography are independent assertions, not alternatives."""
    prompt = tax.compile(case(tax, "swiss_poster", subject="bilingual_poster", use_case="poster")).lower()
    assert "no watermark" in prompt
    assert "typography" in prompt
    assert 'the text "山水之间 between mountains"' in prompt


def test_non_photoreal_medium_has_no_skin_realism_anchor(tax):
    """A shared realistic-skin anchor drags illustration styles back into photographs."""
    for style in ("ink_wash", "guofeng_gongbi", "cel_anime", "clay_render", "swiss_poster"):
        prompt = tax.compile(case(tax, style))
        assert "fine pores" not in prompt, style
        assert "plastic smoothing" not in prompt, style


def test_people_subjects_carry_the_hard_boundary(tax):
    for style in ("editorial_fashion_photo", "cinematic_film_still"):
        prompt = tax.compile(case(tax, style))
        assert "eighteen or older" in prompt
        assert "no explicit genital display and no sexual acts" in prompt


def test_every_people_prompt_says_what_the_figure_wears(tax):
    """Measured 2026-11-26: with no clothing named, photoreal portrait prompts drift
    into topless figure studies (320 of 332 people images on the first sweep). A
    garment in the tail constraints was not enough — ambient_portrait and
    candid_portrait still came out bare — so the anchor must sit in the lead clause,
    which is what the model actually obeys."""
    people = {sid for sid, spec in tax.l3.items() if spec.get("kind") == "people"}
    assert people, "no people subjects found; the guard would be vacuous"
    cases = [c for c in expand(tax, PHASE1) if c["subject"] in people]
    assert len(cases) > 300, f"expected the full people sweep, got {len(cases)}"
    bare = [case_id(c) for c in cases
            if ", wearing " not in tax.compile(c).split(".")[0]]
    assert not bare, f"{len(bare)} people lead clause(s) name no garment: {bare[:3]}"


def test_every_people_medium_can_dress_its_subject(tax):
    """A people style in an L1 with no wardrobe list would silently compile bare."""
    tables = yaml.safe_load(VARIATIONS.read_text(encoding="utf-8"))
    by_l1 = tables.get("wardrobes") or {}
    by_style = tables.get("wardrobe_by_style") or {}
    by_subject = tables.get("wardrobe_by_subject") or {}
    people = {sid for sid, spec in tax.l3.items() if spec.get("kind") == "people"}
    missing = sorted({st["l1"] for sid, st in tax.l2.items()
                      if set(st.get("subjects") or tax.defaults.get("subject")) & people
                      and st["l1"] not in by_l1 and sid not in by_style
                      and not (set(st.get("subjects") or []) & set(by_subject))})
    assert not missing, f"people styles in L1(s) with no wardrobe list: {missing}"


def test_skin_anchor_is_scoped_to_people_subjects(tax):
    """The photoreal skin anchor must not land in a landscape or a product render."""
    assert "fine pores" not in tax.compile(case(tax, "astro_nightscape"))
    assert "fine pores" in tax.compile(case(tax, "editorial_fashion_photo"))


def test_use_case_scene_beats_subject_default(tax):
    """product_white declares a white sweep; the subject's dark studio must not win."""
    prompt = tax.compile(case(tax, "white_bg_product", use_case="product_white"))
    assert "pure white seamless background" in prompt
    assert "dark studio sweep" not in prompt


def test_use_case_drives_size(tax):
    assert tax.size(case(tax, "editorial_fashion_photo", use_case="xhs_cover")) == [896, 1152]
    assert tax.size(case(tax, "editorial_fashion_photo", use_case="douyin_cover")) == [768, 1360]
    assert tax.size(case(tax, "product_macro_photo")) == [1024, 1024]


def test_adding_a_style_needs_data_only(tmp_path, tax):
    """A brand-new niche style compiles with no code change and no atlas recipe of its own."""
    raw = yaml.safe_load((CFG / "style_taxonomy" / "taxonomy.yaml").read_text(encoding="utf-8"))
    raw["l2_styles"]["gyotaku_fish_rubbing"] = {
        "zh": "鱼拓", "en": "Gyotaku fish rubbing", "l1": "traditional_media",
        "medium_style": "gyotaku fish rubbing printed in sumi ink on washi paper",
        "color_texture": "monochrome ink, scale-by-scale texture, paper fibre",
        "subjects": ["precision_camera"], "niche": True, "source_ids": ["curated"],
    }
    path = tmp_path / "taxonomy.yaml"
    path.write_text(yaml.safe_dump(raw, allow_unicode=True), encoding="utf-8")
    extended = Taxonomy(path)
    assert extended.validate() == []
    prompt = extended.compile(case(extended, "gyotaku_fish_rubbing"))
    assert prompt.startswith("A gyotaku fish rubbing")
    assert "gyotaku_fish_rubbing" in select_styles(extended, {"l1": "all"})
    assert "gyotaku_fish_rubbing" in select_styles(extended, {"niche_only": True})


def test_validation_names_structural_gaps(tmp_path):
    raw = {
        "defaults": {"base": "editorial_fashion", "sizes": {"square": [1024, 1024]}},
        "l1_mediums": {"photoreal": {"medium_style": "photograph"}},
        "l2_styles": {
            "no_medium": {"l1": "photoreal"},
            "bad_l1": {"l1": "nonexistent", "medium_style": "x"},
            "bad_base": {"l1": "photoreal", "medium_style": "x", "base": "no_such_recipe"},
            "bad_refs": {"l1": "photoreal", "medium_style": "x",
                         "subjects": ["ghost"], "use_case": "ghost",
                         "attributes": {"lighting": "lighting.ghost"}},
        },
        "l3_subjects": {}, "l4_use_cases": {}, "l5_attributes": {"lighting": {}},
    }
    path = tmp_path / "taxonomy.yaml"
    path.write_text(yaml.safe_dump(raw), encoding="utf-8")
    problems = "\n".join(Taxonomy(path).validate())
    assert "no_medium: no medium_style" in problems
    assert "bad_l1: l1 'nonexistent'" in problems
    assert "atlas recipe 'no_such_recipe' does not exist" in problems
    assert "subjects references unknown 'ghost'" in problems
    assert "use_case references unknown 'ghost'" in problems
    assert "does not resolve" in problems


def test_selection_never_drops_niche_by_default(tax):
    assert set(select_styles(tax, {"l1": "all"})) == set(tax.l2)


def test_expand_crosses_styles_subjects_and_seeds(tax):
    phase = {"id": "t", "select": {"styles": ["editorial_fashion_photo"]},
             "subjects": ["portrait_halfbody", "rainy_night_pair"],
             "engines": ["z_image_turbo", "flux3_klein"],
             "seeds": {"A": 1, "B": 2}, "images_per_style": 2}
    cases = expand(tax, phase)
    # A style declaring its own `subjects` keeps them; the phase set is the fallback.
    assert {c["subject"] for c in cases} == {"portrait_halfbody"}
    assert {c["engine"] for c in cases} == {"z_image_turbo", "flux3_klein"}
    assert {c["seed_letter"] for c in cases} == {"A", "B"}
    assert len(cases) == 2 * 2 * 2

def test_article_follows_sound_not_spelling():
    """'An HDR tone-mapped look' — the H is read 'aitch', so the vowel-letter rule fails."""
    from drama_studio.domain.style.z_image_atlas import _article_for

    assert _article_for("HDR tone-mapped look") == "An"
    assert _article_for("ink-wash painting") == "An"
    assert _article_for("Swiss international poster") == "A"
    assert _article_for("university lecture-hall mural") == "A"
    assert _article_for("hour-long exposure") == "An"
    assert _article_for("photorealistic photograph") == "A"


def test_every_lead_is_a_clean_noun_phrase(tax):
    """The compiler emits 'A <medium> of <subject>'. A prepositional tail in the medium
    collides with that 'of' ("shot on a full-frame camera of a woman"), and a bare
    vowel-letter article rule turns acronyms into 'A HDR'."""
    plan = yaml.safe_load((CFG / "image_benchmark_plan.yaml").read_text(encoding="utf-8"))
    phase = next(p for p in plan["phases"] if p["id"] == "phase1")
    tails = (" shot on ", " shot with ", " brushed on ", " sculpted in ", " painted for ",
             " built from ", " assembled in ", " pulled by ", " on sized ", " photographed ")
    for c in expand(tax, phase):
        lead = tax.compile(c).split(".")[0]
        medium = tax.resolve(c)["medium_style"]
        assert not medium.lower().startswith(("a ", "an ", "the ")), f"{c['style']}: {medium}"
        for tail in tails:
            assert tail not in medium.lower(), f"{c['style']}: medium tail{tail!r} in {medium!r}"
        assert not lead.startswith("A HDR"), f"{c['style']}: {lead[:60]}"


def test_typographic_formats_are_portrait_and_text_is_locked(tax):
    """Posters and covers are 2:3, and every one of them locks its on-screen text."""
    for style in ("swiss_poster", "screenprint_poster", "letterpress_type",
                  "kinetic_type_poster", "bauhaus_grid_poster", "book_jacket_design"):
        c = case(tax, style)
        size = tax.size(c)
        assert size[0] < size[1], f"{style} should be portrait, got {size}"
        assert 'The text "' in tax.compile(c), f"{style} lost its locked text"


def test_phase1_draws_four_distinct_variants(tax):
    """Phase 1 is four images per style — A typical, B subject swap, C framing register,
    D signature intensity — and no variant is allowed to differ by seed alone."""
    from collections import defaultdict

    plan = yaml.safe_load((CFG / "image_benchmark_plan.yaml").read_text(encoding="utf-8"))
    phase = next(p for p in plan["phases"] if p["id"] == "phase1")
    cases = expand(tax, phase)
    by_style = defaultdict(list)
    for c in cases:
        by_style[c["style"]].append(c)

    assert len(cases) == 4 * len(by_style) == 920
    for sid, cs in by_style.items():
        assert [c["variation"] for c in cs] == ["A", "B", "C", "D"], sid
        assert len({tax.compile(c) for c in cs}) == 4, f"{sid}: duplicate prompt"
        assert len({c["seed"] for c in cs}) == 4, f"{sid}: duplicate seed"
        assert len({case_id(c) for c in cs}) == 4, f"{sid}: duplicate case id"
        for c in cs[1:]:
            assert c["variation_changes"], f"{sid}/{c['variation']} rewrote nothing"
            assert c["variation_type"] != "representative", sid


def test_smoke_phase_stays_one_image_per_style(tax):
    """The smoke run proves the chain; it is never counted as Phase-1 variation data."""
    plan = yaml.safe_load((CFG / "image_benchmark_plan.yaml").read_text(encoding="utf-8"))
    phase = next(p for p in plan["phases"] if p["id"] == "smoke")
    cases = expand(tax, phase)
    assert len(cases) == len({c["style"] for c in cases})
    assert all(c.get("variation") is None for c in cases)
