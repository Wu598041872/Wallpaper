#!/usr/bin/env python3
"""Scan HoYoPlay Chromium Cache_Data for WebM chunks and reassemble them losslessly."""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
from dataclasses import asdict, dataclass
from datetime import datetime
from pathlib import Path

EBML_MAGIC = b"\x1a\x45\xdf\xa3"
CHUNK_SIZE = 1_048_576  # 1 MiB Chromium simple-cache stream chunk
CHUNK_NAME_RE = re.compile(r"^f_([0-9a-fA-F]+)$")


@dataclass
class WebMCandidate:
    start_file: str
    chunks: list[str]
    total_bytes: int
    mtime: float
    mtime_iso: str


def default_cache_dir() -> Path:
    appdata = os.environ.get("APPDATA", "")
    return Path(appdata) / "miHoYo" / "HYP" / "1_1" / "fedata" / "Cache" / "Cache_Data"


def _read_magic(path: Path) -> bytes:
    try:
        with path.open("rb") as fh:
            return fh.read(4)
    except OSError:
        return b""


def find_webm_candidates(
    cache_dir: Path,
    *,
    chunk_size: int = CHUNK_SIZE,
    max_mtime_gap: float = 120.0,
) -> list[WebMCandidate]:
    """Locate sequential hex-named WebM streams inside a Chromium Cache_Data folder."""
    if not cache_dir.is_dir():
        raise FileNotFoundError(f"Cache directory not found: {cache_dir}")

    indexed: dict[int, tuple[Path, os.stat_result]] = {}
    hex_widths: dict[int, int] = {}
    for entry in cache_dir.iterdir():
        if not entry.is_file():
            continue
        match = CHUNK_NAME_RE.match(entry.name)
        if not match:
            continue
        try:
            st = entry.stat()
        except OSError:
            continue
        idx = int(match.group(1), 16)
        indexed[idx] = (entry, st)
        hex_widths[idx] = len(match.group(1))

    candidates: list[WebMCandidate] = []
    # Sort by mtime descending so the most recent launcher background is index 0
    sorted_indices = sorted(indexed.keys(), key=lambda i: indexed[i][1].st_mtime, reverse=True)

    for start_idx in sorted_indices:
        start_path, start_stat = indexed[start_idx]
        if _read_magic(start_path) != EBML_MAGIC:
            continue

        chunks = [start_path.name]
        total_bytes = start_stat.st_size
        base_mtime = start_stat.st_mtime

        if start_stat.st_size == chunk_size:
            cur = start_idx + 1
            while cur in indexed:
                next_path, next_stat = indexed[cur]
                if abs(next_stat.st_mtime - base_mtime) > max_mtime_gap:
                    break
                if _read_magic(next_path) == EBML_MAGIC:
                    break
                chunks.append(next_path.name)
                total_bytes += next_stat.st_size
                if next_stat.st_size < chunk_size:
                    break
                cur += 1

        candidates.append(
            WebMCandidate(
                start_file=start_path.name,
                chunks=chunks,
                total_bytes=total_bytes,
                mtime=base_mtime,
                mtime_iso=datetime.fromtimestamp(base_mtime).isoformat(timespec="seconds"),
            )
        )

    return candidates


def reassemble_chunks(
    cache_dir: Path,
    chunks: list[str],
    output_path: Path,
    *,
    overwrite: bool = False,
) -> int:
    """Concatenate ordered chunks into output_path; refuses to overwrite by default."""
    if output_path.exists() and not overwrite:
        raise FileExistsError(
            f"Output already exists: {output_path}. Pass --overwrite or choose a new filename."
        )
    output_path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = output_path.with_suffix(output_path.suffix + ".part")
    written = 0
    try:
        with tmp_path.open("wb") as out_fh:
            for name in chunks:
                data = (cache_dir / name).read_bytes()
                out_fh.write(data)
                written += len(data)
        tmp_path.replace(output_path)
    except Exception:
        if tmp_path.exists():
            tmp_path.unlink(missing_ok=True)
        raise
    return written


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Find and reassemble HoYoPlay Chromium WebM cache chunks."
    )
    parser.add_argument(
        "--cache-dir",
        type=Path,
        default=default_cache_dir(),
        help="Path to HoYoPlay Cache_Data directory.",
    )
    parser.add_argument(
        "--list",
        action="store_true",
        help="List detected WebM streams without writing any files.",
    )
    parser.add_argument(
        "--index",
        type=int,
        default=0,
        help="Candidate index from --list (0 = most recent).",
    )
    parser.add_argument(
        "--output",
        type=Path,
        help="Destination .webm file path.",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Preview which chunks would be stitched without writing.",
    )
    parser.add_argument(
        "--overwrite",
        action="store_true",
        help="Allow overwriting an existing output file.",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        help="Output machine-readable JSON.",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        candidates = find_webm_candidates(args.cache_dir)
    except FileNotFoundError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1

    if args.list or not args.output:
        if args.json:
            print(json.dumps([asdict(c) for c in candidates], ensure_ascii=False, indent=2))
        else:
            if not candidates:
                print(f"No WebM cache streams found in {args.cache_dir}")
            for idx, cand in enumerate(candidates):
                mb = cand.total_bytes / (1024 * 1024)
                print(
                    f"[{idx}] {cand.start_file} ({len(cand.chunks)} chunks, {mb:.2f} MiB, {cand.mtime_iso})"
                )
        return 0 if candidates else 2

    if args.index < 0 or args.index >= len(candidates):
        print(f"ERROR: --index {args.index} out of range (found {len(candidates)}).", file=sys.stderr)
        return 1

    chosen = candidates[args.index]
    if args.dry_run:
        summary = {
            "action": "dry-run",
            "output": str(args.output),
            "exists": args.output.exists(),
            "candidate": asdict(chosen),
        }
        print(json.dumps(summary, ensure_ascii=False, indent=2))
        return 0

    try:
        written = reassemble_chunks(
            args.cache_dir, chosen.chunks, args.output, overwrite=args.overwrite
        )
    except FileExistsError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1

    if args.json:
        print(
            json.dumps(
                {"output": str(args.output), "bytes": written, "chunks": chosen.chunks},
                ensure_ascii=False,
                indent=2,
            )
        )
    else:
        print(f"Wrote {written} bytes ({len(chosen.chunks)} chunks) -> {args.output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
