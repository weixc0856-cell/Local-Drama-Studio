"""P4 audit: does the run on disk match the plan, the manifest, and the browser?

Checks, in the order a reviewer would ask them:
  1. planned vs actual      — every case the phase expands to has a manifest record
  2. images present         — record -> file exists, non-trivial size, decodable
  3. mapping correct        — l1/l2 tags match the path, size matches params, prompt
                              text file matches the record's prompt
  4. duplicates             — same bytes under two case ids, or two records carrying
                              an identical prompt (a seed-only variant is not a sample)
  5. manifest consistency   — every PNG in the run dir has a record, and vice versa
  6. browser                — data.json contains this run and every referenced path
                              resolves on disk

Read-only. Writes <run_dir>/audit.json and prints a verdict; exit 1 on any blocker.

  python scripts/audit_style_run.py --run phase1_zimage
  python scripts/audit_style_run.py --run smoke1 --plan smoke --styles a,b,c
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from collections import Counter, defaultdict
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "scripts"))

import yaml  # noqa: E402
from PIL import Image  # noqa: E402

from benchmark_image_styles import CFG, Taxonomy, case_id, expand  # noqa: E402
from produce import OUTPUT_ROOT  # noqa: E402

EXPERIMENTS = OUTPUT_ROOT / "experiments" / "image_styles"
BROWSER = EXPERIMENTS / "browser"

MIN_BYTES = 20_000  # a 1MP style image is ~0.5-2 MB; anything this small is a stub


def md5(path: Path) -> str:
    h = hashlib.md5()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--run", required=True)
    ap.add_argument("--plan", default="phase1")
    ap.add_argument("--taxonomy", default="style_taxonomy/taxonomy.yaml")
    ap.add_argument("--styles", default="",
                    help="audit a subset run: comma-separated style ids, as passed to "
                         "benchmark_image_styles.py --styles")
    ap.add_argument("--skip-browser", action="store_true")
    args = ap.parse_args()

    run_dir = EXPERIMENTS / args.run
    report: dict = {"run": args.run, "plan": args.plan, "blockers": [], "warnings": []}

    def block(msg: str) -> None:
        report["blockers"].append(msg)

    def warn(msg: str) -> None:
        report["warnings"].append(msg)

    manifest_path = run_dir / "manifest.json"
    if not manifest_path.exists():
        print(f"BLOCKER: no manifest at {manifest_path}")
        return 1
    records = json.loads(manifest_path.read_text(encoding="utf-8"))
    by_id = {r["case_id"]: r for r in records}
    report["manifest_records"] = len(records)

    # ---- 1. planned vs actual
    tax = Taxonomy(CFG / args.taxonomy)
    plan = yaml.safe_load((CFG / "image_benchmark_plan.yaml").read_text(encoding="utf-8"))
    phase = next(p for p in plan["phases"] if p["id"] == args.plan)
    cases = expand(tax, phase)
    if args.styles:
        want = {x.strip() for x in args.styles.split(",") if x.strip()}
        unknown = want - {c["style"] for c in cases}
        if unknown:
            warn(f"--styles names styles the phase does not expand to: {sorted(unknown)}")
        cases = [c for c in cases if c["style"] in want]
    planned = {case_id(c) for c in cases}
    missing_records = sorted(planned - set(by_id))
    extra_records = sorted(set(by_id) - planned)
    report["planned_cases"] = len(planned)
    report["missing_records"] = missing_records
    report["extra_records"] = extra_records
    if missing_records:
        block(f"{len(missing_records)} planned case(s) have no manifest record "
              f"(first: {missing_records[:3]})")
    if extra_records:
        warn(f"{len(extra_records)} manifest record(s) are not in the plan "
             f"(e.g. an old taxonomy revision): {extra_records[:3]}")

    # ---- 2/3. images, mapping
    missing_files, corrupt, wrong_map, wrong_size, wrong_prompt = [], [], [], [], []
    for cid, r in by_id.items():
        rel = r.get("rel_path")
        if not rel:
            missing_files.append(f"{cid}: no rel_path")
            continue
        p = run_dir / rel
        if not p.exists():
            missing_files.append(f"{cid}: {rel} missing")
            continue
        if p.stat().st_size < MIN_BYTES:
            corrupt.append(f"{cid}: {p.stat().st_size} bytes")
            continue
        try:
            with Image.open(p) as im:
                im.verify()
                size = list(im.size)
        except Exception as exc:  # noqa: BLE001 - report, do not crash the audit
            corrupt.append(f"{cid}: {exc}")
            continue
        st = tax.style(r["l2"])
        if st.get("l1") != r.get("l1"):
            wrong_map.append(f"{cid}: manifest l1={r.get('l1')} taxonomy={st.get('l1')}")
        parts = Path(rel).parts
        if len(parts) < 3 or parts[0] != r.get("engine") or parts[1] != r.get("l1") \
                or parts[2] != r["l2"]:
            wrong_map.append(f"{cid}: path {rel} disagrees with manifest tags")
        want = r.get("params", {}).get("size")
        if want and sorted(size) != sorted(want):
            wrong_size.append(f"{cid}: {size} on disk vs {want} planned")
        ptxt = p.parent / f"{cid}_prompt.txt"
        if not ptxt.exists():
            wrong_prompt.append(f"{cid}: prompt text file missing")
        elif ptxt.read_text(encoding="utf-8").strip() != (r.get("prompt") or "").strip():
            wrong_prompt.append(f"{cid}: prompt file differs from manifest")
        if r.get("error"):
            wrong_map.append(f"{cid}: record carries error={r['error']}")

    report["missing_files"] = missing_files
    report["corrupt_files"] = corrupt
    report["mapping_errors"] = wrong_map
    report["size_mismatch"] = wrong_size
    report["prompt_mismatch"] = wrong_prompt
    for name, items in (("missing image file(s)", missing_files),
                        ("corrupt/unreadable image(s)", corrupt),
                        ("mapping error(s)", wrong_map)):
        if items:
            block(f"{len(items)} {name}: {items[:3]}")

    # ---- 4. duplicates
    hashes: dict[str, list[str]] = defaultdict(list)
    for cid, r in by_id.items():
        p = run_dir / (r.get("rel_path") or "")
        if p.exists() and p.stat().st_size >= MIN_BYTES:
            hashes[md5(p)].append(cid)
    dupes = [v for v in hashes.values() if len(v) > 1]
    report["duplicate_groups"] = dupes
    if dupes:
        warn(f"{len(dupes)} byte-identical duplicate group(s): {dupes[:3]}")

    # ---- 4b. prompts must differ: a variant that only changed the seed is not a sample
    by_prompt: dict[str, list[str]] = defaultdict(list)
    for cid, r in by_id.items():
        text = (r.get("prompt") or "").strip()
        if text:
            by_prompt[text].append(cid)
    prompt_dupes = [v for v in by_prompt.values() if len(v) > 1]
    report["prompt_duplicate_groups"] = prompt_dupes
    if prompt_dupes:
        block(f"{len(prompt_dupes)} prompt-identical group(s) — variation must rewrite a "
              f"dimension, not just the seed: {prompt_dupes[:3]}")

    var_types = Counter(r.get("variation_type") for r in by_id.values() if r.get("variation"))
    report["variation_types"] = dict(var_types)
    per_style_variations: dict[str, set] = defaultdict(set)
    for r in by_id.values():
        if r.get("variation"):
            per_style_variations[r["l2"]].add(r["variation"])
    report["variations_per_style"] = {k: sorted(v) for k, v in per_style_variations.items()}
    thin = [s for s, v in per_style_variations.items()
            if len(v) < len({p for p in phase.get("variations") or []})]
    if phase.get("variations") and thin:
        warn(f"{len(thin)} style(s) have fewer than {len(phase['variations'])} variations "
             f"generated: {thin[:5]}")

    # ---- 5. every png has a record
    on_disk = {p.relative_to(run_dir).as_posix() for p in run_dir.rglob("*.png")}
    on_disk = {p for p in on_disk if not p.startswith("boards/")}  # boards are derived, never manifest rows
    recorded = {r.get("rel_path") for r in by_id.values() if r.get("rel_path")}
    orphans = sorted(on_disk - recorded)
    report["orphan_images"] = orphans
    if orphans:
        warn(f"{len(orphans)} image(s) on disk with no manifest record: {orphans[:3]}")

    # ---- 6. browser
    if not args.skip_browser:
        data_path = BROWSER / "data.json"
        if not data_path.exists():
            warn("browser data.json missing; run build_style_browser.py --all")
        else:
            data = json.loads(data_path.read_text(encoding="utf-8"))
            rows = [x for x in data.get("records", data if isinstance(data, list) else [])
                    if x.get("run") == args.run]
            report["browser_entries"] = len(rows)
            broken = []
            for x in rows:
                path = x.get("path") or ""
                if path and not (BROWSER / path).resolve().exists():
                    broken.append(path)
            report["browser_broken_paths"] = len(broken)
            if not rows:
                warn(f"browser data.json has no entries for run {args.run}")
            if broken:
                warn(f"{len(broken)} browser entries point at missing files")

    # ---- summary
    dist = Counter(r.get("l1") for r in by_id.values())
    report["by_l1"] = dict(sorted(dist.items(), key=lambda kv: -kv[1]))
    report["failed_records"] = sum(1 for r in by_id.values() if r.get("error"))
    (run_dir / "audit.json").write_text(json.dumps(report, ensure_ascii=False, indent=2),
                                        encoding="utf-8")

    print(f"run {args.run}: {len(by_id)} records / {len(planned)} planned")
    print(f"  images ok: {len(by_id) - len(missing_files) - len(corrupt)}")
    print(f"  blockers: {len(report['blockers'])}   warnings: {len(report['warnings'])}")
    for b in report["blockers"]:
        print("  BLOCK " + b)
    for w in report["warnings"]:
        print("  warn   " + w)
    print(f"  report: {run_dir / 'audit.json'}")
    return 1 if report["blockers"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
