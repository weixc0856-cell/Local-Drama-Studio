"""Build and query a local index of delivered media, experiments and reference assets."""

import argparse
import json
import re
import sqlite3
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from drama_studio.paths import output_root


MEDIA = {
    ".png": "image", ".jpg": "image", ".jpeg": "image", ".webp": "image",
    ".gif": "image", ".tif": "image", ".tiff": "image", ".avif": "image",
    ".mp4": "video", ".mov": "video", ".webm": "video", ".mkv": "video",
    ".wav": "audio", ".mp3": "audio", ".flac": "audio", ".ogg": "audio",
    ".m4a": "audio", ".aac": "audio", ".svg": "svg", ".pdf": "document",
}

SCHEMA = """
CREATE TABLE IF NOT EXISTS runs (
    path TEXT PRIMARY KEY,
    area TEXT NOT NULL,
    day TEXT,
    topic TEXT NOT NULL,
    media TEXT,
    series TEXT,
    readme TEXT
);
CREATE TABLE IF NOT EXISTS artifacts (
    path TEXT PRIMARY KEY,
    run_path TEXT NOT NULL REFERENCES runs(path),
    kind TEXT NOT NULL,
    bytes INTEGER NOT NULL,
    text TEXT,
    label TEXT
);
CREATE TABLE IF NOT EXISTS links (
    artifact_path TEXT NOT NULL REFERENCES artifacts(path),
    related_path TEXT NOT NULL REFERENCES artifacts(path),
    role TEXT NOT NULL,
    PRIMARY KEY (artifact_path, related_path, role)
);
CREATE INDEX IF NOT EXISTS runs_area_day ON runs(area, day);
CREATE INDEX IF NOT EXISTS artifacts_run_kind ON artifacts(run_path, kind);
"""


def directories(path: Path):
    return sorted(entry for entry in path.iterdir() if entry.is_dir() and not entry.is_symlink())


def runs(root: Path):
    for folder in directories(root / "experiments"):
        yield folder, "experiment", None, None
    for medium in directories(root / "deliver"):
        for entry in directories(medium):
            if re.match(r"^\d{8}-", entry.name):
                yield entry, "delivery", medium.name, None
            else:
                for issue in directories(entry):
                    yield issue, "delivery", medium.name, entry.name
    if (root / "assets").is_dir():
        for folder in directories(root / "assets"):
            if folder.name not in {"audio", "fonts"}:
                yield folder, "reference", None, None


def artifact_kind(path: Path, within_run: Path) -> str | None:
    suffix = path.suffix.lower()
    if suffix in MEDIA:
        return MEDIA[suffix]
    if suffix == ".txt" and ("prompts" in within_run.parts or path.stem.endswith("_prompt")):
        return "prompt"
    if suffix in {".json", ".yaml", ".yml"} and (
        "workflows" in within_run.parts or path.stem.endswith("_workflow")
    ):
        return "workflow"
    return {
        ".md": "note", ".txt": "note", ".json": "record", ".yaml": "config",
        ".yml": "config", ".py": "script", ".ps1": "script", ".csv": "record",
    }.get(suffix)


def relative(root: Path, path: Path) -> str:
    return path.relative_to(root).as_posix()


def labels_for_run(folder: Path) -> dict[Path, str]:
    labels = {}
    named = folder / "records" / "named-tasks.json"
    if named.is_file():
        for item in manifest_rows(named):
            if item.get("image") and item.get("name"):
                labels[folder / item["image"]] = item["name"]
    for manifest in (folder / "records" / "series-manifest.json", folder / "manifest.json"):
        for item in manifest_rows(manifest):
            if not item.get("title_cn"):
                continue
            for key in ("portrait", "cover", "card"):
                if isinstance(item.get(key), str):
                    labels[folder / item[key]] = item["title_cn"]
    return labels


def manifest_rows(path: Path) -> list[dict]:
    try:
        rows = json.loads(path.read_text(encoding="utf-8-sig"))
    except (FileNotFoundError, UnicodeError, json.JSONDecodeError):
        return []
    return [row for row in rows if isinstance(row, dict)] if isinstance(rows, list) else []


def index_run(db: sqlite3.Connection, root: Path, folder: Path, area: str,
              medium: str | None, series: str | None) -> None:
    run_path = relative(root, folder)
    stamp, separator, topic = folder.name.partition("-")
    day = stamp if separator and re.fullmatch(r"\d{8}", stamp) else None
    readme = folder / "README.md"
    db.execute(
        "INSERT INTO runs VALUES (?, ?, ?, ?, ?, ?, ?)",
        (run_path, area, day, topic if day else folder.name, medium, series,
         relative(root, readme) if readme.is_file() else None),
    )
    media_files: list[tuple[str, Path]] = []
    related: dict[str, list[tuple[str, str, Path]]] = {}
    labels = labels_for_run(folder)
    for path in sorted(folder.rglob("*")):
        if path.is_symlink() or not path.is_file() or not path.resolve().is_relative_to(folder.resolve()):
            continue
        if path.name == "INDEX.md" or path.name.endswith(".part"):
            continue
        within_run = path.relative_to(folder)
        kind = artifact_kind(path, within_run)
        if kind is None:
            continue
        key = relative(root, path)
        text = None
        trial_record = kind == "record" and folder.name[9:].startswith("pipeline-trials-") and "records" in within_run.parts
        if kind in {"prompt", "note", "workflow"} or trial_record:
            with path.open(encoding="utf-8-sig", errors="replace") as handle:
                text = handle.read(24000) if kind == "workflow" or trial_record else handle.read()
        db.execute("INSERT INTO artifacts VALUES (?, ?, ?, ?, ?, ?)",
                   (key, run_path, kind, path.stat().st_size, text, labels.get(path)))
        if kind in MEDIA.values():
            media_files.append((key, within_run))
        if kind in {"prompt", "workflow"} or trial_record:
            stem = path.stem.removesuffix("_prompt").removesuffix("_workflow")
            related.setdefault(stem, []).append((key, kind, within_run))
    for key, path in media_files:
        matches = related.get(path.stem, [])
        for role in ("prompt", "workflow", "record"):
            candidates = [(target, candidate) for target, kind, candidate in matches if kind == role]
            local = [target for target, candidate in candidates if candidate.parent == path.parent]
            corresponding = [target for target, candidate in candidates
                             if len(path.parts) > 2 and path.parts[1:-1] == candidate.parts[1:-1]]
            choices = local or corresponding or [target for target, _ in candidates]
            if len(choices) == 1:
                db.execute("INSERT INTO links VALUES (?, ?, ?)", (key, choices[0], role))


def rebuild(db: sqlite3.Connection, root: Path) -> dict[str, int]:
    db.executescript(SCHEMA)
    with db:
        if not any(row[1] == "label" for row in db.execute("PRAGMA table_info(artifacts)")):
            db.execute("ALTER TABLE artifacts ADD COLUMN label TEXT")
        for table in ("links", "artifacts", "runs"):
            db.execute(f"DELETE FROM {table}")
        for folder, area, medium, series in runs(root):
            index_run(db, root, folder, area, medium, series)
    return {table: db.execute(f"SELECT count(*) FROM {table}").fetchone()[0]
            for table in ("runs", "artifacts", "links")}


def search(db: sqlite3.Connection, query: str, kind: str | None, area: str | None,
           day: str | None, limit: int) -> list[dict]:
    needle = query.lower()
    db.row_factory = sqlite3.Row
    rows = db.execute(
        """SELECT a.path, a.kind, a.label, r.path AS run, r.area, r.day, r.series
           FROM artifacts AS a JOIN runs AS r ON r.path = a.run_path
           WHERE (? IS NULL OR a.kind = ?)
             AND (? IS NULL OR r.area = ?)
             AND (? IS NULL OR r.day = ?)
             AND (instr(lower(a.path), ?) OR instr(lower(coalesce(a.text, '')), ?)
                  OR instr(lower(coalesce(a.label, '')), ?))
           ORDER BY r.day DESC, a.path LIMIT ?""",
        (kind, kind, area, area, day, day, needle, needle, needle, limit),
    ).fetchall()
    results = []
    for row in rows:
        result = dict(row)
        result["related"] = [dict(link) for link in db.execute(
            """SELECT role, related_path AS path FROM links WHERE artifact_path = ?
               UNION ALL
               SELECT a.kind AS role, a.path FROM links AS l
               JOIN artifacts AS a ON a.path = l.artifact_path WHERE l.related_path = ?
               ORDER BY role, path""",
            (row["path"], row["path"]),
        )]
        results.append(result)
    return results


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("rebuild", help="Refresh the SQLite catalog from local files")
    query = commands.add_parser("search", help="Search paths, prompt text and notes")
    query.add_argument("query")
    query.add_argument("--kind")
    query.add_argument("--area", choices=("delivery", "experiment", "reference"))
    query.add_argument("--day", help="Filter to a batch date in YYYYMMDD format")
    query.add_argument("--limit", type=int, default=20)
    args = parser.parse_args()
    root = output_root()
    database = root / "catalog" / "studio.sqlite3"
    if args.command == "rebuild":
        database.parent.mkdir(parents=True, exist_ok=True)
        uri = database.as_uri() + "?mode=rwc"
    else:
        uri = database.as_uri() + "?mode=ro"
    with sqlite3.connect(uri, uri=True) as db:
        db.execute("PRAGMA foreign_keys = ON")
        result = (
            rebuild(db, root) if args.command == "rebuild"
            else search(db, args.query, args.kind, args.area, args.day, args.limit)
        )
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
