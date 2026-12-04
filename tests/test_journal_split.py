from __future__ import annotations

from PIL import Image

from drama_studio.domain.style.journal_split import (
    CANDIDATE_ASPECTS, compose_card, crop_source, feed_area, geometry,
    platform_note, transfer_prompt,
)

SRC = (1536, 2048)  # the 3:4 portrait the editorial series actually produces


def test_auto_keeps_the_whole_source():
    g = geometry(SRC, "auto", 1.2)
    assert g["source_area_kept"] == 1.0
    assert g["crop_box"] == (0, 0, *SRC)


def test_explicit_aspect_crops_and_reports_how_much_is_lost():
    g = geometry(SRC, "3:2", 1.2, crop_top=0.0)
    assert g["source_area_kept"] == 0.5
    assert g["crop_box"] == (0, 0, 1536, 1024)


def test_generation_size_follows_the_budget_and_is_snapped():
    for spec in CANDIDATE_ASPECTS:
        g = geometry(SRC, spec, 1.2)
        gw, gh = g["gen_size"]
        assert gw % 16 == 0 and gh % 16 == 0
        assert 0.9e6 < gw * gh < 1.5e6


def test_crop_anchor_moves_the_window():
    top = geometry(SRC, "3:2", 1.2, crop_top=0.0)["crop_box"]
    bottom = geometry(SRC, "3:2", 1.2, crop_top=1.0)["crop_box"]
    assert top[1] == 0 and bottom[3] == SRC[1]


def test_two_portrait_halves_side_by_side_make_a_landscape():
    g = geometry(SRC, "auto", 1.2, layout="side", target="3:2")
    assert g["composite_size"] == (g["gen_size"][0] * 2, g["gen_size"][1])
    assert g["canvas_fill"] > 0.97  # zero crop, zero paper


def test_stacking_a_portrait_source_cannot_fill_a_portrait_card():
    g = geometry(SRC, "auto", 1.2, layout="stack", target="3:4")
    assert g["canvas_fill"] <= 0.51


def test_feed_area_penalises_landscape_cards():
    assert feed_area("3:4") == 1.0
    assert feed_area("1:1") == 0.75
    assert feed_area("3:2") == 0.5


def test_auto_layout_picks_the_closer_fit():
    assert geometry(SRC, "3:2", 1.2, layout="auto", target="3:4")["layout"] == "stack"
    assert geometry(SRC, "auto", 1.2, layout="auto", target="3:2")["layout"] == "side"


def test_platform_note_names_the_layout_and_the_paper():
    g = geometry(SRC, "auto", 1.2, layout="side", target="1:1")
    note = platform_note(g)
    assert "left/right" in note and "paper margin" in note


def test_transfer_prompt_is_medium_only_and_protects_the_face():
    from drama_studio.domain.style.z_image_atlas import ZImageStyleAtlas

    style = ZImageStyleAtlas().get_style("watercolor")
    prompt = transfer_prompt("watercolor")
    assert style.dimensions.medium_style in prompt
    assert "face" in prompt and "translucent" in prompt
    # compile() would inject the registry subject/scene and fight the reference photo
    assert style.dimensions.subject not in prompt
    assert style.dimensions.scene not in prompt


def test_compose_card_places_halves_and_pads_to_the_target():
    g = geometry(SRC, "auto", 0.3, layout="side", target="1:1")
    gw, gh = g["gen_size"]
    photo = Image.new("RGB", (gw, gh), (200, 30, 30))
    styled = Image.new("RGB", (gw, gh), (30, 30, 200))
    card = compose_card(photo, styled, g, paper_grain=0.0)
    assert card.size == g["canvas_size"]
    cw, ch = card.size
    ox, oy = (cw - gw * 2) // 2, (ch - gh) // 2
    assert card.getpixel((ox + 4, oy + 4)) == (200, 30, 30)
    assert card.getpixel((ox + gw + 4, oy + 4)) == (30, 30, 200)
    assert card.getpixel((cw // 2, 4)) == (246, 240, 228)  # paper margin above


def test_compose_card_stacks_vertically():
    g = geometry(SRC, "3:2", 0.3, layout="stack", target="3:4")
    gw, gh = g["gen_size"]
    photo = Image.new("RGB", (gw, gh), (200, 30, 30))
    styled = Image.new("RGB", (gw, gh), (30, 30, 200))
    card = compose_card(photo, styled, g, paper_grain=0.0)
    ox, oy = (card.size[0] - gw) // 2, (card.size[1] - gh * 2) // 2
    assert card.getpixel((ox + 4, oy + 4)) == (200, 30, 30)
    assert card.getpixel((ox + 4, oy + gh + 4)) == (30, 30, 200)


def test_crop_source_matches_the_requested_generation_size():
    g = geometry(SRC, "3:2", 1.2, crop_top=0.04)
    out = crop_source(Image.new("RGB", SRC, (10, 20, 30)), g)
    assert out.size == g["gen_size"]

def test_route_sends_the_compiled_prompt_not_the_empty_cli_prompt(tmp_path, monkeypatch):
    """Regression: the P1 run submitted an empty positive prompt.

    _run_image_production compiles a medium-only prompt from --style, but the journal_split
    branch used to read args.prompt (empty when only --style is given). Klein then just
    reconstructed the reference photo, so the 'styled' half was still a photograph.
    """
    import sys
    from pathlib import Path
    from types import SimpleNamespace

    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
    import produce
    from PIL import Image as _Image

    src = tmp_path / "src.png"
    _Image.effect_noise((768, 1024), 40.0).convert("RGB").save(src)
    monkeypatch.setenv("DRAMA_OUTPUT_ROOT", str(tmp_path))
    comfy_input = tmp_path / "comfy-input"
    comfy_input.mkdir()
    monkeypatch.setattr(produce, "COMFY_INPUT", comfy_input)
    for name in ("PROJECTS_DIR", "BUILD_DIR", "DELIVER_DIR"):
        monkeypatch.setattr(produce, name, tmp_path / name.lower())
    monkeypatch.setattr(produce, "check_comfy_live", lambda: True)

    seen = {}

    def fake_transfer(prompt, width, height, seed, prefix, input_image, *, task_id=None, workflow_path=None):
        seen["prompt"] = prompt
        out = tmp_path / "styled.png"
        _Image.effect_noise((width, height), 40.0).convert("RGB").save(out)
        return out

    monkeypatch.setattr(produce, "produce_flux3_style_transfer", fake_transfer)
    args = SimpleNamespace(
        project="t", type="journal_split", prompt="", style="watercolor", image=str(src),
        width=768, height=1024, seed=7, aspect="auto", megapixels=0.3, crop_top=0.5,
        crop_left=0.5, layout="side", target="1:1", title=None, watermark=None, dry_run=False,
    )
    produce._run_image_production(args)
    assert seen["prompt"] == transfer_prompt("watercolor")
    assert "watercolour" in seen["prompt"].lower() or "watercolor" in seen["prompt"].lower()


def test_cjk_watermark_renders_ink():
    """Patrick Hand has no CJK glyphs; a Chinese watermark used to vanish."""
    import pytest
    from PIL import ImageStat
    from drama_studio.domain.style.journal_split import CJK_FONT
    from drama_studio.paths import repo_root, resolve_asset

    if not resolve_asset(CJK_FONT, repo_root()).is_file():
        pytest.skip("Source Han Sans CN is not installed; run scripts/fetch_fonts.py")

    g = geometry((768, 1024), "auto", 0.3, layout="side", target="1:1")
    gw, gh = g["gen_size"]
    flat = Image.new("RGB", (gw, gh), (255, 255, 255))
    cw, ch = g["canvas_size"]
    box = (cw - 320, ch - 60, cw, ch)
    latin = compose_card(flat, flat, g, watermark="by studio", paper_grain=0.0)
    cjk = compose_card(flat, flat, g, watermark="by 喵星星", paper_grain=0.0)
    assert ImageStat.Stat(cjk.crop(box).convert("L")).stddev[0] > 1.0
    assert ImageStat.Stat(cjk.crop(box)).mean[0] < ImageStat.Stat(latin.crop(box)).mean[0]


def test_illustration_style_keeps_its_own_face_wording():
    """The photographic-skin clause must not fight a style that redraws the face."""
    from drama_studio.domain.style.journal_split import FACE_CLAUSE

    prompt = transfer_prompt("ink_halftone_wash")
    assert "halftone" in prompt and "blush" in prompt
    assert FACE_CLAUSE not in prompt
    # a style with no face wording still gets the default protective clause
    assert FACE_CLAUSE in transfer_prompt("watercolor")


def test_corner_title_writes_inside_the_picture():
    """A full-bleed card has no paper band; the caption goes on the repaint's own paper."""
    g = geometry((1536, 1024), "3:2", 0.3, layout="stack", target="3:4")
    gw, gh = g["gen_size"]
    flat = Image.new("RGB", (gw, gh), (250, 246, 236))
    plain = compose_card(flat, flat, g, paper_grain=0.0)
    band = compose_card(flat, flat, g, title="One More Chapter", paper_grain=0.0)
    corner = compose_card(flat, flat, g, title="One More\nChapter",
                          title_pos="corner", paper_grain=0.0)
    assert plain.tobytes() == band.tobytes()      # no band -> nothing drawn
    assert plain.tobytes() != corner.tobytes()    # corner writes anyway


def test_sparkle_watermark_is_drawn_not_tofu():
    from PIL import ImageStat

    g = geometry((768, 1024), "auto", 0.3, layout="side", target="1:1")
    gw, gh = g["gen_size"]
    flat = Image.new("RGB", (gw, gh), (255, 255, 255))
    cw, ch = g["canvas_size"]
    box = (cw - 300, ch - 60, cw, ch)
    without = compose_card(flat, flat, g, watermark="by 喵星星", paper_grain=0.0)
    with_star = compose_card(flat, flat, g, watermark="by 喵星星 ✧", paper_grain=0.0)
    assert ImageStat.Stat(with_star.crop(box)).mean[0] < ImageStat.Stat(without.crop(box)).mean[0]


def test_production_cover_rejects_cropping_a_portrait():
    import pytest
    from drama_studio.domain.style.journal_split import production_geometry

    with pytest.raises(ValueError, match="native source"):
        production_geometry(SRC, "3:2", 1.2, 0.5, 0.5, "auto", "3:4")


def test_production_paper_keeps_the_complete_source_and_a_clear_title_rail():
    from drama_studio.domain.style.journal_split import PAPER_RGB, production_geometry

    for source, target, layout in [((1344, 896), "3:4", "stack"), (SRC, "1:1", "side")]:
        geo = production_geometry(source, "auto", 0.3, 0.5, 0.5, "auto", target)
        assert geo["crop_box"] == (0, 0, *source)
        assert geo["layout"] == layout
        flat = Image.new("RGB", geo["gen_size"], "black")
        card = compose_card(flat, flat, geo, title="After the Drizzle", title_pos="paper")
        w, h = card.size
        assert w * (4 if layout == "stack" else 1) == h * (3 if layout == "stack" else 1)
        x, y = (0, h // 2) if layout == "stack" else (w // 2, 0)
        assert card.getpixel((x, y)) == PAPER_RGB
        assert card.getpixel((w - 1, h - 1)) == PAPER_RGB
