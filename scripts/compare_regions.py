#!/usr/bin/env python3
"""Measure letterbox bars and generate 5-region 1:1 side-by-side audit crops."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from PIL import Image, ImageChops, ImageStat


def measure_letterbox_bars(image_path: Path, *, threshold: float = 12.0) -> dict[str, int]:
    """Scan the central 50% columns of a screenshot to measure top/bottom dark bars."""
    with Image.open(image_path) as im:
        gray = im.convert("L")
        width, height = gray.size
        x0 = width // 4
        x1 = max(x0 + 1, width - x0)

        top = 0
        for y in range(height):
            row = gray.crop((x0, y, x1, y + 1))
            if ImageStat.Stat(row).mean[0] < threshold:
                top += 1
            else:
                break

        bottom = 0
        for y in range(height - 1, -1, -1):
            row = gray.crop((x0, y, x1, y + 1))
            if ImageStat.Stat(row).mean[0] < threshold:
                bottom += 1
            else:
                break

    visible = max(0, height - top - bottom)
    return {
        "width": width,
        "height": height,
        "top_bar_px": top,
        "bottom_bar_px": bottom,
        "visible_height_px": visible,
    }


def generate_region_comparisons(
    reference_path: Path,
    render_path: Path,
    output_dir: Path,
    *,
    crop_size: int = 400,
    overwrite: bool = False,
) -> dict[str, dict[str, object]]:
    """Create 5 side-by-side [reference | render] crops and compute mean absolute error."""
    with Image.open(reference_path) as ref_raw, Image.open(render_path) as ren_raw:
        ref = ref_raw.convert("RGB")
        ren = ren_raw.convert("RGB")
        if ren.size != ref.size:
            ren = ren.resize(ref.size, Image.Resampling.LANCZOS)

        w, h = ref.size
        cw = min(crop_size, w)
        ch = min(crop_size, h)
        regions = {
            "top_left": (0, 0, cw, ch),
            "top_right": (w - cw, 0, w, ch),
            "center": ((w - cw) // 2, (h - ch) // 2, (w - cw) // 2 + cw, (h - ch) // 2 + ch),
            "bottom_left": (0, h - ch, cw, h),
            "bottom_right": (w - cw, h - ch, w, h),
        }

        output_dir.mkdir(parents=True, exist_ok=True)
        metrics: dict[str, dict[str, object]] = {}

        for name, box in regions.items():
            out_path = output_dir / f"compare_{name}.png"
            if out_path.exists() and not overwrite:
                raise FileExistsError(
                    f"Comparison crop already exists: {out_path}. Pass --overwrite to replace."
                )

            ref_crop = ref.crop(box)
            ren_crop = ren.crop(box)
            diff = ImageChops.difference(ref_crop, ren_crop)
            mae = sum(ImageStat.Stat(diff).mean) / 3.0

            canvas = Image.new("RGB", (cw * 2, ch))
            canvas.paste(ref_crop, (0, 0))
            canvas.paste(ren_crop, (cw, 0))
            canvas.save(out_path)

            metrics[name] = {
                "file": str(out_path),
                "box": list(box),
                "mean_abs_error": round(mae, 3),
            }

    return metrics


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Measure letterbox bars and build 5-region side-by-side comparison crops."
    )
    parser.add_argument("--reference", type=Path, required=True, help="Reference in-game screenshot.")
    parser.add_argument("--render", type=Path, help="Rendered preview frame to compare against reference.")
    parser.add_argument("--output-dir", type=Path, help="Directory to save comparison PNGs.")
    parser.add_argument("--crop-size", type=int, default=400, help="Square crop size in pixels (default: 400).")
    parser.add_argument("--bar-threshold", type=float, default=12.0, help="Dark row luminance threshold (default: 12).")
    parser.add_argument("--overwrite", action="store_true", help="Allow overwriting existing comparison crops.")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if not args.reference.is_file():
        print(f"ERROR: Reference image not found: {args.reference}", file=sys.stderr)
        return 1

    report: dict[str, object] = {
        "letterbox": measure_letterbox_bars(args.reference, threshold=args.bar_threshold)
    }

    if args.render:
        if not args.render.is_file():
            print(f"ERROR: Render image not found: {args.render}", file=sys.stderr)
            return 1
        if not args.output_dir:
            print("ERROR: --output-dir is required when --render is specified.", file=sys.stderr)
            return 1
        try:
            report["regions"] = generate_region_comparisons(
                args.reference,
                args.render,
                args.output_dir,
                crop_size=args.crop_size,
                overwrite=args.overwrite,
            )
        except FileExistsError as exc:
            print(f"ERROR: {exc}", file=sys.stderr)
            return 1

    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
