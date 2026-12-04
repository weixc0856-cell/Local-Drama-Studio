"""Read-only access to the studio's output catalog."""

import sqlite3
from contextlib import closing
from contextlib import contextmanager
from pathlib import PurePosixPath
from typing import Literal

from fastapi import APIRouter, HTTPException, Query
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from drama_studio.infrastructure import media
from drama_studio.paths import output_root

router = APIRouter(prefix="/api/catalog")
MEDIA = "('image', 'video', 'audio', 'svg', 'document')"


class ListeningReview(BaseModel):
    verdict: Literal["accepted", "needs_work"]
    note: str = Field(default="", max_length=2000)


def listening_review(path: str, review: ListeningReview | None = None):
    with catalog_db() as db:
        found = db.execute("SELECT 1 FROM artifacts WHERE path = ? AND kind = 'audio' AND bytes > 0",
                           (path,)).fetchone()
    if not found:
        raise HTTPException(404, "找不到音频条目")
    with closing(sqlite3.connect(output_root() / "catalog" / "listening-reviews.sqlite3")) as db, db:
        db.row_factory = sqlite3.Row
        db.execute("""CREATE TABLE IF NOT EXISTS reviews (
            path TEXT PRIMARY KEY, verdict TEXT NOT NULL, note TEXT NOT NULL, reviewed_at TEXT NOT NULL
        )""")
        if review:
            db.execute("""INSERT INTO reviews VALUES (?, ?, ?, CURRENT_TIMESTAMP)
                ON CONFLICT(path) DO UPDATE SET verdict=excluded.verdict, note=excluded.note,
                reviewed_at=excluded.reviewed_at""", (path, review.verdict, review.note))
        return db.execute("SELECT verdict, note, reviewed_at FROM reviews WHERE path = ?", (path,)).fetchone()


@router.get("/listening-review")
def get_listening_review(path: str):
    return {"review": listening_review(path)}


@router.put("/listening-review")
def put_listening_review(path: str, review: ListeningReview):
    return {"review": listening_review(path, review)}


@contextmanager
def catalog_db():
    path = output_root().resolve() / "catalog" / "studio.sqlite3"
    if not path.is_file():
        raise HTTPException(503, "目录库尚未建立")
    db = sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)
    db.row_factory = sqlite3.Row
    try:
        yield db
    finally:
        db.close()


@router.get("/runs")
def list_runs(area: str = "", q: str = Query("", max_length=160)):
    with catalog_db() as db:
        if q.strip():
            rows = db.execute(f"""
                SELECT a.path, a.kind, a.label, r.day, r.area, r.topic, r.path AS run_path
                FROM artifacts a JOIN runs r ON r.path = a.run_path
                WHERE (? = '' OR r.area = ?) AND
                  (instr(lower(a.path), lower(?)) OR instr(lower(a.label), lower(?))
                   OR instr(lower(a.text), lower(?)) OR r.day = ?
                   OR EXISTS (SELECT 1 FROM links l JOIN artifacts p ON p.path = l.related_path
                              WHERE l.artifact_path = a.path AND l.role = 'prompt'
                                AND instr(lower(p.text), lower(?))))
                  AND (a.kind IN {MEDIA} OR a.kind = 'note') AND a.bytes > 0
                ORDER BY r.day DESC, a.kind <> 'image', a.path LIMIT 121
            """, (area, area, q.strip(), q.strip(), q.strip(),
                  q.strip().replace("-", "").replace(".", ""), q.strip())).fetchall()
            return {"results": rows[:120], "truncated": len(rows) > 120}
        return {"runs": db.execute("""
            SELECT r.path, r.area, r.day, r.topic, r.series, r.media,
              (SELECT a.path FROM artifacts a WHERE a.run_path = r.path AND a.kind = 'image'
               AND a.bytes > 0
               ORDER BY CASE WHEN a.path LIKE '%/boards/%' THEN 0
                             WHEN a.path LIKE '%/images/portraits/%' THEN 1 ELSE 2 END, a.path
               LIMIT 1) AS cover
            FROM runs r WHERE (? = '' OR r.area = ?)
              AND EXISTS (
                  SELECT 1 FROM artifacts a WHERE a.run_path = r.path
                    AND a.kind IN ('image', 'video', 'audio', 'svg', 'document') AND a.bytes > 0
              )
            ORDER BY r.day DESC, r.path
        """, (area, area)).fetchall()}


@router.get("/run")
def get_run(path: str, group: str = "", offset: int = Query(0, ge=0)):
    with catalog_db() as db:
        run = db.execute("SELECT * FROM runs WHERE path = ?", (path,)).fetchone()
        if run is None:
            raise HTTPException(404, "批次不存在")
        if group and any(part in ("", ".", "..") for part in group.split("/")):
            raise HTTPException(400, "无效分组")
        prefix = f"{path}/{group}/" if group else f"{path}/"
        groups = db.execute(f"""
            WITH folders AS (
                SELECT substr(path, length(?) + 1) AS relative FROM artifacts
                WHERE run_path = ? AND kind IN {MEDIA} AND bytes > 0 AND substr(path, 1, length(?)) = ?
            )
            SELECT substr(relative, 1, instr(relative, '/') - 1) AS name, count(*) AS count
            FROM folders WHERE instr(relative, '/') > 0 GROUP BY name ORDER BY name
        """, (prefix, path, prefix, prefix)).fetchall()
        items = db.execute(f"""
            SELECT path, kind, label FROM artifacts
            WHERE run_path = ? AND kind IN {MEDIA} AND bytes > 0 AND substr(path, 1, length(?)) = ?
            ORDER BY CASE WHEN path LIKE '%/boards/%' THEN 0 ELSE 1 END, path LIMIT 49 OFFSET ?
        """, (path, prefix, prefix, offset)).fetchall()
        notes = db.execute("""
            SELECT path FROM artifacts WHERE run_path = ? AND kind = 'note'
              AND (path LIKE '%/notes/%' OR path LIKE '%/README.md')
            ORDER BY path LIKE '%/README.md' DESC, path LIMIT 30
        """, (path,)).fetchall()
        return {"run": run, "groups": groups, "items": items[:48], "notes": notes, "more": len(items) > 48}


@router.get("/item")
def get_item(path: str):
    with catalog_db() as db:
        item = db.execute("""
            SELECT path, run_path, kind, label, bytes, substr(text, 1, 24000) AS text
            FROM artifacts WHERE path = ?
        """, (path,)).fetchone()
        if item is None:
            raise HTTPException(404, "条目不存在")
        related = db.execute("""
            SELECT a.path, l.role, substr(a.text, 1, 24000) AS text
            FROM links l JOIN artifacts a ON a.path = l.related_path
            WHERE l.artifact_path = ? ORDER BY l.role, a.path
        """, (path,)).fetchall()
        return {"item": item, "related": related}


@router.get("/file")
def get_file(path: str, width: int | None = Query(None, ge=80, le=960)):
    with catalog_db() as db:
        item = db.execute(f"SELECT kind FROM artifacts WHERE path = ? AND kind IN {MEDIA} AND bytes > 0", (path,)).fetchone()
    relative = PurePosixPath(path)
    if item is None or not relative.parts or relative.parts[0] not in {"experiments", "deliver", "assets"}:
        raise HTTPException(404, "媒体不存在")
    root = output_root().resolve()
    base = root / relative.parts[0]
    target = (root / relative).resolve()
    if not target.is_relative_to(base) or not target.is_file():
        raise HTTPException(404, "媒体文件不存在")
    headers = {"X-Content-Type-Options": "nosniff", "Content-Security-Policy": "sandbox"}
    if width is not None and item["kind"] == "image":
        return FileResponse(media.thumbnail_file(target, width), media_type="image/jpeg", headers=headers)
    return FileResponse(target, media_type=media.content_type(target), headers=headers)
