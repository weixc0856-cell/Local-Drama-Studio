# Image Style Benchmark — taxonomy, runner, browser

Status: **Phase 1 complete — 920/920 images over 230 styles, audit clean (2026-11-26).**
Delivery report: `docs/IMAGE_STYLE_BENCHMARK_PHASE1_DELIVERY.md`.
Last measured 2026-11-26.

This is the infrastructure for "every category, every style" image exploration on
Z-Image Turbo. The point is not a report — it is a browsable body of evidence: every
style rendered under the same controls, traceable to its source, scorable by hand.

## Architecture — five layers, resolved per dimension

```
L1 medium  ->  L2 style  ->  L3 subject / L4 use case  ->  L5 attribute phrases
```

`scripts/benchmark_image_styles.py` holds **no style names**. Each dimension resolves
by fallback: `L2 style -> L1 medium -> L3/L4 -> atlas recipe -> omit`. Unspecified
dimensions are passed as `None`, so an atlas recipe actually reaches the prompt. (The
older `benchmark_visual_style_range.py` passed all seven dimensions, which made its
`base` field inert — verified 2026-11-23. It is left untouched because queue stages
still invoke it.)

Five rules are encoded, each from a measured failure:

- **One primary medium per prompt.** The lead clause (`A <medium_style> of <subject>…`)
  sets the medium and dominates. Every L2 style must carry its own `medium_style`;
  `validate()` blocks GPU time when one is missing.
- **Constraints compose, never replace.** Subject boundary (adults, no explicit
  content), use-case typography and medium hygiene are independent assertions.
- **Medium constraints can be subject-scoped.** `constraints_subject_kind: people`
  keeps the photoreal skin anchor out of landscapes and product renders.
- **A people subject names a garment in the lead clause.** With no clothing named, photoreal
  portrait prompts drift into topless figure studies (measured 2026-11-26: 320 of 332 people
  images). A garment in the tail constraints was too weak — `ambient_portrait` and
  `candid_portrait` still came out bare — so `resolve()` appends a wardrobe to the subject
  phrase, picked stably per style from `variations.yaml` (`wardrobes` by L1,
  `wardrobe_by_style`, `wardrobe_by_subject`). Two guards enforce it:
  `test_every_people_prompt_says_what_the_figure_wears` (lead must contain ", wearing …") and
  `test_every_people_medium_can_dress_its_subject` (no people style in an L1 without a list).
- **The medium is a noun phrase and the article follows sound.** The compiler writes
  `A <medium_style> of <subject>`, so a tail in the medium lands on the subject:
  "shot on a full-frame camera of a woman". Tails belong in `color_texture`, which
  renders as its own sentence. The article is chosen by sound, not spelling
  (`An HDR tone-mapped look`, `A Swiss poster`). `test_every_lead_is_a_clean_noun_phrase`
  sweeps all 230 phase-1 prompts for both defects.

## Files

| Path | Role |
|---|---|
| `config/style_taxonomy/taxonomy.yaml` | canonical data: L1–L5, generated body + hand-authored seeds |
| `config/style_taxonomy/authored_styles.yaml` | hand-authored additions (L2 styles, L3 subjects); merged last, beats research |
| `config/style_taxonomy/research_global_styles.yaml` | research draft, world art/photo/print |
| `config/style_taxonomy/research_cn_platform.yaml` | research draft, Chinese circle + platform conventions |
| `config/style_taxonomy/research_official.yaml` | model capability matrix (docs deliverable; taxonomy does not read it) |
| `config/image_benchmark_plan.yaml` | phases: selection only, never a style list |
| `scripts/merge_style_research.py` | research -> taxonomy; hand-authored entries always win; `MEDIUM_OVERRIDES` / `STYLE_OVERRIDES` hold human corrections that must survive a re-merge |
| `scripts/benchmark_image_styles.py` | compile + generate + manifest |
| `scripts/build_style_browser.py` | local HTML browser over every run |
| `tests/test_benchmark_image_styles.py` | 17 guards, incl. the inert-base defect, lead-clause grammar and poster formats |

## Adding a style — data only

1. Append an entry to a `research_*.yaml` draft (or directly to `l2_styles`).
2. `python scripts/merge_style_research.py` (generated entries are rebuilt each run;
   hand-authored ones are never overwritten).
3. `python scripts/benchmark_image_styles.py --plan phase1 --dry-run` — compiles every
   prompt and refuses to spend GPU time on an invalid taxonomy.

No Python change is required; `test_adding_a_style_needs_data_only` proves it.

## Running

```powershell
# compile only (no GPU)
.venv\Scripts\python.exe scripts\benchmark_image_styles.py --plan phase1 --run dryrun --dry-run

# real runs: background only (token guard denies foreground produce/benchmark)
.venv\Scripts\python.exe scripts\benchmark_image_styles.py --plan phase1 --run p1
```

Phases in `image_benchmark_plan.yaml`: `smoke` (the chain proof — one image per style,
usually run over seven styles), `phase1` (**four variations per style**, every L1, niche
included → 920 images), `phase1_flux`, `phase2` (subject set A–E, two seeds),
`phase2_platform`, `phase3_typography`. Cost is controlled with `--limit` /
`images_per_style` / seeds — **never by deleting categories**.

### Phase 1 sampling — four variations per style

`config/style_taxonomy/variations.yaml` says what changes between a style's four images:

| Letter | Type | What it rewrites |
|---|---|---|
| A | `representative` | nothing — the style as authored |
| B | `subject_transfer` | the L3 subject, via `subject_alternates` (keyed by base subject, so the swap stays inside the style's world) and `subject_alternates_by_l1` (a gongbi gets a botanical specimen, not a modern interior) |
| C | `range_probe` | the composition register — camera framings for staged media, layout registers for graphic/print, motif-field registers for patterns; plus a scene shift for photographed L1s |
| D | `intensity_probe` | `color_texture`, with the style's own signature markers pushed to full strength |

Two more registers exist for the post-review deepening pass (E second subject,
F second framing) but are not part of Phase 1. **A variant may never differ by seed
alone**: every B/C/D rewrites a dimension, `variation_changes` records the before/after,
and `test_phase1_draws_four_distinct_variants` asserts four distinct prompts per style.
Formats where the medium owns the subject (posters, UI screens) shift the ground instead
and are recorded honestly as `subject_context_shift`.

Every image writes `manifest.json` beside it: case id, L1–L5 tags, `variation` +
`variation_type` + `variation_changes`, engine + params, complete prompt, seed, seconds,
score slots. Scores are human-entered; a model first pass is tagged
`reviewer=claude-visual-review` and is never presented as confirmed.

## Measured state 2026-11-26 (Phase 1 complete)

- `phase1_zimage`: **920/920**, 230 styles × 4 variations (A/B/C/D), 0 failed records,
  920 distinct prompts, audit **0 blockers / 0 warnings**.
- Cost: mean **237 s** per image (median 237, 114–322 s), 60.7 GPU hours wall-clock,
  1.2 GB, mean 1.28 MB. Plan for 4 minutes per image, not 200 s.
- Boards: `phase1_zimage/boards/styles/<style>.png` (230, four variations side by side) and
  `phase1_zimage/boards/overview_<l1>.png` (16, one tile per style). Built by
  `scripts/build_style_boards.py` (reusable for any run; derived, never manifest rows).
- Browser index: 1469 images across 15 runs.
- Known defect carried by this batch: the 332 people images were generated **before** the
  wardrobe anchor existed and were not regenerated (user decision, 2026-11-26). New runs
  compile with the anchor.

## Browsing

```powershell
.venv\Scripts\python.exe scripts\build_style_browser.py --all --serve --port 8765
# http://127.0.0.1:8765/image_styles/browser/index.html
```

Filter by L1 / L2 / engine / run / score, search, favourite, mark failures, score 3×5
per image, compare up to four side by side, jump to the same style. Marks live in
`localStorage` (`stylelab.marks.v1`) and export/import; `--apply-marks` writes them
back into the manifests.

`tests/browser_selftest.html` drives the real page from an iframe and asserts all of
the above. Verified 2026-11-23: **24/24 PASS** (headless Chrome, fresh profile, marks
cleared before the app boots).

## Measured state 2026-11-23 (after the P0 gap fill)

- **230 L2 styles**, 14 L1 mediums, 15 L3 subjects, 20 L4 use cases, 91 niche.
- Per L1: photoreal 61, traditional_media 33, photo_alt_process 32, 2d_digital 19,
  graphic_design 19, east_ink 9, aesthetic_bundle 8, craft_object 8, printmaking 8,
  3d_photoreal 8, 3d_stylized 7, experimental_gen 7, pixel_voxel 6, mixed_2_5d 5.
  **Every L1 now carries at least one style** — the four empty families (pixels/voxel,
  experimental, crossed 2.5D, aesthetic bundles) are filled.
- Compile check: 920/920 Phase-1 prompts compile (230 styles × 4 variations),
  no validation problems, no two variants of a style sharing a prompt or a seed.
- Subject routing keeps the frame legible: 79 portraits, 65 landscape/architecture,
  38 product, 17 pattern panels, 9 posters, 8 mechanical assemblies, 4 interiors,
  3 pairs, 2 interface screens, and one each of wildlife / botanical / underwater /
  athlete / scientific specimen.
- P0 corrections (see the delivery report): `atsunuri_impasto` and `han_atsunuri`
  reclassified 2d_digital (they are digital thick-paint illustration, not traditional
  media); 11 styles re-routed off the default half-body portrait (wildlife, sports,
  underwater, interiors, schlieren, flat-lay, noir); three research entries are flagged
  in their `note` as near-duplicates of hand-authored seeds and **kept** for A/B review
  rather than deleted.

## Honest gaps

- `research_official.yaml` is written (2026-11-23): eight models with evidence levels
  `official_doc / official_case / community_work / measured_local`, plus a coverage
  hypothesis that routes future tests only. Every vendor benchmark number in it is
  vendor-reported; only Z-Image Turbo has local measurements.
- The global research draft still ends at `# __APPEND__` (photoreal, alt-process and
  traditional media only). The four previously empty L1 families are now populated by
  hand-authored entries in `authored_styles.yaml`, not by research — that provenance
  difference is deliberate and visible in each entry's `authored: true` marker.
- Research provenance is uneven by design: `curated` marks general-knowledge entries
  and is an honest gap marker, not a citation.
- Model-added scores are a first pass, never user sign-off.
