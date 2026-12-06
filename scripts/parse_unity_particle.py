#!/usr/bin/env python3
"""Parse Unity 2019.4-era ParticleSystem binary payloads (including ZZZ LOD tail).

Decodes stripped-TypeTree Unity ParticleSystem raw bytes (from a .bin file,
base64 text, or a C# Prefab dump JSON containing ``rawBase64`` entries) into
structured JSON.

Key binary quirks handled explicitly:
- ``MinMaxGradient`` stores ``minColor`` BEFORE ``maxColor`` in memory; when
  ``minMaxState == 0`` (``Color`` / single-color mode), Unity renders ``maxColor``
  and ignores ``minColor`` (which often holds a stale template color).
- ``MinMaxCurve`` stores ``scalar`` (max) BEFORE ``minScalar`` (min), and
  ``Gradient`` stores ``maxGradient`` BEFORE ``minGradient``.
- ``UVModule`` (Unity 2019.4) places ``rowMode`` and ``sprites`` BEFORE
  ``flipU`` / ``flipV``.
- ``EmissionModule`` auto-detects standard Unity (0-byte tail) vs. ZZZ's
  28-byte LOD scaling tail by validating the following ``SizeModule`` header.
"""

from __future__ import annotations

import argparse
import base64
import json
import math
import struct
import sys
from pathlib import Path
from typing import Any

MIN_MAX_CURVE_MODES = {
    0: "Constant",
    1: "Curve",
    2: "TwoCurves",
    3: "TwoConstants",
}

MIN_MAX_GRADIENT_MODES = {
    0: "Color",
    1: "Gradient",
    2: "TwoColors",
    3: "TwoGradients",
    4: "RandomColor",
}

SCALING_MODES = {
    0: "Hierarchy",
    1: "Local",
    2: "Shape",
}

SHAPE_TYPES = {
    0: "Sphere",
    2: "Hemisphere",
    4: "Cone",
    5: "Box",
    6: "Mesh",
    7: "ConeShell",
    8: "ConeVolume",
    10: "Circle",
    12: "SingleSidedEdge",
    13: "MeshRenderer",
    14: "SkinnedMeshRenderer",
    15: "BoxShell",
    16: "BoxEdge",
    17: "Donut",
    18: "Rectangle",
    19: "Sprite",
    20: "SpriteRenderer",
}

UV_MODES = {0: "Grid", 1: "Sprites"}
UV_TIME_MODES = {0: "Lifetime", 1: "FPS", 2: "Speed"}
UV_ROW_MODES = {0: "Custom", 1: "Random", 2: "MeshIndex"}
ZZZ_EMISSION_TAIL_BYTES = 28


class BinaryReader:
    """Little-endian Unity binary stream reader with 4-byte alignment support."""

    def __init__(self, data: bytes, pos: int = 0) -> None:
        self.data = data
        self.pos = pos

    def remaining(self) -> int:
        return len(self.data) - self.pos

    def align4(self) -> None:
        rem = self.pos & 3
        if rem:
            self.pos += 4 - rem

    def _require(self, n: int) -> None:
        if self.pos + n > len(self.data):
            raise ValueError(
                f"Unexpected EOF: need {n} bytes at offset {self.pos}, "
                f"payload size is {len(self.data)}"
            )

    def u8(self) -> int:
        self._require(1)
        val = self.data[self.pos]
        self.pos += 1
        return val

    def boolean(self) -> bool:
        return self.u8() != 0

    def u16(self) -> int:
        self._require(2)
        val = struct.unpack_from("<H", self.data, self.pos)[0]
        self.pos += 2
        return val

    def i32(self) -> int:
        self._require(4)
        val = struct.unpack_from("<i", self.data, self.pos)[0]
        self.pos += 4
        return val

    def u32(self) -> int:
        self._require(4)
        val = struct.unpack_from("<I", self.data, self.pos)[0]
        self.pos += 4
        return val

    def i64(self) -> int:
        self._require(8)
        val = struct.unpack_from("<q", self.data, self.pos)[0]
        self.pos += 8
        return val

    def f32(self) -> float:
        self._require(4)
        val = struct.unpack_from("<f", self.data, self.pos)[0]
        self.pos += 4
        return val

    def rf32(self, digits: int = 4) -> float:
        val = self.f32()
        return round(val, digits) if math.isfinite(val) else val

    def vec2(self) -> list[float]:
        return [self.rf32(), self.rf32()]

    def vec3(self) -> list[float]:
        return [self.rf32(), self.rf32(), self.rf32()]

    def color_rgba(self) -> list[float]:
        return [self.rf32() for _ in range(4)]

    def pptr(self) -> dict[str, int]:
        return {"fileID": self.i32(), "pathID": self.i64()}

    def anim_curve(self, max_keys: int = 1024) -> list[dict[str, float]]:
        count = self.i32()
        if count < 0 or count > max_keys:
            raise ValueError(
                f"Invalid AnimationCurve key count {count} at offset {self.pos - 4}"
            )
        keyframes: list[dict[str, float]] = []
        for _ in range(count):
            t = self.rf32()
            v = self.rf32()
            in_slope = self.rf32()
            out_slope = self.rf32()
            _weighted_mode = self.i32()
            _in_weight = self.f32()
            _out_weight = self.f32()
            keyframes.append(
                {
                    "time": t,
                    "value": v,
                    "inSlope": in_slope,
                    "outSlope": out_slope,
                }
            )
        _pre_infinity = self.i32()
        _post_infinity = self.i32()
        _rotation_order = self.i32()
        return keyframes

    def min_max_curve(self) -> dict[str, Any]:
        state = self.u16()
        self.align4()
        scalar = self.rf32()
        min_scalar = self.rf32()
        max_curve = self.anim_curve()
        min_curve = self.anim_curve()
        return {
            "mode": MIN_MAX_CURVE_MODES.get(state, f"Unknown({state})"),
            "modeId": state,
            "scalar": scalar,
            "minScalar": min_scalar,
            "maxCurve": max_curve,
            "minCurve": min_curve,
        }

    def gradient(self) -> dict[str, Any]:
        keys = [self.color_rgba() for _ in range(8)]
        ctimes = [self.u16() for _ in range(8)]
        atimes = [self.u16() for _ in range(8)]
        mode = self.i32()
        num_color_keys = self.u8()
        num_alpha_keys = self.u8()
        self.align4()
        color_keys = [
            {"time": round(ctimes[i] / 65535.0, 4), "rgb": keys[i][:3]}
            for i in range(min(num_color_keys, 8))
        ]
        alpha_keys = [
            {"time": round(atimes[i] / 65535.0, 4), "alpha": keys[i][3]}
            for i in range(min(num_alpha_keys, 8))
        ]
        return {
            "mode": mode,
            "colorKeys": color_keys,
            "alphaKeys": alpha_keys,
        }

    def min_max_gradient(self) -> dict[str, Any]:
        state = self.u16()
        self.align4()
        # CRITICAL Unity layout: minColor precedes maxColor, whereas
        # maxGradient precedes minGradient. In single-color mode (state == 0),
        # Unity renders maxColor and ignores minColor.
        min_color = self.color_rgba()
        max_color = self.color_rgba()
        max_gradient = self.gradient()
        min_gradient = self.gradient()
        mode = MIN_MAX_GRADIENT_MODES.get(state, f"Unknown({state})")
        result: dict[str, Any] = {
            "mode": mode,
            "modeId": state,
            "minColor": min_color,
            "maxColor": max_color,
            "maxGradient": max_gradient,
            "minGradient": min_gradient,
        }
        if state == 0:
            result["activeColor"] = max_color
        elif state == 2:
            result["activeColorRange"] = [min_color, max_color]
        return result

    def multi_mode_parameter(self) -> dict[str, Any]:
        value = self.rf32()
        mode = self.i32()
        spread = self.rf32()
        speed = self.min_max_curve()
        return {
            "value": value,
            "mode": mode,
            "spread": spread,
            "speed": speed,
        }


def _looks_like_size_module(data: bytes, offset: int) -> bool:
    """Heuristically verify whether a valid Unity SizeModule starts at offset."""
    if offset < 0 or offset + 140 > len(data):
        return False
    enabled_word = struct.unpack_from("<I", data, offset)[0]
    if enabled_word not in (0, 1):
        return False
    # Check first MinMaxCurve header: u16 state in 0..3 + u16 zero padding
    state, pad = struct.unpack_from("<HH", data, offset + 4)
    if state not in (0, 1, 2, 3) or pad != 0:
        return False
    scalar, min_scalar = struct.unpack_from("<ff", data, offset + 8)
    if not (math.isfinite(scalar) and math.isfinite(min_scalar)):
        return False
    # Try parsing the full SizeModule (3 MinMaxCurves + separateAxes bool)
    probe = BinaryReader(data, offset + 4)
    try:
        for _ in range(3):
            c_state = probe.u16()
            if c_state not in (0, 1, 2, 3):
                return False
            probe.align4()
            s1, s2 = probe.f32(), probe.f32()
            if not (math.isfinite(s1) and math.isfinite(s2)):
                return False
            for _curve_idx in range(2):
                cnt = probe.i32()
                if cnt < 0 or cnt > 512:
                    return False
                probe._require(cnt * 28 + 12)
                probe.pos += cnt * 28
                pre, post, rot = (probe.i32(), probe.i32(), probe.i32())
                if pre not in range(0, 5) or post not in range(0, 5) or rot not in range(0, 8):
                    return False
        sep_word = probe.u32()
        if sep_word not in (0, 1):
            return False
    except ValueError:
        return False
    return True


def _detect_emission_tail(data: bytes, pos: int, mode: str) -> int:
    if mode == "standard":
        return 0
    if mode == "zzz":
        return ZZZ_EMISSION_TAIL_BYTES
    if mode != "auto":
        raise ValueError(f"Unsupported emission_tail mode: {mode!r}")

    std_ok = _looks_like_size_module(data, pos)
    zzz_ok = _looks_like_size_module(data, pos + ZZZ_EMISSION_TAIL_BYTES)
    if std_ok and not zzz_ok:
        return 0
    if zzz_ok and not std_ok:
        return ZZZ_EMISSION_TAIL_BYTES
    if zzz_ok and std_ok:
        # Tie-breaker: ZZZ tail has 4..5 LOD floats in [0.0, 1.0] ending at 1.0
        floats = struct.unpack_from("<5f", data, pos + 4)
        if all(math.isfinite(x) and 0.0 <= x <= 1.0 for x in floats) and floats[-1] == 1.0:
            return ZZZ_EMISSION_TAIL_BYTES
        return 0
    raise ValueError(
        f"Could not locate SizeModule after EmissionModule at offset {pos} "
        f"(checked +0 and +{ZZZ_EMISSION_TAIL_BYTES})"
    )


def parse_particle_system_bytes(
    raw: bytes,
    *,
    emission_tail: str = "auto",
) -> dict[str, Any]:
    """Decode a Unity 2019.4 / ZZZ ParticleSystem binary payload."""
    if len(raw) < 136:
        raise ValueError(f"ParticleSystem payload too small ({len(raw)} bytes; need >= 136)")

    r = BinaryReader(raw, 0)
    game_object = r.pptr()
    # Skip 16 bytes of Unity internal header fields between m_GameObject (0..12) and lengthInSec (28)
    r.pos = 28
    length_in_sec = r.rf32()
    simulation_speed = r.rf32()
    # Skip stopAction / culling / ringBuffer fields up to bool flags at offset 60
    r.pos = 60
    looping = r.boolean()
    prewarm = r.boolean()
    play_on_awake = r.boolean()
    use_unscaled_time = r.boolean()
    auto_random_seed = r.boolean()
    use_rigidbody = r.boolean()
    r.align4()
    start_delay = r.min_max_curve()
    move_with_transform = r.i32()
    move_with_custom_transform = r.pptr()
    scaling_mode = r.i32()
    random_seed = r.i32()

    main = {
        "gameObject": game_object,
        "lengthInSec": length_in_sec,
        "simulationSpeed": simulation_speed,
        "looping": looping,
        "prewarm": prewarm,
        "playOnAwake": play_on_awake,
        "useUnscaledTime": use_unscaled_time,
        "autoRandomSeed": auto_random_seed,
        "useRigidbodyForVelocity": use_rigidbody,
        "startDelay": start_delay,
        "moveWithTransform": move_with_transform,
        "moveWithCustomTransform": move_with_custom_transform,
        "scalingMode": SCALING_MODES.get(scaling_mode, f"Unknown({scaling_mode})"),
        "scalingModeId": scaling_mode,
        "randomSeed": random_seed,
    }

    # InitialModule
    im_enabled = r.boolean()
    r.align4()
    start_lifetime = r.min_max_curve()
    start_speed = r.min_max_curve()
    start_color = r.min_max_gradient()
    start_size = r.min_max_curve()
    start_size_y = r.min_max_curve()
    start_size_z = r.min_max_curve()
    start_rot_x = r.min_max_curve()
    start_rot_y = r.min_max_curve()
    start_rot_z = r.min_max_curve()
    flip_rotation = r.rf32()
    max_particles = r.i32()
    size_3d = r.boolean()
    rotation_3d = r.boolean()
    r.align4()
    gravity_modifier = r.min_max_curve()

    initial_module = {
        "enabled": im_enabled,
        "startLifetime": start_lifetime,
        "startSpeed": start_speed,
        "startColor": start_color,
        "startSize": start_size,
        "startSizeY": start_size_y,
        "startSizeZ": start_size_z,
        "startRotationX": start_rot_x,
        "startRotationY": start_rot_y,
        "startRotationZ": start_rot_z,
        "flipRotation": flip_rotation,
        "maxNumParticles": max_particles,
        "size3D": size_3d,
        "rotation3D": rotation_3d,
        "gravityModifier": gravity_modifier,
    }

    # ShapeModule (field-by-field; handles keyframed MultiModeParameters)
    sm_enabled = r.boolean()
    r.align4()
    sm_type = r.i32()
    sm_angle = r.rf32()
    sm_length = r.rf32()
    sm_box_thickness = r.vec3()
    sm_radius_thickness = r.rf32()
    sm_donut_radius = r.rf32()
    sm_position = r.vec3()
    sm_rotation = r.vec3()
    sm_scale = r.vec3()
    sm_placement_mode = r.i32()
    sm_mesh_mat_idx = r.i32()
    sm_mesh_spawn = r.multi_mode_parameter()
    _sm_ptrs = [r.pptr() for _ in range(5)]
    _use_mesh_mat = r.boolean()
    _use_mesh_col = r.boolean()
    sm_align_to_dir = r.boolean()
    r.align4()
    _sm_tex = r.pptr()
    _sm_clip_ch = r.i32()
    _sm_clip_thr = r.f32()
    _sm_uv_ch = r.i32()
    _sm_tex_col = r.boolean()
    _sm_tex_alp = r.boolean()
    _sm_tex_bil = r.boolean()
    r.align4()
    sm_rand_dir = r.rf32()
    sm_sph_dir = r.rf32()
    sm_rand_pos = r.rf32()
    sm_radius = r.multi_mode_parameter()
    sm_arc = r.multi_mode_parameter()

    shape_module = {
        "enabled": sm_enabled,
        "type": SHAPE_TYPES.get(sm_type, f"Unknown({sm_type})"),
        "typeId": sm_type,
        "angle": sm_angle,
        "length": sm_length,
        "boxThickness": sm_box_thickness,
        "radiusThickness": sm_radius_thickness,
        "donutRadius": sm_donut_radius,
        "position": sm_position,
        "rotation": sm_rotation,
        "scale": sm_scale,
        "placementMode": sm_placement_mode,
        "meshMaterialIndex": sm_mesh_mat_idx,
        "alignToDirection": sm_align_to_dir,
        "randomDirectionAmount": sm_rand_dir,
        "sphericalDirectionAmount": sm_sph_dir,
        "randomPositionAmount": sm_rand_pos,
        "radius": sm_radius,
        "arc": sm_arc,
    }

    # EmissionModule
    em_enabled = r.boolean()
    r.align4()
    rate_over_time = r.min_max_curve()
    rate_over_distance = r.min_max_curve()
    _legacy_burst_count = r.i32()
    burst_vec_count = r.i32()
    if burst_vec_count < 0 or burst_vec_count > 1024:
        raise ValueError(f"Invalid burst count {burst_vec_count} at offset {r.pos - 4}")
    bursts = []
    for _ in range(burst_vec_count):
        b_time = r.rf32()
        b_count = r.min_max_curve()
        b_cycles = r.u32()
        b_interval = r.rf32()
        b_prob = r.rf32()
        bursts.append(
            {
                "time": b_time,
                "count": b_count,
                "cycleCount": b_cycles,
                "repeatInterval": b_interval,
                "probability": b_prob,
            }
        )
    tail_bytes = _detect_emission_tail(raw, r.pos, emission_tail)
    lod_tail: list[float] | None = None
    if tail_bytes == ZZZ_EMISSION_TAIL_BYTES:
        lod_tail = [round(x, 4) for x in struct.unpack_from("<5f", raw, r.pos + 4)]
        r.pos += tail_bytes

    emission_module: dict[str, Any] = {
        "enabled": em_enabled,
        "rateOverTime": rate_over_time,
        "rateOverDistance": rate_over_distance,
        "bursts": bursts,
        "emissionTailBytes": tail_bytes,
    }
    if lod_tail is not None:
        emission_module["lodScaleTail"] = lod_tail

    # SizeModule
    sz_enabled = r.boolean()
    r.align4()
    sz_x = r.min_max_curve()
    sz_y = r.min_max_curve()
    sz_z = r.min_max_curve()
    sz_sep = r.boolean()
    r.align4()
    size_module = {
        "enabled": sz_enabled,
        "separateAxes": sz_sep,
        "curve": sz_x,
        "y": sz_y,
        "z": sz_z,
    }

    # RotationModule
    rot_enabled = r.boolean()
    r.align4()
    rot_x = r.min_max_curve()
    rot_y = r.min_max_curve()
    rot_z = r.min_max_curve()
    rot_sep = r.boolean()
    r.align4()
    rotation_module = {
        "enabled": rot_enabled,
        "separateAxes": rot_sep,
        "x": rot_x,
        "y": rot_y,
        "z": rot_z,
    }

    # ColorModule
    col_enabled = r.boolean()
    r.align4()
    col_grad = r.min_max_gradient()
    color_module = {
        "enabled": col_enabled,
        "gradient": col_grad,
    }

    # UVModule (Unity 2019.4 order: rowMode & sprites BEFORE flipU / flipV)
    uv_enabled = r.boolean()
    r.align4()
    uv_mode = r.i32()
    uv_time_mode = r.i32()
    uv_fps = r.rf32()
    uv_frame_over_time = r.min_max_curve()
    uv_start_frame = r.min_max_curve()
    uv_speed_range = r.vec2()
    uv_tiles_x = r.i32()
    uv_tiles_y = r.i32()
    uv_anim_type = r.i32()
    uv_row_index = r.i32()
    uv_cycles = r.rf32()
    uv_channel_mask = r.i32()
    uv_row_mode = r.i32()
    uv_sprite_count = r.i32()
    if uv_sprite_count < 0 or uv_sprite_count > 1024:
        raise ValueError(f"Invalid UVModule sprite count {uv_sprite_count} at offset {r.pos - 4}")
    uv_sprites = [r.pptr() for _ in range(uv_sprite_count)]
    uv_flip_u = r.rf32()
    uv_flip_v = r.rf32()
    uv_module = {
        "enabled": uv_enabled,
        "mode": UV_MODES.get(uv_mode, f"Unknown({uv_mode})"),
        "timeMode": UV_TIME_MODES.get(uv_time_mode, f"Unknown({uv_time_mode})"),
        "fps": uv_fps,
        "frameOverTime": uv_frame_over_time,
        "startFrame": uv_start_frame,
        "speedRange": uv_speed_range,
        "tilesX": uv_tiles_x,
        "tilesY": uv_tiles_y,
        "animationType": uv_anim_type,
        "rowIndex": uv_row_index,
        "cycles": uv_cycles,
        "uvChannelMask": uv_channel_mask,
        "rowMode": UV_ROW_MODES.get(uv_row_mode, f"Unknown({uv_row_mode})"),
        "sprites": uv_sprites,
        "flipU": uv_flip_u,
        "flipV": uv_flip_v,
    }

    # VelocityModule
    vel_enabled = r.boolean()
    r.align4()
    vel_x = r.min_max_curve()
    vel_y = r.min_max_curve()
    vel_z = r.min_max_curve()
    vel_orb_x = r.min_max_curve()
    vel_orb_y = r.min_max_curve()
    vel_orb_z = r.min_max_curve()
    vel_orb_off_x = r.min_max_curve()
    vel_orb_off_y = r.min_max_curve()
    vel_orb_off_z = r.min_max_curve()
    vel_radial = r.min_max_curve()
    vel_speed_mod = r.min_max_curve()
    vel_in_world = r.boolean()
    r.align4()
    velocity_module = {
        "enabled": vel_enabled,
        "inWorldSpace": vel_in_world,
        "x": vel_x,
        "y": vel_y,
        "z": vel_z,
        "orbitalX": vel_orb_x,
        "orbitalY": vel_orb_y,
        "orbitalZ": vel_orb_z,
        "orbitalOffsetX": vel_orb_off_x,
        "orbitalOffsetY": vel_orb_off_y,
        "orbitalOffsetZ": vel_orb_off_z,
        "radial": vel_radial,
        "speedModifier": vel_speed_mod,
    }

    # InheritVelocityModule
    iv_enabled = r.boolean()
    r.align4()
    iv_mode = r.i32()
    iv_curve = r.min_max_curve()
    inherit_velocity_module = {
        "enabled": iv_enabled,
        "mode": iv_mode,
        "curve": iv_curve,
    }

    # ForceModule
    fm_enabled = r.boolean()
    r.align4()
    fm_x = r.min_max_curve()
    fm_y = r.min_max_curve()
    fm_z = r.min_max_curve()
    fm_in_world = r.boolean()
    fm_randomize = r.boolean()
    r.align4()
    force_module = {
        "enabled": fm_enabled,
        "inWorldSpace": fm_in_world,
        "randomizePerFrame": fm_randomize,
        "x": fm_x,
        "y": fm_y,
        "z": fm_z,
    }

    # ExternalForcesModule
    ef_enabled = r.boolean()
    r.align4()
    ef_mult = r.min_max_curve()
    ef_filter = r.i32()
    ef_mask = r.u32()
    ef_count = r.i32()
    if ef_count < 0 or ef_count > 1024:
        raise ValueError(f"Invalid ExternalForces count {ef_count} at offset {r.pos - 4}")
    ef_list = [r.pptr() for _ in range(ef_count)]
    external_forces_module = {
        "enabled": ef_enabled,
        "multiplierCurve": ef_mult,
        "influenceFilter": ef_filter,
        "influenceMask": ef_mask,
        "influenceList": ef_list,
    }

    # ClampVelocityModule
    cv_enabled = r.boolean()
    r.align4()
    cv_x = r.min_max_curve()
    cv_y = r.min_max_curve()
    cv_z = r.min_max_curve()
    cv_mag = r.min_max_curve()
    cv_sep = r.boolean()
    cv_in_world = r.boolean()
    cv_mult_size = r.boolean()
    cv_mult_vel = r.boolean()
    cv_dampen = r.rf32()
    cv_drag = r.min_max_curve()
    clamp_velocity_module = {
        "enabled": cv_enabled,
        "separateAxes": cv_sep,
        "inWorldSpace": cv_in_world,
        "multiplyDragByParticleSize": cv_mult_size,
        "multiplyDragByParticleVelocity": cv_mult_vel,
        "dampen": cv_dampen,
        "x": cv_x,
        "y": cv_y,
        "z": cv_z,
        "magnitude": cv_mag,
        "drag": cv_drag,
    }

    # NoiseModule (optional if truncated before NoiseModule)
    noise_module: dict[str, Any] | None = None
    if r.remaining() >= 4:
        nm_enabled = r.boolean()
        r.align4()
        nm_sx = r.min_max_curve()
        nm_sy = r.min_max_curve()
        nm_sz = r.min_max_curve()
        nm_sep = r.boolean()
        r.align4()
        nm_freq = r.rf32()
        nm_damp = r.boolean()
        r.align4()
        nm_oct = r.i32()
        nm_oct_mult = r.rf32()
        nm_oct_scale = r.rf32()
        nm_qual = r.i32()
        nm_scroll = r.min_max_curve()
        nm_remap_x = r.min_max_curve()
        nm_remap_y = r.min_max_curve()
        nm_remap_z = r.min_max_curve()
        nm_remap_en = r.boolean()
        r.align4()
        nm_pos_amt = r.min_max_curve()
        nm_rot_amt = r.min_max_curve()
        nm_size_amt = r.min_max_curve()
        noise_module = {
            "enabled": nm_enabled,
            "separateAxes": nm_sep,
            "strength": nm_sx,
            "strengthY": nm_sy,
            "strengthZ": nm_sz,
            "frequency": nm_freq,
            "damping": nm_damp,
            "octaveCount": nm_oct,
            "octaveMultiplier": nm_oct_mult,
            "octaveScale": nm_oct_scale,
            "quality": nm_qual,
            "scrollSpeed": nm_scroll,
            "remapEnabled": nm_remap_en,
            "remap": nm_remap_x,
            "remapY": nm_remap_y,
            "remapZ": nm_remap_z,
            "positionAmount": nm_pos_amt,
            "rotationAmount": nm_rot_amt,
            "sizeAmount": nm_size_amt,
        }

    return {
        "payloadBytes": len(raw),
        "parsedBytes": r.pos,
        "main": main,
        "initialModule": initial_module,
        "shapeModule": shape_module,
        "emissionModule": emission_module,
        "sizeModule": size_module,
        "rotationModule": rotation_module,
        "colorModule": color_module,
        "uvModule": uv_module,
        "velocityModule": velocity_module,
        "inheritVelocityModule": inherit_velocity_module,
        "forceModule": force_module,
        "externalForcesModule": external_forces_module,
        "clampVelocityModule": clamp_velocity_module,
        "noiseModule": noise_module,
    }


def _compact_curve(curve: dict[str, Any]) -> dict[str, Any]:
    out: dict[str, Any] = {"mode": curve["mode"], "scalar": curve["scalar"]}
    if curve["mode"] in ("TwoConstants", "TwoCurves"):
        out["minScalar"] = curve["minScalar"]
    if curve["mode"] in ("Curve", "TwoCurves"):
        out["maxCurve"] = [[k["time"], k["value"]] for k in curve["maxCurve"]]
    if curve["mode"] == "TwoCurves":
        out["minCurve"] = [[k["time"], k["value"]] for k in curve["minCurve"]]
    return out


def _compact_gradient(grad: dict[str, Any]) -> dict[str, Any]:
    out: dict[str, Any] = {"mode": grad["mode"]}
    if grad["mode"] == "Color":
        out["activeColor"] = grad["maxColor"]
        if grad["minColor"] != grad["maxColor"]:
            out["ignoredMinColor"] = grad["minColor"]
    elif grad["mode"] == "TwoColors":
        out["minColor"] = grad["minColor"]
        out["maxColor"] = grad["maxColor"]
    elif grad["mode"] in ("Gradient", "RandomColor"):
        out["maxGradient"] = grad["maxGradient"]
    elif grad["mode"] == "TwoGradients":
        out["maxGradient"] = grad["maxGradient"]
        out["minGradient"] = grad["minGradient"]
    else:
        out["minColor"] = grad["minColor"]
        out["maxColor"] = grad["maxColor"]
    return out


def compact_particle_summary(parsed: dict[str, Any]) -> dict[str, Any]:
    """Produce a concise, human/agent-friendly view keeping active modules and key fields."""
    im = parsed["initialModule"]
    sm = parsed["shapeModule"]
    em = parsed["emissionModule"]
    summary: dict[str, Any] = {
        "payloadBytes": parsed["payloadBytes"],
        "parsedBytes": parsed["parsedBytes"],
        "main": {
            "lengthInSec": parsed["main"]["lengthInSec"],
            "simulationSpeed": parsed["main"]["simulationSpeed"],
            "looping": parsed["main"]["looping"],
            "prewarm": parsed["main"]["prewarm"],
            "playOnAwake": parsed["main"]["playOnAwake"],
            "scalingMode": parsed["main"]["scalingMode"],
            "moveWithTransform": parsed["main"]["moveWithTransform"],
        },
        "initialModule": {
            "enabled": im["enabled"],
            "maxNumParticles": im["maxNumParticles"],
            "startLifetime": _compact_curve(im["startLifetime"]),
            "startSpeed": _compact_curve(im["startSpeed"]),
            "startColor": _compact_gradient(im["startColor"]),
            "startSize": _compact_curve(im["startSize"]),
            "startRotationZ": _compact_curve(im["startRotationZ"]),
            "gravityModifier": _compact_curve(im["gravityModifier"]),
            "size3D": im["size3D"],
            "rotation3D": im["rotation3D"],
        },
        "shapeModule": (
            {
                "enabled": True,
                "type": sm["type"],
                "angle": sm["angle"],
                "length": sm["length"],
                "position": sm["position"],
                "rotation": sm["rotation"],
                "scale": sm["scale"],
                "boxThickness": sm["boxThickness"],
                "radius": sm["radius"]["value"],
                "arc": sm["arc"]["value"],
            }
            if sm["enabled"]
            else {"enabled": False}
        ),
        "emissionModule": (
            {
                "enabled": True,
                "rateOverTime": _compact_curve(em["rateOverTime"]),
                "rateOverDistance": _compact_curve(em["rateOverDistance"]),
                "bursts": [
                    {
                        "time": b["time"],
                        "count": _compact_curve(b["count"]),
                        "cycleCount": b["cycleCount"],
                        "repeatInterval": b["repeatInterval"],
                        "probability": b["probability"],
                    }
                    for b in em["bursts"]
                ],
                "emissionTailBytes": em["emissionTailBytes"],
            }
            if em["enabled"]
            else {"enabled": False, "emissionTailBytes": em["emissionTailBytes"]}
        ),
    }

    if im["size3D"]:
        summary["initialModule"]["startSizeY"] = _compact_curve(im["startSizeY"])
        summary["initialModule"]["startSizeZ"] = _compact_curve(im["startSizeZ"])
    if im["rotation3D"]:
        summary["initialModule"]["startRotationX"] = _compact_curve(im["startRotationX"])
        summary["initialModule"]["startRotationY"] = _compact_curve(im["startRotationY"])

    sz = parsed["sizeModule"]
    summary["sizeModule"] = (
        {
            "enabled": True,
            "separateAxes": sz["separateAxes"],
            "curve": _compact_curve(sz["curve"]),
            **(
                {"y": _compact_curve(sz["y"]), "z": _compact_curve(sz["z"])}
                if sz["separateAxes"]
                else {}
            ),
        }
        if sz["enabled"]
        else {"enabled": False}
    )

    rot = parsed["rotationModule"]
    summary["rotationModule"] = (
        {
            "enabled": True,
            "separateAxes": rot["separateAxes"],
            "z": _compact_curve(rot["z"]),
            **(
                {"x": _compact_curve(rot["x"]), "y": _compact_curve(rot["y"])}
                if rot["separateAxes"]
                else {}
            ),
        }
        if rot["enabled"]
        else {"enabled": False}
    )

    col = parsed["colorModule"]
    summary["colorModule"] = (
        {"enabled": True, "gradient": _compact_gradient(col["gradient"])}
        if col["enabled"]
        else {"enabled": False}
    )

    uv = parsed["uvModule"]
    summary["uvModule"] = (
        {
            "enabled": True,
            "mode": uv["mode"],
            "timeMode": uv["timeMode"],
            "fps": uv["fps"],
            "tiles": [uv["tilesX"], uv["tilesY"]],
            "animationType": uv["animationType"],
            "rowMode": uv["rowMode"],
            "rowIndex": uv["rowIndex"],
            "cycles": uv["cycles"],
            "startFrame": _compact_curve(uv["startFrame"]),
            "frameOverTime": _compact_curve(uv["frameOverTime"]),
        }
        if uv["enabled"]
        else {"enabled": False}
    )

    vel = parsed["velocityModule"]
    summary["velocityModule"] = (
        {
            "enabled": True,
            "inWorldSpace": vel["inWorldSpace"],
            "x": _compact_curve(vel["x"]),
            "y": _compact_curve(vel["y"]),
            "z": _compact_curve(vel["z"]),
            "speedModifier": _compact_curve(vel["speedModifier"]),
        }
        if vel["enabled"]
        else {"enabled": False}
    )

    iv = parsed["inheritVelocityModule"]
    summary["inheritVelocityModule"] = (
        {"enabled": True, "mode": iv["mode"], "curve": _compact_curve(iv["curve"])}
        if iv["enabled"]
        else {"enabled": False}
    )

    fm = parsed["forceModule"]
    summary["forceModule"] = (
        {
            "enabled": True,
            "inWorldSpace": fm["inWorldSpace"],
            "randomizePerFrame": fm["randomizePerFrame"],
            "x": _compact_curve(fm["x"]),
            "y": _compact_curve(fm["y"]),
            "z": _compact_curve(fm["z"]),
        }
        if fm["enabled"]
        else {"enabled": False}
    )

    ef = parsed["externalForcesModule"]
    summary["externalForcesModule"] = {"enabled": ef["enabled"]}

    cv = parsed["clampVelocityModule"]
    summary["clampVelocityModule"] = (
        {
            "enabled": True,
            "separateAxes": cv["separateAxes"],
            "inWorldSpace": cv["inWorldSpace"],
            "dampen": cv["dampen"],
            "magnitude": _compact_curve(cv["magnitude"]),
            "drag": _compact_curve(cv["drag"]),
            **(
                {
                    "x": _compact_curve(cv["x"]),
                    "y": _compact_curve(cv["y"]),
                    "z": _compact_curve(cv["z"]),
                }
                if cv["separateAxes"]
                else {}
            ),
        }
        if cv["enabled"]
        else {"enabled": False}
    )

    nm = parsed.get("noiseModule")
    if nm is None:
        summary["noiseModule"] = None
    elif nm["enabled"]:
        summary["noiseModule"] = {
            "enabled": True,
            "separateAxes": nm["separateAxes"],
            "strength": _compact_curve(nm["strength"]),
            "frequency": nm["frequency"],
            "damping": nm["damping"],
            "octaveCount": nm["octaveCount"],
            "scrollSpeed": _compact_curve(nm["scrollSpeed"]),
            "positionAmount": _compact_curve(nm["positionAmount"]),
            "rotationAmount": _compact_curve(nm["rotationAmount"]),
            "sizeAmount": _compact_curve(nm["sizeAmount"]),
        }
    else:
        summary["noiseModule"] = {"enabled": False}

    return summary


def _collect_from_tree(node: dict[str, Any], out: list[tuple[str, bytes]]) -> None:
    node_path = node.get("path") or node.get("name") or "<unnamed>"
    for comp in node.get("components", []):
        if comp.get("type") == "ParticleSystem" and comp.get("rawBase64"):
            out.append((node_path, base64.b64decode(comp["rawBase64"])))
    for child in node.get("children", []):
        if isinstance(child, dict):
            _collect_from_tree(child, out)


def extract_payloads_from_json(data: Any) -> list[tuple[str, bytes]]:
    """Find (label, raw_bytes) ParticleSystem entries inside common dump JSON formats."""
    found: list[tuple[str, bytes]] = []
    if isinstance(data, dict):
        if "rawBase64" in data:
            label = data.get("path") or data.get("name") or "<root>"
            found.append((label, base64.b64decode(data["rawBase64"])))
        if isinstance(data.get("tree"), dict):
            _collect_from_tree(data["tree"], found)
        if isinstance(data.get("particleSystems"), list):
            for idx, item in enumerate(data["particleSystems"]):
                if isinstance(item, dict) and item.get("rawBase64"):
                    label = item.get("path") or item.get("name") or f"ps_{idx}"
                    found.append((label, base64.b64decode(item["rawBase64"])))
        if "components" in data or "children" in data:
            _collect_from_tree(data, found)
    elif isinstance(data, list):
        for idx, item in enumerate(data):
            if isinstance(item, dict) and item.get("rawBase64"):
                label = item.get("path") or item.get("name") or f"ps_{idx}"
                found.append((label, base64.b64decode(item["rawBase64"])))
    return found


def parse_input_file(
    input_path: Path,
    *,
    fmt: str = "auto",
    emission_tail: str = "auto",
    full: bool = False,
) -> dict[str, Any] | list[dict[str, Any]]:
    """Load and parse a .bin, .b64, or dumped .json file."""
    resolved_fmt = fmt
    if resolved_fmt == "auto":
        suffix = input_path.suffix.lower()
        if suffix == ".json":
            resolved_fmt = "json"
        elif suffix in (".b64", ".txt"):
            resolved_fmt = "b64"
        else:
            resolved_fmt = "bin"

    if resolved_fmt == "json":
        payload = json.loads(input_path.read_text(encoding="utf-8"))
        entries = extract_payloads_from_json(payload)
        if not entries:
            raise ValueError(f"No ParticleSystem rawBase64 entries found in {input_path}")
        results = []
        for label, raw in entries:
            parsed = parse_particle_system_bytes(raw, emission_tail=emission_tail)
            view = parsed if full else compact_particle_summary(parsed)
            results.append({"name": label, **view})
        return results

    if resolved_fmt == "b64":
        raw = base64.b64decode(input_path.read_text(encoding="utf-8").strip())
    elif resolved_fmt == "bin":
        raw = input_path.read_bytes()
    else:
        raise ValueError(f"Unsupported format: {resolved_fmt!r}")

    parsed = parse_particle_system_bytes(raw, emission_tail=emission_tail)
    return parsed if full else compact_particle_summary(parsed)


def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description=(
            "Parse Unity 2019.4 / ZZZ ParticleSystem binary payloads into JSON "
            "(handles MinMaxGradient minColor/maxColor order and ZZZ Emission LOD tail)."
        )
    )
    parser.add_argument(
        "--input",
        required=True,
        type=Path,
        help="Path to raw .bin file, base64 text (.b64/.txt), or C# Prefab dump .json",
    )
    parser.add_argument(
        "--format",
        choices=("auto", "bin", "json", "b64"),
        default="auto",
        help="Input file format (default: auto by extension)",
    )
    parser.add_argument(
        "--emission-tail",
        choices=("auto", "standard", "zzz"),
        default="auto",
        help="EmissionModule tail layout: auto-detect (default), standard Unity (0B), or ZZZ (28B)",
    )
    parser.add_argument(
        "--full",
        action="store_true",
        help="Output all module fields including disabled modules and curve slopes",
    )
    parser.add_argument(
        "--output",
        type=Path,
        help="Optional JSON output file path (refuses overwrite unless --overwrite is set)",
    )
    parser.add_argument(
        "--overwrite",
        action="store_true",
        help="Allow overwriting an existing --output file",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_arg_parser().parse_args(argv)
    if args.output and args.output.exists() and not args.overwrite:
        print(
            f"Refusing to overwrite existing output file: {args.output} "
            "(pass --overwrite to replace).",
            file=sys.stderr,
        )
        return 2

    result = parse_input_file(
        args.input,
        fmt=args.format,
        emission_tail=args.emission_tail,
        full=args.full,
    )
    rendered = json.dumps(result, indent=2, ensure_ascii=False)
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(rendered + "\n", encoding="utf-8")
    else:
        print(rendered)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
