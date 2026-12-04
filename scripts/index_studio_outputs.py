"""Refresh local navigation without relocating existing production paths."""

import csv
import os
from pathlib import Path
import re
import sys
from urllib.parse import quote

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from drama_studio.paths import output_root


SECTIONS = {
    "experiments": "实验与复盘", "deliver": "交付与历史产出", "build": "渲染中间件",
    "projects": "项目工作区", "outputs": "历史评测输出", "assets": "共用素材",
    "comfyui": "ComfyUI 输入与缓存", "logs": "日志", "reviews": "评审",
    "archive": "归档", "backups": "备份", "literary_intelligence": "文学分析",
    "style_boards": "风格板", "tasks": "任务", "tmp": "临时文件",
}

FAMILIES = (
    (r"editorial", "人像编辑写真"), (r"roi", "ROI 人像实验"),
    (r"visual", "视觉流程与重测"), (r"global_beauties", "环球人像"),
    (r"gothic", "哥特人像"), (r"journal|jsplit|prompt_ab", "日记版式"),
    (r"wan|long_shots|runway|bte", "视频与镜头"),
    (r"audio|ambient|music", "声音与音乐"),
    (r"image|upscale|flux|z_?image|atlas|style", "图像模型与风格"),
    (r"workspace_cleanup|migration|isolation", "工作区维护"),
)

SECTION_GROUPS = (
    ("制作与复盘", ("experiments", "deliver", "build", "projects", "reviews")),
    ("素材与历史结果", ("assets", "style_boards", "outputs", "literary_intelligence")),
    ("运行与维护", ("comfyui", "tasks", "logs", "tmp", "archive", "backups")),
)


def link(source: Path, target: Path, label: str) -> str:
    relative = os.path.relpath(target, source.parent)
    return f"[{label}]({quote(relative.replace(os.sep, '/'), safe='/')})"


def write_index(path: Path, lines: list[str]) -> None:
    content = "\n".join(lines) + "\n"
    if not path.exists() or path.read_text(encoding="utf-8") != content:
        path.write_text(content, encoding="utf-8")


def group(name: str) -> str:
    for pattern, label in FAMILIES:
        if re.match(rf"(?:{pattern})(?=[_-]|\d|$)", name, re.IGNORECASE):
            return label
    return "其他"


def batch(name: str) -> str:
    patterns = (
        r"roi_phase\d+(?:_v\d+)?", r"roi[_-](?:v\d+|p\d+|[a-z])(?=[_-]|\d)",
        r"visual_[^_]+_\d{8}", r"editorial_issue_\d+",
    )
    for pattern in patterns:
        if match := re.match(pattern, name):
            return match.group()
    return ""


def index_family(index: Path, label: str, paths: list[Path], parent: Path) -> None:
    lines = [f"# {label}", "", link(index, parent, "返回目录索引"), ""]
    batches: dict[str, list[Path]] = {}
    for path in paths:
        batches.setdefault(batch(path.name), []).append(path)
    for name, entries in batches.items():
        lines += [f"## {name or '独立项目'}（{len(entries)}）", ""]
        lines += [f"- {link(index, path, path.name)}" for path in entries]
        lines.append("")
    index.parent.mkdir(parents=True, exist_ok=True)
    write_index(index, lines)


def index_runs(root: Path, index: Path) -> list[str]:
    dated = sorted((root / "experiments").glob("[0-9]" * 8 + "-*/README.md"), reverse=True)
    if dated:
        return [
            *(f"- {link(index, page, page.parent.name)}" for page in dated[:8]),
            f"- {link(index, root / 'experiments' / 'INDEX.md', '全部实验')}",
        ]
    series_pages: dict[Path, list[tuple[Path, str]]] = {}
    for page in sorted((root / "experiments").glob("*/*/README.md")):
        with page.open(encoding="utf-8-sig") as handle:
            label = handle.readline().removeprefix("# ").strip() or page.parent.name
        series_pages.setdefault(page.parent.parent, []).append((page, label))
    lines = []
    for series, pages in series_pages.items():
        if len(pages) == 1:
            page, label = pages[0]
            lines.append(f"- {link(index, page, label)} · `{series.name}/{page.parent.name}`")
            continue
        catalog = root / "catalog" / "runs" / f"{series.name}.md"
        catalog.parent.mkdir(parents=True, exist_ok=True)
        write_index(catalog, [
            f"# {series.name}", "", link(catalog, index, "返回产出导航"), "",
            *(f"- {link(catalog, page, label)} · `{page.parent.name}`" for page, label in pages),
        ])
        lines.append(f"- {link(index, catalog, series.name)}（{len(pages)} 轮）")
    return lines


EXPERIMENT_TOPICS = (
    (r"editorial-portraits|global-beauties|supermodel|gothic|roi(?!.*videos)", "人像与选角"),
    (r"style-tests|healing-styles|vivid-color|journal-split|prompt-ab", "风格与提示词对照"),
    (r"video|wan22|long-shots|healing-reel|bte|reference-films|luoshenfu|cloud-palace", "视频与镜头"),
    (r"ambient|music|audio", "声音与音乐"),
    (r"benchmark|pipeline|model-smoke|image|upscale|flux|controlnet", "模型与制作流程"),
)


def experiment_links(index: Path, runs: list[Path]) -> list[str]:
    topics: dict[str, list[str]] = {label: [] for _, label in EXPERIMENT_TOPICS}
    topics["其他实验"] = []
    dates = []
    for run in reversed(runs):
        day, _, slug = run.name.partition("-")
        readme = run / "README.md"
        target = readme if readme.is_file() else run
        dates.append(f"- {link(index, target, run.name)}")
        if not re.fullmatch(r"\d{8}", day):
            topics["其他实验"].append(dates[-1])
            continue
        label = next((label for pattern, label in EXPERIMENT_TOPICS if re.search(pattern, slug)), "其他实验")
        topics[label].append(f"- {link(index, target, slug)} · {day}")
        roi = run / "roi-v3"
        if slug == "style-tests" and roi.is_dir():
            topics["人像与选角"].append(f"- {link(index, roi, 'ROI v3 风格对照')} · {day}")
    lines = ["", "[按主题查找](#按主题查找) · [按日期查找](#按日期查找)", "", "## 按主题查找", ""]
    for label, entries in topics.items():
        if entries:
            lines.extend([f"### {label}", "", *entries, ""])
    lines.extend(["## 按日期查找", "", *dates])
    return lines


def index_section(directory: Path, title: str) -> tuple[Path, int]:
    index = directory / "INDEX.md"
    children = sorted((path for path in directory.iterdir()
                       if path.is_dir() and not path.name.startswith(".")),
                      key=lambda path: path.name.casefold())
    lines = [f"# {title}", "", link(index, directory.parent / "INDEX.md", "返回产出导航"),
             "", f"一级目录共 {len(children)} 个。"]
    if directory.name == "experiments" and any(re.match(r"^\d{8}-", path.name) for path in children):
        lines.extend(experiment_links(index, children))
        write_index(index, lines)
        return index, len(children)
    if directory.name == "deliver":
        media = {"images": "Images", "videos": "Videos", "audio": "Audio", "svg": "SVG", "other": "Other"}
        if any(path.name in media for path in children):
            for folder in children:
                label = media.get(folder.name)
                if label is None:
                    lines.append(f"- {link(index, folder, folder.name)}")
                    continue
                category = folder / "INDEX.md"
                batches = sorted((p for p in folder.iterdir() if p.is_dir()), reverse=True)
                category_lines = [f"# {label}", "", link(category, index, "Delivery index"), ""]
                for entry in batches:
                    readme = entry / "README.md"
                    if not re.match(r"^\d{8}-", entry.name):
                        issues = sorted((p for p in entry.iterdir()
                                         if p.is_dir() and re.match(r"^\d{8}-", p.name)), reverse=True)
                        if issues:
                            series_index = entry / "INDEX.md"
                            series_lines = [f"# {entry.name}", "", link(series_index, category, label), ""]
                            for issue in issues:
                                issue_readme = issue / "README.md"
                                series_lines.append(
                                    f"- {link(series_index, issue_readme if issue_readme.is_file() else issue, issue.name)}"
                                )
                            write_index(series_index, series_lines)
                            readme = series_index
                    category_lines.append(f"- {link(category, readme if readme.is_file() else entry, entry.name)}")
                write_index(category, category_lines)
                lines.append(f"- {link(index, category, label)}（{len(batches)}）")
            write_index(index, lines)
            return index, len(children)
        lines += ["", "本索引列出磁盘现有内容。历史跑次是否验收以各自交付清单为准。"]
    if directory.name == "comfyui":
        lines += ["", "## 缓存与工作流", "",
                  "- `input/` 保存工作流所需输入，`output/` 保存历史出图缓存。",
                  "- `user/` 保存 ComfyUI 用户数据，`temp/` 供运行时使用。",
                  "- [缓存明细 CSV](CACHE_INDEX.csv) 可按目录、系列和批次筛选。"]
        with (directory / "CACHE_INDEX.csv").open("w", newline="", encoding="utf-8-sig") as handle:
            writer = csv.writer(handle)
            writer.writerow(("目录", "系列", "批次", "相对路径", "字节"))
            for folder in ("input", "output"):
                for path in sorted((directory / folder).rglob("*")):
                    if path.is_file():
                        writer.writerow((folder, group(path.name), batch(path.name),
                                         path.relative_to(directory).as_posix(), path.stat().st_size))
    if directory.name == "build" and (directory / "runs").is_dir():
        lines += ["", "## 按系列归组的新试片", ""]
        lines += [f"- {link(index, run, run.relative_to(directory / 'runs').as_posix())}"
                  for run in sorted((directory / "runs").glob("*/*")) if run.is_dir()]
    lines += ["", "## 按主题查找", ""]
    for slug, label in [*FAMILIES, ("other", "其他")]:
        matches = [path for path in children if group(path.name) == label]
        if len(matches) > 8:
            catalog = directory.parent / "catalog" / directory.name
            # The first naming prefix is stable even when the display name changes.
            family = catalog / (slug.split("|", 1)[0] + ".md")
            index_family(family, label, matches, index)
            lines.append(f"- {link(index, family, label)}（{len(matches)}）")
        elif matches:
            links = " · ".join(link(index, path, path.name) for path in matches)
            lines.append(f"- **{label}** · {links}")
    if not children:
        lines.append("这里没有一级子目录。")
    write_index(index, lines)
    return index, len(children)


def main() -> None:
    root = output_root()
    index = root / "INDEX.md"
    lines = ["# DramaStudio 产出导航", "", "找某一轮的看板、提示词和结论，从实验复盘进入。"]
    runs = index_runs(root, index)
    if runs:
        lines += ["", "## 跑次复盘", "", *runs]
    for heading, names in SECTION_GROUPS:
        lines += ["", f"## {heading}", ""]
        for name in names:
            if (root / name).is_dir():
                title = SECTIONS[name]
                section, _ = index_section(root / name, title)
                lines.append(f"- {link(index, section, title)} · `{name}/`")
    write_index(index, lines)
    print(index)


if __name__ == "__main__":
    main()
