import os
import sys
import tempfile
import unittest
from pathlib import Path

from PIL import Image

SCRIPTS_DIR = Path(__file__).resolve().parent.parent / "scripts"
sys.path.insert(0, str(SCRIPTS_DIR))

import compare_regions  # noqa: E402
import reassemble_hoyoplay_webm as webm  # noqa: E402
import upscale_rgba_safe as rgba  # noqa: E402


class TestReassembleWebm(unittest.TestCase):
    def test_find_and_reassemble_with_overwrite_guard(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            cache = root / "Cache_Data"
            cache.mkdir()

            chunk_size = 64
            c1 = webm.EBML_MAGIC + b"A" * (chunk_size - 4)
            c2 = b"B" * chunk_size
            c3 = b"C" * 17
            (cache / "f_00001a").write_bytes(c1)
            (cache / "f_00001b").write_bytes(c2)
            (cache / "f_00001c").write_bytes(c3)
            (cache / "f_000020").write_bytes(b"NOT_WEBM_DATA")

            cands = webm.find_webm_candidates(cache, chunk_size=chunk_size)
            self.assertEqual(len(cands), 1)
            self.assertEqual(cands[0].chunks, ["f_00001a", "f_00001b", "f_00001c"])
            self.assertEqual(cands[0].total_bytes, chunk_size * 2 + 17)

            out = root / "out.webm"
            written = webm.reassemble_chunks(cache, cands[0].chunks, out)
            self.assertEqual(written, len(c1) + len(c2) + len(c3))
            self.assertEqual(out.read_bytes(), c1 + c2 + c3)

            with self.assertRaises(FileExistsError):
                webm.reassemble_chunks(cache, cands[0].chunks, out, overwrite=False)


class TestUpscaleRgbaSafe(unittest.TestCase):
    def test_split_upscale_merge_and_resume(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            in_dir = root / "in"
            out_dir = root / "out"
            in_dir.mkdir()

            img = Image.new("RGBA", (16, 12), (40, 120, 200, 128))
            img.save(in_dir / "layer.png")

            def fake_upscaler(rgb_in: Path, rgb_out: Path) -> None:
                for p in rgb_in.glob("*.png"):
                    with Image.open(p) as im:
                        self.assertEqual(im.mode, "RGB")
                        im.resize((im.width * 2, im.height * 2)).save(rgb_out / p.name)

            res1 = rgba.upscale_rgba_directory(
                in_dir,
                out_dir,
                Path("dummy.exe"),
                clean_temp=True,
                upscaler_fn=fake_upscaler,
            )
            self.assertEqual(res1["processed"], 1)
            out_file = out_dir / "layer.png"
            self.assertTrue(out_file.is_file())
            with Image.open(out_file) as merged:
                self.assertEqual(merged.mode, "RGBA")
                self.assertEqual(merged.size, (32, 24))
                self.assertEqual(merged.getpixel((0, 0))[3], 128)

            # Default refuses overwrite
            with self.assertRaises(FileExistsError):
                rgba.upscale_rgba_directory(
                    in_dir, out_dir, Path("dummy.exe"), upscaler_fn=fake_upscaler
                )

            # Resume skips completed file
            res2 = rgba.upscale_rgba_directory(
                in_dir, out_dir, Path("dummy.exe"), resume=True, upscaler_fn=fake_upscaler
            )
            self.assertEqual(res2["processed"], 0)
            self.assertEqual(res2["skipped"], 1)


class TestCompareRegions(unittest.TestCase):
    def test_letterbox_and_five_regions(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            ref = Image.new("RGB", (200, 120), (0, 0, 0))
            for y in range(15, 105):
                for x in range(200):
                    ref.putpixel((x, y), (100, 150, 200))
            ref_path = root / "ref.png"
            ref.save(ref_path)

            bars = compare_regions.measure_letterbox_bars(ref_path)
            self.assertEqual(bars["top_bar_px"], 15)
            self.assertEqual(bars["bottom_bar_px"], 15)
            self.assertEqual(bars["visible_height_px"], 90)

            ren_path = root / "ren.png"
            ref.save(ren_path)
            metrics = compare_regions.generate_region_comparisons(
                ref_path, ren_path, root / "crops", crop_size=40
            )
            self.assertEqual(len(metrics), 5)
            for info in metrics.values():
                self.assertEqual(info["mean_abs_error"], 0.0)
                self.assertTrue(os.path.isfile(info["file"]))


if __name__ == "__main__":
    unittest.main()
