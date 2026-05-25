#!/usr/bin/env python3
"""Merge generated page images into a PPTX.

Examples:
  python3 -m scripts.merge_to_ppt output/demo_slides
  python3 -m scripts.merge_to_ppt output/foo --output output/foo.pptx
  python3 -m scripts.merge_to_ppt output/foo --pattern "*.png"
"""
from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

from pptx import Presentation
from pptx.util import Inches


ROOT = Path(__file__).resolve().parents[1]
IMAGE_EXTENSIONS = {".png", ".jpg", ".jpeg"}


def project_path(path: str | Path) -> Path:
    path = Path(path).expanduser()
    if path.is_absolute():
        return path
    return ROOT / path


def natural_key(path: Path) -> list[int | str]:
    parts = re.split(r"(\d+)", path.stem)
    return [int(part) if part.isdigit() else part.lower() for part in parts]


def collect_images(input_dir: Path, pattern: str) -> list[Path]:
    images = [
        path
        for path in input_dir.glob(pattern)
        if path.is_file() and path.suffix.lower() in IMAGE_EXTENSIONS
    ]
    return sorted(images, key=natural_key)


def default_output_path(input_dir: Path) -> Path:
    name = input_dir.name.rstrip("/") or "slides"
    return ROOT / "output" / f"{name}.pptx"


def build_ppt(images: list[Path], output_path: Path) -> None:
    prs = Presentation()
    prs.slide_width = Inches(13.333333)
    prs.slide_height = Inches(7.5)
    blank_layout = prs.slide_layouts[6]

    for image in images:
        slide = prs.slides.add_slide(blank_layout)
        slide.shapes.add_picture(
            str(image),
            0,
            0,
            width=prs.slide_width,
            height=prs.slide_height,
        )

    output_path.parent.mkdir(parents=True, exist_ok=True)
    prs.save(output_path)


def merge_to_ppt(input_dir: str | Path, output: str | Path | None = None,
                 pattern: str = "page_*.png") -> Path:
    input_dir = project_path(input_dir)
    images = collect_images(input_dir, pattern)
    if not images:
        raise ValueError(f"no images matched {pattern!r} in {input_dir}")
    output_path = project_path(output) if output else default_output_path(input_dir)
    build_ppt(images, output_path)
    return output_path


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Merge generated page images into a 16:9 PPTX."
    )
    parser.add_argument("input_dir", help="directory containing generated page images")
    parser.add_argument(
        "--output",
        help="output PPTX path (default: output/<input-dir-name>.pptx)",
    )
    parser.add_argument(
        "--pattern",
        default="page_*.png",
        help='image glob pattern inside input_dir (default: "page_*.png")',
    )
    args = parser.parse_args()

    input_dir = project_path(args.input_dir)
    if not input_dir.is_dir():
        parser.error(f"input directory not found: {input_dir}")

    try:
        output_path = merge_to_ppt(input_dir, args.output, args.pattern)
    except ValueError as e:
        parser.error(str(e))

    images = collect_images(input_dir, args.pattern)
    display_output = output_path.relative_to(ROOT) if output_path.is_relative_to(ROOT) else output_path
    print(f"wrote {len(images)} slides -> {display_output}")


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        sys.exit(130)
