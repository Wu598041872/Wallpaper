#!/usr/bin/env python3
"""Safely AI-upscale transparent RGBA PNG layers by splitting RGB and Alpha.

Prevents realesrgan-ncnn-vulkan VK_ERROR_DEVICE_LOST (-4) black outputs when
upscaling 4-channel PNGs while a GPU workload is active, and supports --resume.
"""

from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Callable

from PIL import Image


def split_rgb_layers(
    input_dir: Path,
    rgb_in_dir: Path,
    output_dir: Path,
    *,
    resume: bool = False,
    overwrite: bool = False,
) -> tuple[list[Path], list[Path]]:
    """Export 3-channel RGB copies for pending PNG files.

    Returns (pending_sources, skipped_sources).
    """
    pngs = sorted(p for p in input_dir.iterdir() if p.is_file() and p.suffix.lower() == ".png")
    pending: list[Path] = []
    skipped: list[Path] = []

    rgb_in_dir.mkdir(parents=True, exist_ok=True)
    for src in pngs:
        dst = output_dir / src.name
        if dst.exists():
            if resume:
                skipped.append(src)
                continue
            if not overwrite:
                raise FileExistsError(
                    f"Output already exists: {dst}. Use --resume to skip or --overwrite to replace."
                )
        with Image.open(src) as im:
            im.convert("RGB").save(rgb_in_dir / src.name)
        pending.append(src)

    return pending, skipped


def merge_rgb_and_alpha(
    pending_sources: list[Path],
    rgb_out_dir: Path,
    output_dir: Path,
) -> list[Path]:
    """Merge upscaled RGB PNGs with Lanczos-resized original Alpha channels."""
    output_dir.mkdir(parents=True, exist_ok=True)
    written: list[Path] = []
    for src in pending_sources:
        up_rgb_path = rgb_out_dir / src.name
        if not up_rgb_path.is_file():
            raise FileNotFoundError(f"Missing upscaled RGB file: {up_rgb_path}")

        with Image.open(src) as orig_im, Image.open(up_rgb_path) as up_rgb_im:
            rgb = up_rgb_im.convert("RGB")
            rgba_orig = orig_im.convert("RGBA")
            alpha = rgba_orig.getchannel("A").resize(rgb.size, Image.Resampling.LANCZOS)
            merged = rgb.copy()
            merged.putalpha(alpha)

            out_path = output_dir / src.name
            tmp_path = out_path.with_suffix(".tmp.png")
            merged.save(tmp_path)
            tmp_path.replace(out_path)
            written.append(out_path)

    return written


def run_realesrgan(
    exe: Path,
    rgb_in_dir: Path,
    rgb_out_dir: Path,
    *,
    model: str = "realesr-animevideov3",
    scale: int = 2,
    tile: int = 256,
    jobs: str = "1:1:2",
) -> None:
    rgb_out_dir.mkdir(parents=True, exist_ok=True)
    cmd = [
        str(exe),
        "-i",
        str(rgb_in_dir),
        "-o",
        str(rgb_out_dir),
        "-n",
        model,
        "-s",
        str(scale),
        "-t",
        str(tile),
        "-f",
        "png",
        "-j",
        jobs,
    ]
    proc = subprocess.run(cmd, check=False)
    if proc.returncode != 0:
        raise RuntimeError(
            f"realesrgan exited with code {proc.returncode}. "
            f"Intermediate RGB folders kept at {rgb_in_dir.parent} for recovery."
        )


def upscale_rgba_directory(
    input_dir: Path,
    output_dir: Path,
    realesrgan_exe: Path,
    *,
    work_dir: Path | None = None,
    model: str = "realesr-animevideov3",
    scale: int = 2,
    tile: int = 256,
    jobs: str = "1:1:2",
    resume: bool = False,
    overwrite: bool = False,
    clean_temp: bool = False,
    upscaler_fn: Callable[[Path, Path], None] | None = None,
) -> dict[str, object]:
    if not input_dir.is_dir():
        raise FileNotFoundError(f"Input directory not found: {input_dir}")

    temp_root = work_dir or (output_dir / "_rgba_upscale_work")
    rgb_in_dir = temp_root / "rgb_in"
    rgb_out_dir = temp_root / "rgb_out"

    pending, skipped = split_rgb_layers(
        input_dir, rgb_in_dir, output_dir, resume=resume, overwrite=overwrite
    )
    if not pending:
        return {
            "processed": 0,
            "skipped": len(skipped),
            "output_dir": str(output_dir),
        }

    if upscaler_fn is not None:
        rgb_out_dir.mkdir(parents=True, exist_ok=True)
        upscaler_fn(rgb_in_dir, rgb_out_dir)
    else:
        run_realesrgan(
            realesrgan_exe,
            rgb_in_dir,
            rgb_out_dir,
            model=model,
            scale=scale,
            tile=tile,
            jobs=jobs,
        )

    written = merge_rgb_and_alpha(pending, rgb_out_dir, output_dir)
    if clean_temp and temp_root.exists():
        shutil.rmtree(temp_root)

    return {
        "processed": len(written),
        "skipped": len(skipped),
        "output_dir": str(output_dir),
        "temp_dir": None if clean_temp else str(temp_root),
    }


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Safe RGB+Alpha split/merge AI upscaler for transparent PNG layers."
    )
    parser.add_argument("--input-dir", type=Path, required=True, help="Folder of source PNG layers.")
    parser.add_argument("--output-dir", type=Path, required=True, help="Folder for upscaled RGBA PNGs.")
    parser.add_argument("--realesrgan", type=Path, required=True, help="Path to realesrgan-ncnn-vulkan executable.")
    parser.add_argument("--work-dir", type=Path, help="Optional temp work folder for RGB split/output.")
    parser.add_argument("--model", default="realesr-animevideov3", help="Real-ESRGAN model name.")
    parser.add_argument("--scale", type=int, default=2, help="Upscale factor (default: 2).")
    parser.add_argument("--tile", type=int, default=256, help="Vulkan tile size (default: 256).")
    parser.add_argument("--jobs", default="1:1:2", help="load:proc:save threads (default: 1:1:2).")
    parser.add_argument("--resume", action="store_true", help="Skip files already present in output-dir.")
    parser.add_argument("--overwrite", action="store_true", help="Allow overwriting existing outputs.")
    parser.add_argument("--clean-temp", action="store_true", help="Remove temp RGB folders after full success.")
    parser.add_argument("--dry-run", action="store_true", help="Preview pending files without running GPU.")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.dry_run:
        if not args.input_dir.is_dir():
            print(f"ERROR: Input directory not found: {args.input_dir}", file=sys.stderr)
            return 1
        pngs = sorted(p.name for p in args.input_dir.iterdir() if p.is_file() and p.suffix.lower() == ".png")
        existing = [n for n in pngs if (args.output_dir / n).exists()]
        print(
            json.dumps(
                {
                    "action": "dry-run",
                    "total_pngs": len(pngs),
                    "already_present": len(existing),
                    "would_process": len(pngs) - len(existing) if args.resume else len(pngs),
                },
                ensure_ascii=False,
                indent=2,
            )
        )
        return 0

    try:
        result = upscale_rgba_directory(
            args.input_dir,
            args.output_dir,
            args.realesrgan,
            work_dir=args.work_dir,
            model=args.model,
            scale=args.scale,
            tile=args.tile,
            jobs=args.jobs,
            resume=args.resume,
            overwrite=args.overwrite,
            clean_temp=args.clean_temp,
        )
    except (FileNotFoundError, FileExistsError, RuntimeError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1

    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
