"""Full-category / full-style image benchmark — taxonomy-driven, engine-agnostic.

Adding a style must never require editing this file. Everything the runner knows about
styles lives in config/style_taxonomy/taxonomy.yaml; what to render lives in
config/image_benchmark_plan.yaml. A new style is one YAML entry.

Prompt assembly is per-dimension fallback:
    L2 style -> L1 medium -> L3 subject / L4 use case -> atlas recipe -> omit
Unspecified dimensions are passed as None so the atlas recipe actually reaches the prompt.
(The older benchmark_visual_style_range.py passed all 7 dimensions, which made its `base`
field inert — verified 2026-11-23. That script is left untouched; runs still depend on it.)

Engines are selected by data, never by style name. Sizes come from the use case aspect.
Every image carries full traceability: case id, L1-L5 tags, model + workflow, complete
prompt, sampler params, seed, elapsed seconds.

  python scripts/benchmark_image_styles.py --plan phase1 --dry-run   # compile only, no GPU
  python scripts/benchmark_image_styles.py --plan phase1 --run p1    # background only
"""

from __future__ import annotations

import argparse
import json
import shutil
import zlib
import sys
import urllib.request
from pathlib import Path

import yaml

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT / "src"))
sys.path.insert(0, str(REPO_ROOT / "scripts"))
import produce  # noqa: E402
import test_image_2k_4k as probe  # noqa: E402

from drama_studio.domain.style.z_image_atlas import (  # noqa: E402
    ZImageStyleAtlas, ZImagePromptCompiler,
)

CFG = REPO_ROOT / "config"
IMG_TIMEOUT = 600
DIMENSIONS = ("subject", "scene", "composition", "lighting",
              "medium_style", "color_texture", "constraints")


def load_yaml(path: Path) -> dict:
    return yaml.safe_load(path.read_text(encoding="utf-8")) or {}


def worker_stuck() -> bool:
    """HTTP up but nothing running while prompts sit pending == dead XPU worker."""
    try:
        req = urllib.request.Request(f"{produce.COMFY_URL}/queue")
        with produce.OPENER.open(req, timeout=5) as resp:
            q = json.loads(resp.read().decode("utf-8"))
        return not q.get("queue_running") and bool(q.get("queue_pending"))
    except Exception:
        return False


class Taxonomy:
    """The five orthogonal layers. Pure data; no style names appear in code."""

    def __init__(self, path: Path):
        raw = load_yaml(path)
        self.l1 = raw.get("l1_mediums", {})
        self.l2 = raw.get("l2_styles", {})
        self.l3 = raw.get("l3_subjects", {})
        self.l4 = raw.get("l4_use_cases", {})
        self.l5 = raw.get("l5_attributes", {})
        self.defaults = raw.get("defaults", {})
        self.atlas = ZImageStyleAtlas()

    def validate(self) -> list[str]:
        """Structural gaps that would silently produce the wrong image, caught before GPU time."""
        problems = []
        for sid, st in self.l2.items():
            l1 = st.get("l1")
            if not l1:
                problems.append(f"{sid}: no l1 medium")
            elif l1 not in self.l1:
                problems.append(f"{sid}: l1 '{l1}' is not defined in l1_mediums")
            # The lead clause sets the medium and dominates the whole prompt, so a style
            # without its own medium_style inherits a generic L1 phrase and renders wrong.
            if not st.get("medium_style"):
                problems.append(f"{sid}: no medium_style (lead clause would fall back to L1)")
            base = st.get("base") or self.defaults.get("base")
            if base:
                try:
                    self.atlas.get_style(base)
                except Exception:
                    problems.append(f"{sid}: atlas recipe '{base}' does not exist")
            for key, layer in (("subjects", self.l3), ("use_cases", self.l4)):
                for ref in st.get(key, []) or []:
                    if ref not in layer:
                        problems.append(f"{sid}: {key} references unknown '{ref}'")
            for key, layer in (("subject", self.l3), ("use_case", self.l4)):
                ref = st.get(key)
                if ref and ref not in layer:
                    problems.append(f"{sid}: {key} references unknown '{ref}'")
            for dim, spec in (st.get("attributes") or {}).items():
                if dim not in DIMENSIONS:
                    problems.append(f"{sid}: attribute dimension '{dim}' is not a compiler dimension")
                    continue
                try:
                    self.attribute(spec)
                except Exception:
                    problems.append(f"{sid}: attribute '{dim}: {spec}' does not resolve")
        return problems

    def style(self, sid: str) -> dict:
        if sid not in self.l2:
            raise KeyError(f"L2 style '{sid}' not in taxonomy")
        return self.l2[sid]

    def medium(self, sid: str) -> dict:
        return self.l1.get(self.style(sid).get("l1", ""), {})

    def attribute(self, spec: str) -> str:
        """L5 reference 'lighting.hard_chiaroscuro' -> phrase. Unknown refs raise."""
        if "." not in spec:
            return spec
        dim, entry = spec.split(".", 1)
        return self.l5[dim][entry]["phrase"]

    def resolve(self, case: dict) -> dict:
        """Collapse the layers into the 7 compiler dimensions, leaving gaps as None."""
        st = self.style(case["style"])
        med = self.medium(case["style"])
        subj = self.l3.get(case["subject"], {})
        use = self.l4.get(case["use_case"], {})
        attrs = case.get("attributes", {}) or {}

        def chain(*candidates):
            for c in candidates:
                if c:
                    return c
            return None

        out = {
            "medium_style": chain(st.get("medium_style"), med.get("medium_style")),
            "subject": chain(subj.get("subject"), st.get("subject")),
            "scene": chain(st.get("scene"), use.get("scene"), subj.get("scene")),
            "composition": chain(use.get("composition"), st.get("composition"),
                                 subj.get("composition")),
            "lighting": chain(st.get("lighting"), med.get("lighting")),
            "color_texture": chain(st.get("color_texture"), med.get("color_texture")),
        }
        # Constraints are independent assertions (subject boundary, use-case typography,
        # medium hygiene), so they COMPOSE. Picking one would silently drop the others.
        # A medium constraint may be scoped to one subject kind: the photoreal skin anchor
        # ("fine pores") must not land in a landscape or a product render.
        med_constraints = med.get("constraints")
        wanted_kind = med.get("constraints_subject_kind")
        if wanted_kind and subj.get("kind") != wanted_kind:
            med_constraints = None
        med = {**med, "constraints": med_constraints}
        parts, seen = [], set()
        for src in (self.defaults, med, subj, use, st):
            text = (src.get("constraints") or "").strip().rstrip(" .")
            if text and text.lower() not in seen:
                seen.add(text.lower())
                parts.append(text)
        if parts:
            out["constraints"] = ", ".join(parts)
        # A people subject must name a garment in the lead clause; with none, photoreal
        # portrait prompts drift to topless figure studies (measured 2026-11-26).
        if subj.get("kind") == "people" and out.get("subject"):
            garment = wardrobe_for(case["style"], case["subject"], st.get("l1", ""))
            if garment:
                out["subject"] = f"{out['subject']}, wearing {garment}"
        for dim, spec in attrs.items():
            if dim in DIMENSIONS:
                out[dim] = self.attribute(spec)
        # An explicit prompt block on the case wins over everything above.
        for dim, text in (case.get("prompt") or {}).items():
            if dim in DIMENSIONS:
                out[dim] = text
        return {k: v for k, v in out.items() if v}

    def compile(self, case: dict) -> str:
        dims = self.resolve(case)
        base = case.get("base") or self.style(case["style"]).get("base")
        style = self.atlas.get_style(base) if base else self.atlas.get_style(
            self.defaults.get("base", "editorial_fashion"))
        quote = (case.get("text_quote")
                 or self.l4.get(case["use_case"], {}).get("text_quote")
                 or self.l3.get(case["subject"], {}).get("text_quote"))
        return ZImagePromptCompiler().compile(style=style, text_quote=quote, **dims)

    def size(self, case: dict) -> list[int]:
        use = self.l4.get(case["use_case"], {})
        subj = self.l3.get(case["subject"], {})
        sizes = self.defaults.get("sizes", {})
        if use.get("size"):
            return list(use["size"])
        kind = subj.get("kind", "square")
        return list(sizes.get(kind, sizes.get("square", [1024, 1024])))


def select_styles(tax: Taxonomy, sel: dict) -> list[str]:
    """Filter the taxonomy by data. 'all' is the default so niche styles are never dropped."""
    ids = list(tax.l2.keys())
    if sel.get("styles"):
        return [s for s in sel["styles"] if s in tax.l2]
    l1 = sel.get("l1")
    if l1 and l1 != "all":
        want = set(l1 if isinstance(l1, list) else [l1])
        ids = [s for s in ids if tax.l2[s].get("l1") in want]
    if sel.get("niche_only"):
        ids = [s for s in ids if tax.l2[s].get("niche")]
    if sel.get("exclude"):
        drop = set(sel["exclude"])
        ids = [s for s in ids if s not in drop]
    return ids


VARIATIONS = CFG / "style_taxonomy" / "variations.yaml"


def variation_set(phase: dict) -> dict | None:
    """The variation suite named by the phase, or None for a plain one-image phase."""
    if not phase.get("variations"):
        return None
    sets = load_yaml(VARIATIONS)["variation_sets"]
    name = phase.get("variation_set", "phase1_four")
    if name not in sets:
        raise KeyError(f"variation_set '{name}' not in {VARIATIONS}")
    return {"variations": sets[name], **{k: v for k, v in load_yaml(VARIATIONS).items()
                                         if k != "variation_sets"}}


def _register(sid: str, items: list) -> int:
    """Stable per-style pick, so neighbouring styles do not all share one framing."""
    return zlib.crc32(sid.encode("utf-8")) % len(items)


def wardrobe_for(style: str, subject: str, l1: str) -> str | None:
    """The garment a people prompt wears: style override, subject override, then L1 list."""
    tables = load_yaml(VARIATIONS)
    cands = ((tables.get("wardrobe_by_style") or {}).get(style)
             or (tables.get("wardrobe_by_subject") or {}).get(subject)
             or (tables.get("wardrobes") or {}).get(l1) or [])
    if isinstance(cands, str):
        cands = [cands]
    return cands[_register(style, cands)] if cands else None


def _scene_alternate(vset: dict, subject: str, idx: int) -> str | None:
    scenes = (vset.get("scene_alternates") or {}).get(subject) or []
    return scenes[idx] if len(scenes) > idx else (scenes[0] if scenes else None)


def apply_variation(tax: "Taxonomy", c: dict, vid: str, vset: dict) -> dict:
    """Rewrite at least one compiler dimension. A seed-only variant is not allowed."""
    spec = vset["variations"][vid]
    kind = spec["type"]
    st = tax.style(c["style"])
    base = tax.resolve(c)
    out = {**c, "prompt": dict(c.get("prompt") or {}), "variation": vid,
           "variation_type": kind, "variation_note": spec.get("note", "")}
    changes: dict = {}
    subject = c["subject"]
    l1 = st.get("l1")
    alts = ((vset.get("subject_alternates_by_l1") or {}).get(l1, {}).get(subject)
            or (vset.get("subject_alternates") or {}).get(subject) or [])

    if kind == "representative":
        pass

    elif kind in ("subject_transfer", "subject_transfer_2"):
        idx = 0 if kind == "subject_transfer" else 1
        alt = alts[idx] if len(alts) > idx else (alts[0] if alts else None)
        if alt and alt != "__context__":
            out["subject"] = alt
            changes["subject"] = {"from": subject, "to": alt}
        else:
            # The medium owns the subject (poster, UI screen): move the ground instead,
            # and say so rather than claiming a subject swap that did not happen.
            scene = _scene_alternate(vset, subject, 0)
            if scene:
                out["prompt"]["scene"] = scene
                out["variation_type"] = "subject_context_shift"
                changes["scene"] = {"from": base.get("scene"), "to": scene}

    elif kind in ("range_probe", "range_probe_2"):
        comps = ((vset.get("compositions_by_subject") or {}).get(subject)
                 or (vset.get("compositions_by_l1") or {}).get(l1)
                 or vset["compositions"])
        i = _register(c["style"], comps)
        if kind == "range_probe_2":
            i = (i + 1) % len(comps)
        comp = comps[i]
        out["prompt"]["composition"] = comp
        changes["composition"] = {"from": base.get("composition"), "to": comp}
        if l1 in set(vset.get("scene_shift_l1") or []):
            scene = _scene_alternate(vset, subject, 0 if kind == "range_probe" else 1)
            if scene:
                out["prompt"]["scene"] = scene
                changes["scene"] = {"from": base.get("scene"), "to": scene}

    elif kind == "intensity_probe":
        medium = base.get("medium_style") or st.get("medium_style") or c["style"]
        emph = " ".join(vset["intensity_template"].format(medium=medium).split())
        color = (base.get("color_texture") or "").rstrip(" .,")
        out["prompt"]["color_texture"] = f"{color}, {emph}" if color else emph
        changes["color_texture"] = {"from": base.get("color_texture"),
                                    "to": out["prompt"]["color_texture"]}

    out["variation_changes"] = changes
    return out


def expand(tax: Taxonomy, phase: dict) -> list[dict]:
    """Cross the selected styles with subjects / use cases / engines / seeds."""
    sel = phase.get("select", {})
    styles = select_styles(tax, sel)
    subjects = phase.get("subjects") or [tax.defaults.get("subject", "portrait")]
    uses = phase.get("use_cases") or [tax.defaults.get("use_case", "neutral")]
    engines = phase.get("engines") or [tax.defaults.get("engine", "z_image_turbo")]
    seeds = phase.get("seeds") or tax.defaults.get("seeds", {"A": 7101})
    per_style = int(phase.get("images_per_style", 1))

    cases = []
    vset = variation_set(phase)
    for sid in styles:
        st = tax.style(sid)
        # A style may declare its own subject set; otherwise use the phase's standard set.
        subj_pool = st.get("subjects") or subjects
        use_pool = st.get("use_cases") or uses
        engine_pool = st.get("engines") or engines
        if vset:
            base_case = {
                "style": sid, "subject": subj_pool[0],
                "use_case": st.get("use_case") or use_pool[0],
                "attributes": st.get("attributes", {}),
                "base": st.get("base"), "phase": phase["id"],
            }
            for vid in phase["variations"]:
                seed = seeds.get(vid, next(iter(seeds.values())))
                for engine in engine_pool:
                    cases.append(apply_variation(
                        tax, {**base_case, "engine": engine,
                              "seed_letter": vid, "seed": seed}, vid, vset))
            continue
        for i in range(per_style):
            subject = subj_pool[i % len(subj_pool)]
            use_case = st.get("use_case") or use_pool[i % len(use_pool)]
            for engine in engine_pool:
                for letter, seed in seeds.items():
                    cases.append({
                        "style": sid, "subject": subject, "use_case": use_case,
                        "engine": engine, "seed_letter": letter, "seed": seed,
                        "attributes": st.get("attributes", {}),
                        "base": st.get("base"), "phase": phase["id"],
                    })
    return cases


def case_id(c: dict) -> str:
    return f"{c['style']}__{c['subject']}__{c['use_case']}__{c['engine']}__s{c['seed_letter']}"


def engine_params(engine: dict) -> dict:
    return {k: engine.get(k) for k in
            ("default_steps", "cfg", "sampler", "scheduler", "workflow", "use_lora")}


def generate(engine_id: str, prompt: str, size: list[int], seed: int, prefix: str) -> Path:
    if engine_id == "z_image_turbo":
        return produce.produce_z_image_turbo(prompt, size[0], size[1], seed, prefix,
                                             timeout=IMG_TIMEOUT)
    if engine_id == "flux3_klein":
        return produce.produce_flux3_klein(prompt, size[0], size[1], seed, prefix)
    raise ValueError(f"engine '{engine_id}' has no local generator (mark it unsupported)")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--taxonomy", default="style_taxonomy/taxonomy.yaml")
    ap.add_argument("--plan", default="phase1", help="phase id in image_benchmark_plan.yaml")
    ap.add_argument("--run", default="p1")
    ap.add_argument("--styles", help="comma list overriding the phase selection")
    ap.add_argument("--limit", type=int, help="cap image count for this round (categories are never deleted)")
    ap.add_argument("--dry-run", action="store_true", help="compile prompts + manifest, never touch the GPU")
    args = ap.parse_args()

    tax = Taxonomy(CFG / args.taxonomy)
    problems = tax.validate()
    if problems:
        print(f"taxonomy validation: {len(problems)} problem(s)", flush=True)
        for p in problems:
            print(f"  - {p}", flush=True)
        if not args.dry_run:
            print("refusing to spend GPU time on an invalid taxonomy; fix the entries above "
                  "or re-run with --dry-run to inspect", flush=True)
            raise SystemExit(1)
    plan = load_yaml(CFG / "image_benchmark_plan.yaml")
    phase = next(p for p in plan["phases"] if p["id"] == args.plan)
    if args.styles:
        phase = {**phase, "select": {"styles": [s.strip() for s in args.styles.split(",")]}}
    cases = expand(tax, phase)
    if args.limit:
        cases = cases[:args.limit]

    engines_cfg = load_yaml(CFG / "pipelines.yaml")["image_engines"]
    run_dir = produce.OUTPUT_ROOT / "experiments" / "image_styles" / args.run
    run_dir.mkdir(parents=True, exist_ok=True)
    print(f"run dir: {run_dir}\n{len(cases)} images from {len({c['style'] for c in cases})} styles",
          flush=True)

    records = []
    consecutive = 0

    def flush():
        (run_dir / "manifest.json").write_text(
            json.dumps(records, ensure_ascii=False, indent=2), encoding="utf-8")

    for c in cases:
        cid = case_id(c)
        st = tax.style(c["style"])
        size = tax.size(c)
        prompt = tax.compile(c)
        rel = Path(c["engine"]) / st.get("l1", "unknown") / c["style"]
        dst = run_dir / rel / f"{cid}.png"
        dst.parent.mkdir(parents=True, exist_ok=True)
        (dst.parent / f"{cid}_prompt.txt").write_text(prompt, encoding="utf-8")

        rec = {
            "case_id": cid, "run": args.run, "phase": c["phase"],
            "l1": st.get("l1"), "l2": c["style"], "l2_zh": st.get("zh"),
            "l2_en": st.get("en"), "niche": bool(st.get("niche")),
            "l3": c["subject"], "l4": c["use_case"], "subject": c["subject"],
            "variation": c.get("variation"), "variation_type": c.get("variation_type"),
            "variation_note": c.get("variation_note"),
            "variation_changes": c.get("variation_changes") or {},
            "l5": c.get("attributes", {}),
            "source_ids": st.get("source_ids", []),
            "engine": c["engine"],
            "engine_name": engines_cfg.get(c["engine"], {}).get("name", c["engine"]),
            "params": {**engine_params(engines_cfg.get(c["engine"], {})),
                       "size": size, "seed": c["seed"]},
            "prompt": prompt, "path": None, "rel_path": None,
            "seconds": None, "error": None,
            "scores": {"technical": None, "artistic": None, "commercial": None},
            "reviewer": None, "notes": "", "failed_case": False, "favorite": False,
        }
        records.append(rec)

        if args.dry_run:
            filled = len(tax.resolve(c))
            rec["dimensions_from_layers"] = filled
            rec["dimensions_from_recipe"] = 7 - filled
            print(f"  {cid}  {len(prompt)} chars  {size}  recipe fills {7 - filled}/7", flush=True)
            continue
        if dst.exists():
            rec.update(path=str(dst), rel_path=dst.relative_to(run_dir).as_posix(), seconds=0)
            consecutive = 0
            print(f"  {cid} REUSED", flush=True)
            continue
        if not produce.check_comfy_live():
            rec["error"] = "SKIPPED: ComfyUI unreachable"
            flush()
            print(f"\nABORT: ComfyUI HTTP down. resume: --run {args.run}", flush=True)
            raise SystemExit(1)

        def gen(_d, p=prompt, s=size, sd=c["seed"], t=cid, e=c["engine"], out=dst):
            res = generate(e, p, s, sd, f"ib_{t}")
            shutil.copy(res, out)
            return out

        r = probe.run_arm(cid, gen, dst.parent)
        rec.update(path=r["path"], seconds=r["seconds"], error=r["error"])
        flush()  # an external kill must not lose completed records (rel_path was null)
        if r["ok"]:
            rec["rel_path"] = dst.relative_to(run_dir).as_posix()
            consecutive = 0
        else:
            consecutive += 1
            stuck = worker_stuck()
            if stuck or consecutive >= 2:
                flush()
                print(f"\nABORT: worker dead (stuck={stuck}, consecutive={consecutive}). "
                      f"restart ComfyUI then resume: --run {args.run}", flush=True)
                raise SystemExit(1)
        flush()

    flush()
    ok = sum(1 for r in records if r["path"])
    times = [r["seconds"] for r in records if r["seconds"]]
    summary = {"run": args.run, "phase": args.plan, "planned": len(records), "on_disk": ok,
               "mean_seconds": round(sum(times) / len(times), 1) if times else None,
               "dry_run": args.dry_run}
    (run_dir / "summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    print(f"\ndone: {ok}/{len(records)} on disk"
          + (f", mean {summary['mean_seconds']}s" if times else ""), flush=True)


if __name__ == "__main__":
    main()