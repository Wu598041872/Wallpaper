import base64
import json
import os
import struct
import sys
import tempfile
import unittest
from pathlib import Path

from PIL import Image

SCRIPTS_DIR = Path(__file__).resolve().parent.parent / "scripts"
sys.path.insert(0, str(SCRIPTS_DIR))

import compare_regions  # noqa: E402
import parse_unity_particle as ps_parser  # noqa: E402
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


def _pack_anim_curve(keys: list[tuple[float, float]] | None = None) -> bytes:
    kfs = keys or []
    parts = [struct.pack("<i", len(kfs))]
    for t, v in kfs:
        parts.append(struct.pack("<ffffiff", t, v, 0.0, 0.0, 0, 0.3333, 0.3333))
    parts.append(struct.pack("<iii", 2, 2, 4))
    return b"".join(parts)


def _pack_mmc(
    mode: int = 0,
    scalar: float = 1.0,
    min_scalar: float = 0.0,
    max_keys: list[tuple[float, float]] | None = None,
    min_keys: list[tuple[float, float]] | None = None,
) -> bytes:
    return (
        struct.pack("<HHff", mode, 0, scalar, min_scalar)
        + _pack_anim_curve(max_keys)
        + _pack_anim_curve(min_keys)
    )


def _pack_gradient(
    color_keys: list[tuple[float, tuple[float, float, float]]] | None = None,
    alpha_keys: list[tuple[float, float]] | None = None,
) -> bytes:
    ck = color_keys or [(0.0, (1.0, 1.0, 1.0)), (1.0, (1.0, 1.0, 1.0))]
    ak = alpha_keys or [(0.0, 1.0), (1.0, 1.0)]
    rgba_slots = [[1.0, 1.0, 1.0, 1.0] for _ in range(8)]
    ctimes = [0] * 8
    atimes = [0] * 8
    for i, (t, rgb) in enumerate(ck[:8]):
        rgba_slots[i][0:3] = list(rgb)
        ctimes[i] = int(round(t * 65535))
    for i, (t, a) in enumerate(ak[:8]):
        rgba_slots[i][3] = a
        atimes[i] = int(round(t * 65535))
    parts = [struct.pack("<4f", *slot) for slot in rgba_slots]
    parts.append(struct.pack("<8H", *ctimes))
    parts.append(struct.pack("<8H", *atimes))
    parts.append(struct.pack("<iBBH", 0, len(ck), len(ak), 0))
    return b"".join(parts)


def _pack_mmg(
    mode: int = 0,
    min_color: tuple[float, float, float, float] = (1.0, 0.7, 0.1, 1.0),
    max_color: tuple[float, float, float, float] = (1.0, 1.0, 1.0, 1.0),
) -> bytes:
    return (
        struct.pack("<HH", mode, 0)
        + struct.pack("<4f", *min_color)
        + struct.pack("<4f", *max_color)
        + _pack_gradient()
        + _pack_gradient()
    )


def _pack_mmp(value: float = 1.0) -> bytes:
    return struct.pack("<fif", value, 0, 0.0) + _pack_mmc(0, 1.0, 1.0)


def _build_synthetic_particle_system(
    *,
    zzz_tail: bool = False,
    lod_floats: tuple[float, float, float, float, float] = (0.0, 0.3, 0.6, 0.8, 1.0),
    color_mode: int = 0,
    min_color: tuple[float, float, float, float] = (1.0, 0.72, 0.12, 1.0),
    max_color: tuple[float, float, float, float] = (1.0, 1.0, 1.0, 1.0),
) -> bytes:
    out = bytearray()
    # Header (0..136)
    out += struct.pack("<iq", 0, 1001)  # m_GameObject
    out += b"\x00" * 16  # 12..28
    out += struct.pack("<ff", 5.0, 1.0)  # lengthInSec, simulationSpeed
    out += b"\x00" * 24  # 36..60
    out += struct.pack("<BBBBBBBB", 1, 1, 1, 0, 1, 0, 0, 0)  # flags + align
    out += _pack_mmc(0, 0.0, 0.0)  # startDelay (44B -> 112)
    out += struct.pack("<iiqii", 0, 0, 0, 1, 42)  # moveWith, custom, scalingMode=Local, seed
    assert len(out) == 136

    # InitialModule
    out += struct.pack("<I", 1)  # enabled
    out += _pack_mmc(3, 2.0, 1.0)  # startLifetime: 1..2
    out += _pack_mmc(0, 0.5, 0.0)  # startSpeed
    out += _pack_mmg(color_mode, min_color, max_color)  # startColor
    out += _pack_mmc(3, 30.0, 20.0)  # startSize
    for _ in range(5):
        out += _pack_mmc(0, 1.0, 0.0)
    out += struct.pack("<fiBBH", 0.0, 64, 0, 0, 0)  # flipRot, maxP=64, size3D, rot3D
    out += _pack_mmc(0, 0.0, 0.0)  # gravity

    # ShapeModule
    out += struct.pack("<Iiff", 1, 5, 25.0, 5.0)  # enabled, type=Box(5)
    out += struct.pack("<3f", 0.0, 0.0, 0.0)  # boxThickness
    out += struct.pack("<ff", 1.0, 0.2)  # radiusThickness, donutRadius
    out += struct.pack("<9f", 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 400.0, 200.0, 1.0)  # pos, rot, scale
    out += struct.pack("<ii", 0, 0)  # placementMode, meshMaterialIndex
    out += _pack_mmp(0.0)  # meshSpawn
    out += b"\x00" * 60  # 5 PPtrs
    out += struct.pack("<BBBB", 0, 1, 0, 0)
    out += b"\x00" * (12 + 4 + 4 + 4 + 4 + 12)  # texture + random amounts
    out += _pack_mmp(1.0)  # radius
    out += _pack_mmp(360.0)  # arc

    # EmissionModule
    out += struct.pack("<I", 1)  # enabled
    out += _pack_mmc(0, 25.0, 0.0)  # rateOverTime=25
    out += _pack_mmc(0, 0.0, 0.0)  # rateOverDistance
    out += struct.pack("<ii", 0, 0)  # legacy burst count, burst vec count
    if zzz_tail:
        out += struct.pack("<i5fi", 0, *lod_floats, 0)

    # SizeModule (enabled with 2 keyframes)
    out += struct.pack("<I", 1)
    out += _pack_mmc(1, 1.0, 0.0, max_keys=[(0.0, 0.2), (1.0, 1.0)])
    out += _pack_mmc(0, 1.0, 0.0)
    out += _pack_mmc(0, 1.0, 0.0)
    out += struct.pack("<I", 0)

    # RotationModule (disabled)
    out += struct.pack("<I", 0)
    out += _pack_mmc() + _pack_mmc() + _pack_mmc()
    out += struct.pack("<I", 0)

    # ColorModule (disabled)
    out += struct.pack("<I", 0) + _pack_mmg()

    # UVModule (enabled, 3x3 grid, 1 null SpriteData before flipU/flipV)
    out += struct.pack("<I", 1)
    out += struct.pack("<iif", 0, 0, 30.0)
    out += _pack_mmc(0, 0.0, 0.0)
    out += _pack_mmc(3, 8.99, 0.0)
    out += struct.pack("<ffiiiifiii", 0.0, 1.0, 3, 3, 0, 0, 1.0, -1, 1, 1)
    out += struct.pack("<iq", 0, 0)  # 1 null SpriteData PPtr
    out += struct.pack("<ff", 0.0, 0.0)  # flipU, flipV

    # VelocityModule (disabled)
    out += struct.pack("<I", 0)
    for _ in range(11):
        out += _pack_mmc(0, 0.0, 0.0)
    out += struct.pack("<I", 0)

    # InheritVelocityModule (disabled)
    out += struct.pack("<Ii", 0, 0) + _pack_mmc()

    # ForceModule (enabled: x=5.0, y=-2.5)
    out += struct.pack("<I", 1)
    out += _pack_mmc(0, 5.0, 0.0)
    out += _pack_mmc(0, -2.5, 0.0)
    out += _pack_mmc(0, 0.0, 0.0)
    out += struct.pack("<BBBB", 1, 0, 0, 0)

    # ExternalForcesModule (disabled)
    out += struct.pack("<I", 0) + _pack_mmc() + struct.pack("<iIi", 0, 0, 0)

    # ClampVelocityModule (enabled, dampen=0.4)
    out += struct.pack("<I", 1)
    for _ in range(4):
        out += _pack_mmc(0, 10.0, 0.0)
    out += struct.pack("<BBBBf", 0, 0, 0, 0, 0.4) + _pack_mmc(0, 0.0, 0.0)

    # NoiseModule (enabled, freq=12.5, octaves=2)
    out += struct.pack("<I", 1)
    out += _pack_mmc(0, 1.5, 0.0) + _pack_mmc() + _pack_mmc()
    out += struct.pack("<I", 0)
    out += struct.pack("<fIiffi", 12.5, 1, 2, 0.5, 2.0, 2)
    out += _pack_mmc(0, 0.3, 0.0)  # scrollSpeed
    out += _pack_mmc() + _pack_mmc() + _pack_mmc()
    out += struct.pack("<I", 0)
    out += _pack_mmc(0, 1.0, 0.0) + _pack_mmc(0, 0.0, 0.0) + _pack_mmc(0, 0.0, 0.0)
    return bytes(out)


class TestParseUnityParticle(unittest.TestCase):
    def test_standard_unity_and_min_max_gradient_order(self) -> None:
        raw = _build_synthetic_particle_system(
            zzz_tail=False,
            color_mode=0,
            min_color=(1.0, 0.72, 0.12, 1.0),  # stale template color
            max_color=(1.0, 1.0, 1.0, 1.0),  # active single color
        )
        parsed = ps_parser.parse_particle_system_bytes(raw)
        self.assertEqual(parsed["emissionModule"]["emissionTailBytes"], 0)
        sc = parsed["initialModule"]["startColor"]
        self.assertEqual(sc["mode"], "Color")
        self.assertEqual(sc["minColor"], [1.0, 0.72, 0.12, 1.0])
        self.assertEqual(sc["maxColor"], [1.0, 1.0, 1.0, 1.0])
        self.assertEqual(sc["activeColor"], [1.0, 1.0, 1.0, 1.0])
        self.assertEqual(parsed["shapeModule"]["type"], "Box")
        self.assertEqual(parsed["shapeModule"]["scale"], [400.0, 200.0, 1.0])
        self.assertTrue(parsed["uvModule"]["enabled"])
        self.assertEqual(parsed["uvModule"]["tilesX"], 3)
        self.assertEqual(parsed["uvModule"]["tilesY"], 3)
        self.assertTrue(parsed["forceModule"]["enabled"])
        self.assertEqual(parsed["forceModule"]["x"]["scalar"], 5.0)
        self.assertEqual(parsed["forceModule"]["y"]["scalar"], -2.5)
        self.assertTrue(parsed["clampVelocityModule"]["enabled"])
        self.assertEqual(parsed["clampVelocityModule"]["dampen"], 0.4)
        self.assertTrue(parsed["noiseModule"]["enabled"])
        self.assertEqual(parsed["noiseModule"]["frequency"], 12.5)
        self.assertEqual(parsed["noiseModule"]["octaveCount"], 2)

    def test_zzz_emission_lod_tail_auto_detection(self) -> None:
        # Test both default LOD floats and custom [0, 0, 0, 1, 1] LOD floats
        for lod in ((0.0, 0.3, 0.6, 0.8, 1.0), (0.0, 0.0, 0.0, 1.0, 1.0)):
            raw = _build_synthetic_particle_system(zzz_tail=True, lod_floats=lod, color_mode=2)
            parsed = ps_parser.parse_particle_system_bytes(raw)
            self.assertEqual(parsed["emissionModule"]["emissionTailBytes"], 28)
            self.assertEqual(parsed["emissionModule"]["rateOverTime"]["scalar"], 25.0)
            self.assertEqual(parsed["initialModule"]["startColor"]["mode"], "TwoColors")
            self.assertEqual(len(parsed["sizeModule"]["curve"]["maxCurve"]), 2)
            self.assertEqual(parsed["noiseModule"]["frequency"], 12.5)

    def test_json_tree_input_and_cli_overwrite_guard(self) -> None:
        raw = _build_synthetic_particle_system(zzz_tail=True)
        tree_doc = {
            "tree": {
                "path": "Root",
                "components": [],
                "children": [
                    {
                        "path": "Root/VFX/Spark",
                        "components": [
                            {
                                "type": "ParticleSystem",
                                "rawBase64": base64.b64encode(raw).decode("ascii"),
                            }
                        ],
                        "children": [],
                    }
                ],
            }
        }
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            in_json = root / "dump.json"
            out_json = root / "parsed.json"
            in_json.write_text(json.dumps(tree_doc), encoding="utf-8")

            rc1 = ps_parser.main(["--input", str(in_json), "--output", str(out_json)])
            self.assertEqual(rc1, 0)
            result = json.loads(out_json.read_text(encoding="utf-8"))
            self.assertEqual(len(result), 1)
            self.assertEqual(result[0]["name"], "Root/VFX/Spark")
            self.assertEqual(
                result[0]["initialModule"]["startColor"]["activeColor"],
                [1.0, 1.0, 1.0, 1.0],
            )
            self.assertEqual(result[0]["uvModule"]["tiles"], [3, 3])

            # Default refuses overwrite
            rc2 = ps_parser.main(["--input", str(in_json), "--output", str(out_json)])
            self.assertEqual(rc2, 2)


if __name__ == "__main__":
    unittest.main()
