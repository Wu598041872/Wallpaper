# Unity VFX, Spine & Rendering Reference

Parent workflow: [SKILL.md](../SKILL.md) — Workflow B (in-game Unity dynamic wallpaper reconstruction). Read this reference when a Unity UI Prefab contains `ParticleSystem` effects, dynamic UI shader materials, Additive/HDR glow, Spine 2D rigs (`SkeletonGraphic`), retro/textured artwork, or requires custom C# extraction helpers.

## 1. Asset Integrity, One-Shot C# Dumpers & External `CAB` Lookup

- **Verify textures by `PathID`, not filename**: A single `.blk` bundle can contain colliding texture names from different scenes, and prefabs frequently reference textures stored in external `.blk` bundles. Cross-check every `Sprite`, `RawImage`, and `Material` texture `PathID` in the dumped scene tree against exported files; export colliding names by `PathID` and pull missing external `PathID`s from their source bundle before rendering.
- **Dump all needed fields in one C# pass**: When TypeTrees are stripped and you build a local C# helper against `AnimeStudio.csproj`, dump all scene metadata in a single run instead of recompiling repeatedly:
  - `GameObject.m_IsActive`, `Transform.m_Children` order, and `RectTransform` (`anchorMin`, `anchorMax`, `anchoredPosition`, `sizeDelta`, `pivot`, `localScale`, `localRotation`).
  - `Image` / `RawImage` / `Graphic` (`m_Color`, sprite/texture/material PPtrs) and `CanvasGroup.m_Alpha`.
  - `ParticleSystem` raw component bytes (as `rawBase64`), `ParticleSystemRenderer` (`m_Materials`, `m_Mesh`, `m_RenderMode`, `m_SortingOrder`), and `UIParticle` container hierarchy.
  - `Material` shader PPtr, floats, colors, blend factors (`_SrcBlend`/`_DstBlend` or `_SrcFactor`/`_DstFactor`), keywords, and texture slots—including `_MainTex_ST` / UV tiling parameters even when the texture `PathID == 0`.
  - External bundle table (`m_Externals` `CAB-*` names) referenced by the Prefab and its materials.
- **Launch compiled C# helpers via `dotnet <tool>.dll` with native DLLs**: Copy native decoder DLLs (such as `x64\*.dll` / `Texture2DDecoderNative.dll` from the `AnimeStudio.CLI` build output) alongside your compiled C# helper, set `DOTNET_ROLL_FORWARD=Major`, and invoke `dotnet <path>.dll` rather than executing the generated `.exe` apphost directly, which can fail runtime lookup across local SDK installations.
- **Fast cross-bundle `CAB-*` resolution**: When a Prefab or Material references an external `CAB-*` asset, search already-hit `.blk` bundles and the current patch date cohort first before touching broader directories. To avoid repeated multi-minute scans of `StreamingAssets\Blocks` across sessions, maintain an optional local cache `<TOOLS_DIR>\cab_index.json` mapping `CAB-*` names to relative `.blk` paths and modification timestamps, incrementally indexing only newly modified `.blk` files after game patches.

## 2. Unity `ParticleSystem`, Dynamic UI Shaders & `Material` Verification

Never fabricate procedural light rings, streaks, or small recycled particle pools by eye when the Prefab already defines Unity `ParticleSystem` or animated shader nodes.

- **Parse binary `ParticleSystem` payloads with the bundled script**: Run `py -3 scripts/parse_unity_particle.py --input <dump.json|raw.bin>` instead of writing ad-hoc binary parsers.
  - **Critical `MinMaxGradient` layout**: In Unity binary serialization, `minColor` precedes `maxColor` in memory (while `maxGradient` precedes `minGradient`). In single-color mode (`mode == "Color"`), Unity renders **`maxColor`** and ignores `minColor` (which often retains a stale template tint). Always use the parser's `activeColor` field, and if rendered particle colors look wrong, cross-check against real in-game screenshots—or a pixel difference of two frames captured at different timestamps—before tweaking shaders.
- Before implementing renderer code for any particle or VFX layer, verify five facts from the source components and bound `Material`s:
  1. **Bound textures (including cross-bundle references)**: Resolve the exact `Texture2D` assets referenced by the active `Material` rather than assuming textures from the same folder belong to the effect.
  2. **Material feature toggles & null materials**: Check boolean/keyword flags on every secondary mask, noise, or pattern slot. Unity materials often retain texture references whose feature flag is disabled (`0`); applying a disabled secondary texture causes artifacts such as rhythmic strobing or incorrect darkening. When a renderer's `m_Material` `PathID == 0`, inspect the default UI/particle blend behavior instead of assuming Additive.
  3. **Sprite-sheet slicing (`UVModule` / `TextureSheetAnimation`)**: Check whether the emitter slices its main texture into a tile grid (`tilesX × tilesY`) and renders one cell per particle (with `startFrame` / `frameOverTime`) instead of drawing the full sheet as a single quad.
  4. **Emission, lifetime & loop-proportional particle count**: Read emitter shape, `rateOverTime`, lifetime range, velocity/force/clamp/noise modules, and over-lifetime curves. Generate independent per-spawn trajectories across the entire loop duration (wrapping lifetimes cleanly modulo `loopDuration`). When `particleLifetime < loopDuration`, scale total spawned trajectories proportionally to `rateOverTime × loopDuration`—never cap total loop spawns to `maxNumParticles`, which is Unity's *simultaneous live* particle limit.
  5. **Non-particle dynamic UI materials & true draw order**: Inspect `RawImage` and `Image` nodes for animated flipbook, noise, scanline, or UV-scrolling shaders (`_MainTex_ST`, row/column tile counts, frame-rate/speed floats). Render `ParticleSystem` and `UIParticle` nodes at their actual Prefab `Transform.m_Children` z-order rather than forcing all VFX to the top layer.

## 3. Linear-Space Compositing & HDR Glow

Modern Unity UI scenes typically render in **Linear color space** and combine HDR color multipliers (`> 1.0`) with Additive blending (`SrcAlpha, One` or `One, One`).

- Do **not** perform Additive glow or particle blending directly inside an 8-bit sRGB framebuffer—sRGB addition washes out backgrounds and clips highlights prematurely.
- Composite in a floating-point linear FBO (for example, `RGBA16F`):
  1. Decode sRGB textures to linear light on sample.
  2. Render standard alpha-blended layers and Additive/HDR VFX layers in linear space.
  3. Apply a smooth highlight roll-off (soft tone-map shoulder above linear `1.0`) before encoding back to sRGB for video output.
- Verify glow color, falloff, and background contrast against both the user's screenshot and any reference video clip.

## 4. Spine 2D (`SkeletonGraphic`) Baking

- Export `.skel`, `.atlas`, and atlas textures together, and bake deformed vertices and UVs at the target frame rate using a `spine-csharp` runtime matching the skeleton's exported version.
- Warm up physics and transform constraints for at least 2 full animation cycles before capturing loop frames so start and end frames connect seamlessly.
- **Keep runtime UV ordering intact**: Use the exact vertex and UV ordering produced by the matched `spine-csharp` runtime APIs. Do not manually remap UV corners from older runtime assumptions; visually inspect rotated atlas regions on the first rendered frame before encoding.

## 5. Art-Style Fidelity, Native 2K/4K Sampling, Loop Integrity & Preview Gate

- **Measure native resolution bounds & inspect surface texture**: Check native pixel dimensions and 1:1 crops of key background/character layers before upscaling.
  - **Clean cel-shaded / sharp line-art**: Benefits from 2× AI upscaling (`realesr-animevideov3`) for crisp 2K/4K lines.
  - **Textured / matte / painted / grain-heavy art**: Denoising AI models can smooth away intentional paper grain, dry-brush strokes, or film speckle. For textured artwork—or whenever the user prefers exact in-game visual fidelity—offer a **zero-AI native-texture 2K/4K pipeline** matching how the game renders at high resolutions: keep 1× lossless source layers, sample them in linear space with premultiplied **Catmull-Rom / bicubic GPU filtering**, and render all particles, overlays, and procedural shaders natively at target 2K/4K resolution. If the user wants AI-sharpened contours while retaining original grain, optionally blend back edge-protected high-frequency residual texture from the 1× source.
- **Verify strict seamless looping (`0` seam error)**:
  - Before dividing a rotating element's period by `N` to shorten the LCM loop duration, verify visually that the texture actually has exact `N`-fold rotational symmetry.
  - Before final encoding, verify mathematically that `mean_abs_diff(frame(t=0), frame(t=loopDuration)) == 0` (exact boundary wrap across all curves, flipbooks, and wrapped particle tracks).
- **Gate complex motion with a single dynamic preview**: Static 5-region screenshot checks cannot catch particle density, color tint errors, strobing, trajectory repetition, or loop rhythm issues. When a scene contains active particles, light sweeps, or Spine motion, render one baseline-resolution dynamic preview (such as native 1080p) and get user confirmation on motion quality before batch-rendering 2K/4K or additional aspect ratios.
- **Protect existing outputs during iteration**: Every tuning or preview render must write to a distinct versioned filename and check that the target path does not already exist before invoking `ffmpeg`. Never overwrite previously delivered renders or delete existing files in the output folder without explicit user confirmation.
