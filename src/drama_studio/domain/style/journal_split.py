"""journal_split · photo -> hand-media transfer geometry, prompt and card composition.

Single source of truth shared by the P0 probe, the production route and the composition CLI.
Nothing about the frame is fixed: aspect, split layout and finished-card ratio are all inputs,
resolved against the actual source image. See docs/JOURNAL_SPLIT_PLAN.md.

Measured basis (run 20261203_p0 / _p0c, FLUX.3 Klein Q4_K_M, 16 steps, CFG 1.0, euler/simple):
a single reference latent plus medium-only wording repaints the whole frame while locking pose,
composition and identity. Adding a style-anchor reference leaks the anchor's *content* into the
scene, so the production route deliberately uses one reference.
"""
from __future__ import annotations

import math
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont, ImageOps

from drama_studio.paths import repo_root, resolve_asset

# Native photographic / cinema frames, not arbitrary numbers:
# 3:2 = 135 film & full-frame; 2:3 = the same frame upright; 4:3 = medium format (GFX/X2D/645);
# 5:4 = 4x5 large format; 1:1 = 6x6; 2.39:1 = anamorphic scope.
CANDIDATE_ASPECTS = ("auto", "3:2", "2:3", "16:10", "4:3", "5:4", "1:1", "4:5", "3:4", "9:16", "2.39:1")
CANDIDATE_TARGETS = ("3:4", "1:1", "4:3", "3:2")
FEED_RATIO = 0.75  # tallest card the feed shows uncropped

PAPER_RGB = (246, 240, 228)
HAND_FONT = "assets/fonts/patrick-hand/PatrickHand-Regular.ttf"  # SIL OFL 1.1, fetched by fetch_fonts.py
# Patrick Hand has no CJK glyphs: a Chinese watermark silently renders as blank space.
CJK_FONT = "assets/fonts/source-han-sans-cn/SourceHanSansCN-Regular.otf"  # SIL OFL 1.1

# The face is the one place where a watercolour wash turns muddy. Phrased positively:
# Turbo/Klein are distilled and take no negative prompt.
FACE_CLAUSE = ("The face is painted in clean translucent washes that keep the skin luminous, "
               "even and clear, with soft edges and gentle colour transitions.")


def snap16(v: float) -> int:
    return max(16, int(round(v / 16)) * 16)


def parse_ratio(spec: str) -> float:
    w, h = spec.split(":")
    return float(w) / float(h)


def parse_aspect(spec: str, source_size: tuple[int, int]) -> float:
    if spec == "auto":
        return source_size[0] / source_size[1]
    return parse_ratio(spec)


def feed_area(target: str) -> float:
    """Screen area in the feed relative to a 3:4 vertical card = 1.0.

    The feed is width-limited, so area goes as 1/ratio: a 3:2 landscape card takes half the
    screen of a 3:4 vertical one. Filling the card perfectly can still be the wrong cover choice.
    """
    return round(FEED_RATIO / max(parse_ratio(target), FEED_RATIO), 3)


def geometry(source_size: tuple[int, int], aspect: str, megapixels: float,
             crop_top: float = 0.5, crop_left: float = 0.5,
             layout: str = "auto", target: str = "3:4") -> dict:
    """Resolve crop box, generation size, split layout and paper canvas for one source."""
    w0, h0 = source_size
    r = parse_aspect(aspect, source_size)
    if r > w0 / h0:                      # wider than source -> crop height
        cw, chh = w0, w0 / r
        x = 0
        y = (h0 - chh) * crop_top
    else:                                # taller than source -> crop width
        cw, chh = h0 * r, h0
        x = (w0 - cw) * crop_left
        y = 0
    box = (int(round(x)), int(round(y)), int(round(x + cw)), int(round(y + chh)))
    gw = snap16((megapixels * 1e6 * r) ** 0.5)
    gh = snap16(gw / r)
    kept = (cw * chh) / (w0 * h0)

    tr = parse_ratio(target)
    stack, side = (gw, gh * 2), (gw * 2, gh)

    def dev(sz):
        return abs(math.log((sz[0] / sz[1]) / tr))

    chosen = layout if layout in ("stack", "side") else ("stack" if dev(stack) <= dev(side) else "side")
    comp = stack if chosen == "stack" else side
    cr = comp[0] / comp[1]
    canvas = (comp[0], snap16(comp[0] / tr)) if cr > tr else (snap16(comp[1] * tr), comp[1])
    fill = (comp[0] * comp[1]) / (canvas[0] * canvas[1])
    return {"aspect": aspect, "ratio": round(r, 4), "crop_box": box,
            "gen_size": (gw, gh), "source_area_kept": round(kept, 3),
            "layout": chosen, "target": target,
            "stack_size": stack, "side_size": side,
            "composite_size": comp, "composite_ratio": round(cr, 3),
            "canvas_size": canvas, "canvas_fill": round(fill, 3),
            "feed_area": feed_area(target)}


def platform_note(g: dict) -> str:
    comp, canvas = g["composite_size"], g["canvas_size"]
    word = "top/bottom" if g["layout"] == "stack" else "left/right"
    fill = g["canvas_fill"]
    if "paper_rail" in g:
        pad = f"paper title rail {g['paper_rail']} px, reserved footer {g['paper_footer']} px"
    elif fill >= 0.97:
        pad = "no paper margin needed"
    elif fill >= 0.6:
        pad = f"paper margin {1 - fill:.0%} of card -- room for a handwritten title"
    else:
        pad = f"paper margin {1 - fill:.0%} of card -- mostly empty, pick another aspect"
    return (f"{word} {comp[0]}x{comp[1]} on {g['target']} canvas "
            f"{canvas[0]}x{canvas[1]}, image fills {fill:.0%}; {pad}")


def transfer_prompt(style_id: str, *, face_clause: bool = True) -> str:
    """Medium / colour / constraints only -- subject, scene and composition come from the photo.

    ZImagePromptCompiler.compile() cannot be reused: its pick() is `override or fallback`, so it
    always emits the registry subject and scene, which would fight the reference image.
    """
    from drama_studio.domain.style.z_image_atlas import ZImageStyleAtlas

    d = ZImageStyleAtlas().get_style(style_id).dimensions
    parts = [f"Repaint this photograph as a {d.medium_style}.",
             d.color_texture[0].upper() + d.color_texture[1:] + ".",
             d.constraints[0].upper() + d.constraints[1:] + "."]
    # A style that already specifies how to draw the face keeps its own wording: the
    # photographic-skin clause below would fight an illustration recipe.
    if face_clause and "face" not in d.constraints.lower():
        parts.append(FACE_CLAUSE)
    return " ".join(parts)


DISSOLVE_LIMITED = (
    "Only the outermost border of the scene breaks up into scattered halftone dots and fades into "
    "warm cream sketchbook paper. The bookshelf, the window frame and the whole setting stay clearly "
    "readable right up to that fading edge, with generous empty paper beyond it.")

STYLISED_FACE = (
    "The face is drawn as a stylised illustration: large simply drawn eyes with a few clean lashes, "
    "a nose reduced to one short line, a small simple mouth and soft blush strokes on the cheeks.")

def production_prompt(style_id: str) -> str:
    base = transfer_prompt(style_id)
    if style_id == "ink_halftone_wash":
        return " ".join((base, DISSOLVE_LIMITED, STYLISED_FACE))
    return base


def production_geometry(source_size, aspect, megapixels, crop_top, crop_left, layout, target):
    expected = {"3:4": ("stack", 1.5), "1:1": ("side", 0.75)}
    if target not in expected:
        raise ValueError("journal split target must be 3:4 or 1:1")
    split, ratio = expected[target]
    if layout not in ("auto", split):
        raise ValueError(f"{target} needs {split} layout")
    actual = source_size[0] / source_size[1]
    if abs(actual / ratio - 1) > 0.02:
        raise ValueError(f"{target} needs a native source near ratio {ratio}")
    if aspect != "auto" and not math.isclose(parse_ratio(aspect), actual, rel_tol=0.02):
        raise ValueError("Requested aspect would crop the native source")
    g = geometry(source_size, "auto", megapixels, crop_top, crop_left, split, target)
    w = g["canvas_size"][0]
    if target == "3:4":
        w -= w % 3
    h = w * 4 // 3 if target == "3:4" else w
    g["canvas_size"] = (w, h)
    panel_w, panel_h = (w, h // 2) if split == "stack" else (w // 2, h)
    g["paper_rail"] = round(panel_w * 0.14)
    g["paper_footer"] = max(20, round(panel_h * 0.065))
    gw, gh = g["gen_size"]
    photo_scale = min(panel_w / gw, panel_h / gh)
    art_scale = min((panel_w - g["paper_rail"]) / gw, (panel_h - g["paper_footer"]) / gh)
    g["canvas_fill"] = round(gw * gh * (photo_scale**2 + art_scale**2) / (w * h), 3)
    return g


def _hand_font(size: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    path = resolve_asset(HAND_FONT, repo_root())
    if path.is_file():
        return ImageFont.truetype(str(path), size)
    return ImageFont.load_default()


def _font(asset: str, size: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    path = resolve_asset(asset, repo_root())
    if path.is_file():
        return ImageFont.truetype(str(path), size)
    return ImageFont.load_default()


def _is_cjk(ch: str) -> bool:
    o = ord(ch)
    return (0x2E80 <= o <= 0x9FFF or 0xF900 <= o <= 0xFAFF
            or 0x3000 <= o <= 0x303F or 0xFF00 <= o <= 0xFFEF)


SYMBOLS = "✧✦"  # four-pointed sparkles: neither hand font nor Source Han covers them


def _draw_sparkle(draw: ImageDraw.ImageDraw, cx: float, cy: float, r: float, fill) -> None:
    """Draw the little four-pointed star beside the watermark. Fonts render it as tofu."""
    inner = r * 0.28
    pts = []
    for i in range(8):
        ang = math.pi / 4 * i - math.pi / 2
        rad = r if i % 2 == 0 else inner
        pts.append((cx + rad * math.cos(ang),
                    cy + rad * math.sin(ang)))
    draw.polygon(pts, fill=fill)


def _draw_mixed(draw: ImageDraw.ImageDraw, text: str, size: int, fill,
                *, center=None, right_bottom=None, left_baseline=None) -> None:
    """Latin in the hand font, CJK in Source Han, sparkles drawn by hand; one baseline."""
    runs: list[list] = []
    for ch in text:
        kind = "sym" if ch in SYMBOLS else ("cjk" if _is_cjk(ch) else "lat")
        if runs and runs[-1][0] == kind:
            runs[-1][1] += ch
        else:
            runs.append([kind, ch])
    segs = []
    for kind, t in runs:
        if kind == "sym":
            segs.append((None, t, size * 0.72))
        else:
            f = _font(CJK_FONT if kind == "cjk" else HAND_FONT, size)
            segs.append((f, t, draw.textlength(t, font=f)))
    total = sum(w for _, _, w in segs)
    if center is not None:
        x, baseline = center[0] - total / 2, center[1] + size * 0.35
    elif right_bottom is not None:
        x, baseline = right_bottom[0] - total, right_bottom[1]
    else:
        x, baseline = left_baseline
    for f, t, w in segs:
        if f is None:
            for ch in t:
                _draw_sparkle(draw, x + w / 2, baseline - size * 0.30, size * 0.30, fill)
                x += w
        else:
            draw.text((x, baseline), t, font=f, fill=fill, anchor="ls")
            x += w


def default_sticker() -> Path:
    from tempfile import NamedTemporaryFile
    from drama_studio.paths import output_location

    path = output_location("assets", "journal_split", "bookmark-v1.png")
    if path.is_file():
        return path
    path.parent.mkdir(parents=True, exist_ok=True)
    icon = Image.new("RGBA", (180, 224))
    pen = ImageDraw.Draw(icon)
    shape = [(47, 31), (138, 44), (114, 195), (77, 168), (26, 184), (47, 31)]
    pen.line(shape, fill="white", width=18, joint="curve")
    pen.polygon(shape, fill=(162, 182, 165), outline=(70, 76, 65), width=3)
    pen.ellipse((82, 54, 93, 65), fill=(247, 237, 215))
    pen.line([(63, 134), (78, 119), (100, 105)], fill=(74, 87, 71), width=3)
    pen.ellipse((62, 116, 78, 125), fill=(74, 87, 71))
    pen.ellipse((82, 102, 92, 116), fill=(74, 87, 71))
    with NamedTemporaryFile(dir=path.parent, suffix=".png", delete=False) as temp:
        icon.save(temp, format="PNG")
    Path(temp.name).replace(path)
    return path


def _paper_card(photo, styled, geo, title, watermark, color, sticker):
    cw, ch = geo["canvas_size"]
    stack = geo["layout"] == "stack"
    canvas = Image.new("RGB", (cw, ch), PAPER_RGB)
    draw = ImageDraw.Draw(canvas)
    panel_w, panel_h = (cw, ch // 2) if stack else (cw // 2, ch)
    px, py = (0, panel_h) if stack else (panel_w, 0)
    rail = geo["paper_rail"]
    pad = max(3, round(panel_w * 0.012))
    footer = geo["paper_footer"]
    a = ImageOps.contain(photo, (panel_w, panel_h), Image.Resampling.LANCZOS)
    canvas.paste(a, ((panel_w - a.width) // 2, (panel_h - a.height) // 2))
    b = ImageOps.contain(styled, (panel_w - rail, panel_h - footer), Image.Resampling.LANCZOS)
    top = py + (panel_h - footer - b.height) // 2
    canvas.paste(b, (px + rail, top))
    # The square card already has paper above the two upright frames.
    # Use that space for larger lettering, with the bookmark below on the rail.
    title_width = rail if stack else min(2 * rail, panel_w)
    y = top + pad if stack else max(pad, top - title_width)
    if title:
        lines = title.split()
        if lines:
            size = max(12, round(title_width * 0.33))
            font = _hand_font(size)
            while size > 1 and max(draw.textlength(t, font=font) for t in lines) > title_width - 2 * pad:
                size -= 1
                font = _hand_font(size)
            for word in lines:
                draw.text((px + pad, y), word, font=font, fill=color, anchor="lt")
                y += size + pad
    if sticker:
        with Image.open(sticker) as art:
            icon = ImageOps.contain(art.convert("RGBA"), (rail - 2 * pad, rail), Image.Resampling.LANCZOS)
        canvas.paste(icon, (px + pad, y + pad), icon)
    if watermark:
        _draw_mixed(draw, watermark, max(12, footer // 2), (120, 110, 100),
                    right_bottom=(cw - pad, ch - footer // 3))
    return canvas


def compose_card(photo: Image.Image, styled: Image.Image, geo: dict, *,
                 title: str | None = None, watermark: str | None = None,
                 paper_grain: float = 0.05, title_pos: str = "band",
                 title_color: tuple = (72, 62, 54), sticker=None) -> Image.Image:
    """Lay the two halves onto a cream paper canvas at the chosen card ratio.

    The paper margin is produced here, not by the model: the probe showed the model does not
    reliably learn a paper edge from wording alone.
    """
    if title_pos == "paper":
        return _paper_card(photo, styled, geo, title, watermark, title_color, sticker or default_sticker())
    cw, ch = geo["canvas_size"]
    gw, gh = geo["gen_size"]
    comp = geo["composite_size"]
    canvas = Image.new("RGB", (cw, ch), PAPER_RGB)
    if paper_grain > 0:
        noise = Image.effect_noise((cw, ch), 12.0).convert("RGB")
        canvas = Image.blend(canvas, noise, paper_grain)

    a = photo.convert("RGB").resize((gw, gh), Image.Resampling.LANCZOS)
    b = styled.convert("RGB").resize((gw, gh), Image.Resampling.LANCZOS)
    ox, oy = (cw - comp[0]) // 2, (ch - comp[1]) // 2
    canvas.paste(a, (ox, oy))
    canvas.paste(b, (ox, oy + gh) if geo["layout"] == "stack" else (ox + gw, oy))

    draw = ImageDraw.Draw(canvas)
    bottom = ch - (oy + comp[1])
    band_top, band_bottom = oy, bottom
    if title and title_pos == "corner":
        # The repaint brings its own cream paper; write on that instead of a canvas band.
        lines = title.split(chr(10))
        size = max(28, min(96, int(comp[1] * 0.075)))
        x = ox + int(comp[0] * 0.05)
        y = oy + comp[1] - int(comp[1] * 0.06) - (len(lines) - 1) * int(size * 1.05)
        for line in lines:
            _draw_mixed(draw, line, size, title_color, left_baseline=(x, y))
            y += int(size * 1.05)
    elif title:
        if band_top >= 64:
            size = max(24, min(110, int(band_top * 0.55)))
            y = (band_top - size) // 2
            _draw_mixed(draw, title, size, title_color, center=(cw // 2, y + size // 2))
        elif band_bottom >= 64:
            size = max(24, min(110, int(band_bottom * 0.55)))
            y = oy + comp[1] + band_bottom // 2
            _draw_mixed(draw, title, size, title_color, center=(cw // 2, y))
    if watermark:
        size = max(16, min(34, ch // 45))
        _draw_mixed(draw, watermark, size, (120, 110, 100), right_bottom=(cw - 24, ch - 18))
    return canvas


def crop_source(src: Image.Image, geo: dict) -> Image.Image:
    """Crop and resample the source to the generation size the workflow will be asked for."""
    gw, gh = geo["gen_size"]
    return src.crop(geo["crop_box"]).resize((gw, gh), Image.Resampling.LANCZOS)


def save_triplet(photo: Image.Image, styled: Image.Image, card: Image.Image,
                 out_dir: Path, stem: str) -> dict[str, Path]:
    """Write the three deliverables: original, styled, composite."""
    out_dir.mkdir(parents=True, exist_ok=True)
    paths = {"original": out_dir / f"{stem}_original.png",
             "styled": out_dir / f"{stem}_styled.png",
             "split": out_dir / f"{stem}_split.jpg"}
    photo.save(paths["original"])
    styled.save(paths["styled"])
    card.save(paths["split"], quality=95, subsampling=0)
    return paths