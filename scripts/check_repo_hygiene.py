r"""Fail when the checkout looks like an artifact store.

The remote repository tracks the development pipeline only (code, config,
docs, tests, workflows and small text manifests). Generated media lives in
DRAMA_OUTPUT_ROOT. This guard runs in CI and locally:

    .venv\Scripts\python.exe scripts/check_repo_hygiene.py

Rules:
1. No tracked media/model binaries (png/jpg/mp4/wav/mp3/otf/gguf/...).
2. No tracked file larger than MAX_BYTES.
3. The output root must not resolve inside the checkout.
4. No hardcoded local drive-letter paths or user profile directories in tracked text files.
"""

from __future__ import annotations

import re
import subprocess
import sys
from pathlib import Path

from drama_studio.paths import output_root, repo_root

MEDIA_SUFFIXES = {
    ".png", ".jpg", ".jpeg", ".webp", ".gif", ".bmp", ".tif", ".tiff",
    ".wav", ".mp3", ".m4a", ".aac", ".aif", ".aiff", ".flac", ".ogg", ".opus", ".wma",
    ".mp4", ".mov", ".webm", ".avi", ".mkv",
    ".otf", ".ttf", ".otc", ".ttc", ".woff", ".woff2",
    ".gguf", ".safetensors", ".ckpt", ".pth", ".pt", ".onnx", ".bin",
    ".zip", ".7z", ".pdf", ".psd",
}
MAX_BYTES = 512 * 1024

TEXT_SUFFIXES = {
    ".py", ".ps1", ".sh", ".bat", ".cmd",
    ".yaml", ".yml", ".json", ".toml", ".md", ".txt", ".cfg", ".ini",
    ".js", ".ts", ".css", ".html",
}

# Reject hardcoded local drive paths (e.g. D:\DramaStudio, file:///D:/...) and user profile paths,
# while permitting standard Windows system fallback ("WINDIR", "C:/Windows"), regex escapes like
# r"I:\s+", and explicit test fixtures.
DRIVE_PATH_RE = re.compile(
    r"(?:file:///[A-Za-z]:/|"
    r"(?<![A-Za-z0-9_])[C-Zc-z]:/(?!Windows\b|Program\s+Files\b)[A-Za-z0-9_.\-\u4e00-\u9fff]|"
    r"(?<![A-Za-z0-9_])[C-Zc-z]:\\{1,2}(?!Windows\b|Program\s+Files\b)(?![sdwbnrtSDWBNRT](?:[^A-Za-z0-9_]|$))[A-Za-z0-9_.\-\u4e00-\u9fff]{2,})"
)
USER_PROFILE_RE = re.compile(r"(?:[A-Za-z]:[/\\]+Users[/\\]+|/Users/|/home/)[A-Za-z0-9_.-]+", re.IGNORECASE)
PATH_SCAN_ALLOWLIST = {
    "tests/test_workspace_media.py",
    "tests/test_output_paths.py",
    "tests/test_token_guard.py",
    "tests/test_codex_token_guard.py",
    "scripts/check_repo_hygiene.py",
}


def tracked_files(root: Path) -> list[Path]:
    out = subprocess.run(
        ["git", "-C", str(root), "ls-files", "-z"],
        check=True, capture_output=True,
    ).stdout
    return [root / name.decode("utf-8") for name in out.split(b"\x00") if name]


def scan_hardcoded_paths(root: Path, files: list[Path]) -> list[str]:
    issues: list[str] = []
    for path in files:
        rel = path.relative_to(root).as_posix()
        if rel in PATH_SCAN_ALLOWLIST or path.suffix.lower() not in TEXT_SUFFIXES or not path.is_file():
            continue
        try:
            text = path.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue
        for lineno, line in enumerate(text.splitlines(), 1):
            if "WINDIR" in line and "C:/Windows" in line:
                continue
            if USER_PROFILE_RE.search(line):
                issues.append(f"hardcoded user profile path: {rel}:{lineno}")
            elif DRIVE_PATH_RE.search(line):
                issues.append(f"hardcoded drive path: {rel}:{lineno}")
    return issues


def main() -> int:
    root = repo_root()
    files = tracked_files(root)
    problems: list[str] = []

    for path in files:
        if path.suffix.lower() in MEDIA_SUFFIXES:
            problems.append(f"tracked media file: {path.relative_to(root)}")
        if path.is_file() and path.stat().st_size > MAX_BYTES:
            problems.append(f"tracked file over {MAX_BYTES // 1024} KiB: "
                            f"{path.relative_to(root)} ({path.stat().st_size // 1024} KiB)")

    problems.extend(scan_hardcoded_paths(root, files))

    try:
        output_root().relative_to(root.resolve())
        problems.append(f"output root is inside the checkout: {output_root()}")
    except ValueError:
        pass

    if problems:
        print("repo hygiene failed:")
        for item in problems:
            print(" -", item)
        return 1
    print(f"repo hygiene ok: {len(files)} tracked files, "
          f"output root {output_root()}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
