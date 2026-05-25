#!/usr/bin/env python3
"""One-command pipeline: sync prompts, generate images, then merge into PPT."""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from scripts import gpt_image, merge_to_ppt, prompt_sync


ROOT = Path(__file__).resolve().parents[1]


def display_path(path: Path) -> Path | str:
    return path.relative_to(ROOT) if path.is_relative_to(ROOT) else path


def default_manifest_path(output_dir: Path) -> Path:
    return ROOT / "output" / f"{output_dir.name}_changed_manifest.json"


def generate_from_manifest(manifest: Path, config: str | None) -> Path:
    settings = gpt_image.load_settings(config)
    gpt_image.validate_settings(settings)
    return gpt_image.run_batch(manifest, settings)


def sync_and_generate(args: argparse.Namespace) -> Path:
    md = prompt_sync.project_path(args.md)
    output_dir = (
        prompt_sync.project_path(args.image_dir)
        if args.image_dir
        else prompt_sync.latest_output_dir()
    )
    lock_path = output_dir / prompt_sync.LOCK_NAME
    current = prompt_sync.parse_md(md)
    lock = prompt_sync.load_lock(lock_path)
    buckets = prompt_sync.classify(current, lock, output_dir)
    prompt_sync.report(buckets, current, output_dir)

    pids = prompt_sync.pages_to_render(buckets)
    if pids and not args.merge_only:
        manifest_path = (
            prompt_sync.project_path(args.changed_manifest)
            if args.changed_manifest
            else default_manifest_path(output_dir)
        )
        written = prompt_sync.emit_manifest(buckets, current, output_dir, manifest_path)
        if written:
            generate_from_manifest(written, args.config)
            if args.rebaseline:
                prompt_sync.write_lock(lock_path, md, current)
                print(f"baselined {len(current)} pages -> {display_path(lock_path)}")
    elif pids:
        print("[merge-only] skipped image generation")
    else:
        print("[sync] no image generation needed")
        if args.rebaseline:
            prompt_sync.write_lock(lock_path, md, current)
            print(f"baselined {len(current)} pages -> {display_path(lock_path)}")

    return output_dir


def run(args: argparse.Namespace) -> Path:
    if args.manifest:
        manifest_path = gpt_image.project_path(args.manifest)
        image_dir = gpt_image.manifest_output_dir(manifest_path)
        if args.merge_only:
            print("[merge-only] skipped image generation")
        else:
            image_dir = generate_from_manifest(manifest_path, args.config)
    elif args.merge_only:
        image_dir = (
            prompt_sync.project_path(args.image_dir)
            if args.image_dir
            else prompt_sync.latest_output_dir()
        )
        print("[merge-only] skipped prompt sync and image generation")
    else:
        image_dir = sync_and_generate(args)

    ppt_path = merge_to_ppt.merge_to_ppt(image_dir, args.output, args.pattern)
    print(f"[ppt] merged images -> {display_path(ppt_path)}")
    return ppt_path


def main() -> None:
    parser = argparse.ArgumentParser(
        description="One-command flow: generate page images when needed, then merge into PPT."
    )
    parser.add_argument(
        "--manifest",
        help="batch manifest; when set, generate from this manifest before merging",
    )
    parser.add_argument(
        "--image-dir",
        help="image directory to sync/merge (default: newest subdirectory under output/)",
    )
    parser.add_argument(
        "--output",
        help="output PPTX path (default: output/<image-dir-name>.pptx)",
    )
    parser.add_argument(
        "--pattern",
        default="page_*.png",
        help='image glob pattern for PPT merge (default: "page_*.png")',
    )
    parser.add_argument(
        "--md",
        type=Path,
        default=prompt_sync.DEFAULT_MD,
        help="prompt markdown file for change detection",
    )
    parser.add_argument(
        "--changed-manifest",
        help="where to write the auto-generated changed-pages manifest",
    )
    parser.add_argument(
        "--config",
        help="JSON config file path (default: config/gpt-image.config.json or GPT_IMAGE_CONFIG)",
    )
    parser.add_argument(
        "--merge-only",
        action="store_true",
        help="skip image generation and only merge existing page images",
    )
    parser.add_argument(
        "--rebaseline",
        action="store_true",
        help="update prompts.lock.json after successful generation or when nothing changed",
    )
    args = parser.parse_args()

    try:
        run(args)
    except ValueError as e:
        parser.error(str(e))
    except KeyboardInterrupt:
        sys.exit(130)


if __name__ == "__main__":
    main()
