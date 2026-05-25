#!/usr/bin/env python3
"""Detect which PPT prompts changed since the last render.

Stores a snapshot of {pid: sha256(prompt)} in `<output-dir>/prompts.lock.json`.
Comparing the current md against that snapshot tells you which pages need
re-rendering.

Usage:
  python3 -m scripts.prompt_sync                          # report changed/new/missing pages
  python3 -m scripts.prompt_sync --emit-manifest <path>   # write a manifest of pages to re-render
  python3 -m scripts.prompt_sync --rebaseline             # snapshot current md state as the new baseline
  python3 -m scripts.prompt_sync --md <file> --output-dir <dir>   # override defaults
"""
from __future__ import annotations
import argparse
import hashlib
import json
import re
import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_MD = ROOT / "input" / "prompts.md"
LOCK_NAME = "prompts.lock.json"

PAGE_RE = re.compile(
    r"^## 📄 (P\d+) · (.+?)\n+```\n(.*?)\n```",
    re.MULTILINE | re.DOTALL,
)


def project_path(path: str | Path) -> Path:
    path = Path(path).expanduser()
    if path.is_absolute():
        return path
    return ROOT / path


def latest_output_dir() -> Path:
    output_root = ROOT / "output"
    if not output_root.exists():
        sys.exit("no output directory found; pass --output-dir")
    candidates = sorted(
        [p for p in output_root.iterdir() if p.is_dir()],
        key=lambda p: p.stat().st_mtime,
    )
    if not candidates:
        sys.exit("no output subdirectory found; pass --output-dir")
    return candidates[-1]


def parse_md(md: Path) -> dict[str, dict]:
    """Return {pid: {title, prompt, sha256}} from the md."""
    text = md.read_text(encoding="utf-8")
    out = {}
    for m in PAGE_RE.finditer(text):
        pid = m.group(1)
        title = m.group(2).strip()
        prompt = m.group(3).strip()
        digest = hashlib.sha256(prompt.encode("utf-8")).hexdigest()
        out[pid] = {"title": title, "prompt": prompt, "sha256": digest}
    return out


def load_lock(path: Path) -> dict:
    if not path.exists():
        return {"pages": {}}
    return json.loads(path.read_text(encoding="utf-8"))


def write_lock(path: Path, md: Path, current: dict[str, dict]) -> None:
    payload = {
        "source_md": str(md.relative_to(ROOT)) if md.is_relative_to(ROOT) else str(md),
        "updated_at": datetime.now().isoformat(timespec="seconds"),
        "pages": {
            pid: {"title": p["title"], "sha256": p["sha256"]}
            for pid, p in current.items()
        },
    }
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")


def classify(current: dict[str, dict], lock: dict, output_dir: Path) -> dict[str, list[str]]:
    locked = lock.get("pages", {})
    rendered = {
        int(re.search(r"page_(\d+)\.png", p.name).group(1))
        for p in output_dir.glob("page_*.png")
    }
    rendered_pids = {f"P{n}" for n in rendered}

    cur_ids = set(current)
    locked_ids = set(locked)

    changed, new, removed, missing_png, unchanged = [], [], [], [], []
    for pid in sorted(cur_ids, key=lambda p: int(p[1:])):
        cur_hash = current[pid]["sha256"]
        in_lock = pid in locked_ids
        in_png = pid in rendered_pids
        if not in_lock:
            new.append(pid)
        elif locked[pid]["sha256"] != cur_hash:
            changed.append(pid)
        elif not in_png:
            missing_png.append(pid)
        else:
            unchanged.append(pid)
    for pid in sorted(locked_ids - cur_ids, key=lambda p: int(p[1:])):
        removed.append(pid)
    return {
        "changed": changed,
        "new": new,
        "removed": removed,
        "missing_png": missing_png,
        "unchanged": unchanged,
    }


def report(buckets: dict[str, list[str]], current: dict, output_dir: Path) -> None:
    def line(label: str, ids: list[str]) -> None:
        if not ids:
            return
        nice = ", ".join(f"{pid}（{current[pid]['title'][:18]}…）" if pid in current else pid for pid in ids)
        print(f"  {label:<14} {len(ids):>3}  ·  {nice}")

    print(f"output dir : {output_dir}")
    print(f"total pages in md : {len(current)}")
    print()
    line("changed",     buckets["changed"])
    line("new",         buckets["new"])
    line("missing png", buckets["missing_png"])
    line("removed",     buckets["removed"])
    line("unchanged",   buckets["unchanged"])
    print()
    to_render = buckets["changed"] + buckets["new"] + buckets["missing_png"]
    if to_render:
        print(f"recommend re-rendering {len(to_render)} pages: " + ", ".join(to_render))
    else:
        print("everything is in sync ✓")


def pages_to_render(buckets: dict[str, list[str]]) -> list[str]:
    pids = buckets["changed"] + buckets["new"] + buckets["missing_png"]
    pids.sort(key=lambda p: int(p[1:]))
    return pids


def emit_manifest(buckets: dict, current: dict, output_dir: Path, out_path: Path) -> Path | None:
    pids = pages_to_render(buckets)
    if not pids:
        print("nothing to render — manifest not written")
        return None
    pages = [
        {"prompt": current[pid]["prompt"], "filename": f"page_{int(pid[1:]):02d}.png"}
        for pid in pids
    ]
    manifest = {"output_dir": str(output_dir.relative_to(ROOT)) if output_dir.is_relative_to(ROOT) else str(output_dir),
                "pages": pages}
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"wrote manifest with {len(pages)} pages -> {out_path}")
    display_path = out_path.relative_to(ROOT) if out_path.is_relative_to(ROOT) else out_path
    print(f"run: python3 -m scripts.gpt_image --manifest {display_path}")
    return out_path


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--md", type=Path, default=DEFAULT_MD)
    ap.add_argument("--output-dir", type=Path, default=None,
                    help="default: newest subdirectory under output/")
    ap.add_argument("--emit-manifest", type=Path, metavar="PATH",
                    help="write a manifest of pages to re-render")
    ap.add_argument("--rebaseline", action="store_true",
                    help="snapshot current md state as the new baseline (overwrites the lock)")
    args = ap.parse_args()

    md = project_path(args.md)
    output_dir = project_path(args.output_dir) if args.output_dir else latest_output_dir()
    lock_path = output_dir / LOCK_NAME
    current = parse_md(md)

    if args.rebaseline:
        write_lock(lock_path, md, current)
        print(f"baselined {len(current)} pages -> {lock_path}")
        return

    lock = load_lock(lock_path)
    buckets = classify(current, lock, output_dir)
    report(buckets, current, output_dir)

    if args.emit_manifest:
        emit_manifest(buckets, current, output_dir, project_path(args.emit_manifest))


if __name__ == "__main__":
    main()
