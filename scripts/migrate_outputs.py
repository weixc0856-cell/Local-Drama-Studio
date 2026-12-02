r"""Move generated artifacts out of the repository into DRAMA_OUTPUT_ROOT.

Repo keeps code, config, docs, tests and small text manifests. This script
relocates the artifacts that were historically written inside the checkout:

    projects/                     -> <output>/projects/
    experiments/                  -> <output>/experiments/
    logs/                         -> <output>/logs/
    literary_intelligence/runs/   -> <output>/literary_intelligence/runs/
    assets/{keyframes,vertical,visual_style}/ -> <output>/assets/...
    config/style_packs/*/*/reference_board/candidates/ -> <output>/style_boards/*/*/
    debug.log                     -> <output>/logs/debug.log

Tracked manifests, licenses, workflows and configuration stay in the repo.
Use --scope history or --scope assets for a checked, file-by-file migration.

Usage:  .venv\Scripts\python.exe scripts\migrate_outputs.py [--apply]
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import stat
import subprocess
from pathlib import Path

from drama_studio.paths import is_shared_asset, output_root, repo_root

MOVE_TREES = (
    ("projects", "projects"),
    ("experiments", "experiments"),
    ("logs", "logs"),
    ("literary_intelligence/runs", "literary_intelligence/runs"),
    ("assets/keyframes", "assets/keyframes"),
    ("assets/vertical", "assets/vertical"),
    ("assets/visual_style", "assets/visual_style"),
)

MOVE_FILES = (("debug.log", "logs/debug.log"),)

HISTORY = (
    ("runtime/ComfyUI/output", "comfyui/output"),
    ("runtime/ComfyUI/input", "comfyui/input"),
    ("src/studio_data", ""),
    ("build/tasks", "tasks"),
    ("build", "build"),
    ("logs/comfyui.pid", "logs/legacy/comfyui.pid"),
    ("logs/locks", "logs/legacy/locks"),
    ("logs", "logs"),
    ("debug.log", "logs/debug.log"),
)


def safe_path(root: Path, path: Path) -> None:
    """Reject links (including Windows junctions) in every path component."""
    relative = path.relative_to(root)
    current = root
    for part in relative.parts:
        current /= part
        try:
            info = current.lstat()
        except FileNotFoundError:
            break
        if stat.S_ISLNK(info.st_mode) or (
            getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
        ):
            raise ValueError(f"Refusing linked path: {current}")
    if not path.resolve().is_relative_to(root):
        raise ValueError(f"Path escapes migration root: {path}")


def files(root: Path, path: Path):
    safe_path(root, path)
    if path.is_file():
        yield path
    elif path.is_dir():
        for child in sorted(path.iterdir()):
            yield from files(root, child)


def digest(path: Path) -> str:
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def scoped_plan(scope: str, repo: Path, out: Path) -> list[dict]:
    tracked = subprocess.check_output(["git", "ls-files", "-z"], cwd=repo)
    tracked_paths = {name.casefold() for name in tracked.decode("utf-8").split("\0")}
    mappings = HISTORY if scope == "history" else (("assets/audio", "assets/audio"), ("assets/fonts", "assets/fonts"))
    entries = []
    sources = set()
    destinations = {}
    for source_dir, target_dir in mappings:
        base = repo / source_dir
        for source in files(repo, base):
            relative = source.relative_to(repo).as_posix()
            if relative in sources or (scope == "assets" and not is_shared_asset(relative)):
                continue
            if relative.casefold() in tracked_paths:
                raise ValueError(f"Refusing to move tracked file: {relative}")
            sources.add(relative)
            wanted = target = out / target_dir / source.relative_to(base)
            sha = digest(source)
            safe_path(out, target)
            key = os.path.normcase(str(target))
            occupied = destinations.get(key)
            if target.exists():
                if not target.is_file():
                    raise ValueError(f"Destination is not a regular file: {target}")
                occupied = digest(target)
            if occupied is not None:
                if scope == "assets" and occupied == sha:
                    pass
                else:
                    target = out / "archive" / "migration-conflicts" / sha / relative
                    safe_path(out, target)
            if target.exists() and (not target.is_file() or digest(target) != sha):
                raise ValueError(f"Destination bytes differ: {target}")
            destinations[os.path.normcase(str(target))] = sha
            entries.append({"source": relative, "destination": target.relative_to(out).as_posix(),
                            "wanted": wanted.relative_to(out).as_posix(), "bytes": source.stat().st_size,
                            "sha256": sha, "existing_sha256": occupied})
    return entries


def apply_scoped(entries: list[dict], repo: Path, out: Path, receipt: Path) -> None:
    safe_path(out, receipt)
    if os.stat(repo).st_dev != os.stat(out).st_dev:
        raise ValueError("Verified migration requires source and destination on the same volume")
    receipt.parent.mkdir(parents=True, exist_ok=True)
    with receipt.open("x", encoding="utf-8") as journal:
        for entry in entries:
            source, target = repo / entry["source"], out / entry["destination"]
            safe_path(repo, source)
            safe_path(out, target)
            sha = entry["sha256"]
            if digest(source) != sha:
                raise ValueError(f"Source changed after planning: {source}")
            journal.write(json.dumps({**entry, "status": "prepared"}, ensure_ascii=False) + "\n")
            journal.flush()
            target.parent.mkdir(parents=True, exist_ok=True)
            if target.exists():
                if digest(target) != sha:
                    raise ValueError(f"Destination changed after planning: {target}")
                source.unlink()
            else:
                # Hard-link creation refuses any existing destination on all platforms.
                os.link(source, target)
                if digest(target) != sha:
                    raise ValueError(f"Copy verification failed: {target}")
                source.unlink()
            if source.exists() or digest(target) != sha:
                raise ValueError(f"Migration verification failed: {target}")
            journal.write(json.dumps({**entry, "status": "verified"}, ensure_ascii=False) + "\n")
            journal.flush()


def plan() -> list[tuple[Path, Path]]:
    repo, out = repo_root(), output_root()
    pairs: list[tuple[Path, Path]] = []
    for src_rel, dst_rel in MOVE_TREES:
        src = repo / src_rel
        if src.is_dir():
            for child in sorted(src.iterdir()):
                pairs.append((child, out / dst_rel / child.name))
    for src_rel, dst_rel in MOVE_FILES:
        src = repo / src_rel
        if src.is_file():
            pairs.append((src, out / dst_rel))
    for board in sorted((repo / "config" / "style_packs").glob("*/*/reference_board/candidates")):
        group = board.parents[2].name
        name = board.parents[1].name
        pairs.append((board, out / "style_boards" / group / name / "candidates"))
    return pairs


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--apply", action="store_true", help="actually move (default: dry run)")
    parser.add_argument("--scope", choices=("history", "assets"))
    parser.add_argument("--receipt", type=Path, help="new external JSONL receipt for a scoped move")
    args = parser.parse_args()
    if args.scope:
        if args.apply != (args.receipt is not None):
            parser.error("scoped --apply requires --receipt, which is forbidden in dry run")
        repo, out = repo_root().resolve(), output_root()
        entries = scoped_plan(args.scope, repo, out)
        for entry in entries:
            existing = entry["existing_sha256"]
            if existing:
                label = "same bytes" if existing == entry["sha256"] else "different bytes"
                print(f"CONFLICT ({label}): {entry['source']} -> {entry['destination']}")
        if args.apply:
            receipt = out / args.receipt
            apply_scoped(entries, repo, out, receipt)
        total = sum(entry["bytes"] for entry in entries)
        print(f"{args.scope}: {len(entries)} files, {total:,} bytes, "
              f"{'SHA-256 verified at destination' if args.apply else 'dry run; no filesystem writes'}")
        return
    pairs = plan()
    total = 0
    for src, dst in pairs:
        if not src.exists():
            continue  # already moved by an earlier run
        if dst.exists() or dst.is_symlink():
            print(f"CONFLICT: {src} -> {dst} (destination already exists; skipped)")
            continue
        size = sum(p.stat().st_size for p in src.rglob("*") if p.is_file()) if src.is_dir() else src.stat().st_size
        total += size
        print(f"{'MOVE' if args.apply else 'would move'} {src} -> {dst}  ({size / 1e6:.1f} MB)")
        if args.apply:
            dst.parent.mkdir(parents=True, exist_ok=True)
            try:
                shutil.move(str(src), str(dst))
            except PermissionError as exc:
                print(f"  skipped (locked by another process): {src} ({exc})")
    print(f"{len(pairs)} entries, {total / 1e9:.2f} GB")
    if not args.apply:
        print("dry run; pass --apply to move")


if __name__ == "__main__":
    main()
