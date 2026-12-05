# Unity VFX, Spine & Rendering Reference

Parent workflow: [SKILL.md](../SKILL.md) — Workflow B (in-game Unity dynamic wallpaper reconstruction). Read this reference when a Unity UI Prefab contains `ParticleSystem` effects, Additive/HDR glow, Spine 2D rigs (`SkeletonGraphic`), or requires custom C# extraction helpers.

## 1. Asset Integrity & `.NET` Helper Execution

- **Verify textures by `PathID`, not filename**: A single `.blk` bundle can contain colliding texture names from different scenes, and prefabs frequently reference textures stored in external `.blk` bundles. Cross-check every `Sprite` and `Material` texture `PathID` in the dumped scene tree against exported files; export colliding names by `PathID` and pull missing external `PathID`s from their source bundle before rendering.
- **Launch compiled C# helpers via `dotnet <tool>.dll`**: When running `AnimeStudio.CLI` or local C# helpers (Prefab dumpers, Spine bakers), set `DOTNET_ROLL_FORWARD=Major` and invoke `dotnet <path>.dll` rather than executing the generated `.exe` apphost directly, which can fail runtime lookup across local SDK installations.

## 2. Unity `ParticleSystem` & `Material` Verification

Never fabricate procedural light rings, streaks, or small recycled particle pools by eye when the Prefab already defines Unity `ParticleSystem` nodes. Before implementing renderer code for any particle or VFX layer, inspect the source component and bound `Material` to confirm four facts:

1. **Bound textures (including cross-bundle references)**: Resolve the exact `Texture2D` assets referenced by the active `Material` rather than assuming textures from the same folder belong to the effect.
2. **Material feature toggles**: Check boolean/keyword flags on every secondary mask, noise, or pattern slot. Unity materials often retain texture references whose feature flag is disabled (`0`); applying a disabled secondary texture causes artifacts such as rhythmic strobing or incorrect darkening.
3. **Sprite-sheet slicing (`UVModule` / `TextureSheetAnimation`)**: Check whether the emitter slices its main texture into a tile grid (`tilesX × tilesY`) and renders one cell per particle instead of drawing the full sheet as a single quad.
4. **Emission, lifetime & motion distribution**: Read emitter shape, `rateOverTime`, lifetime range, velocity/size/color ranges, over-lifetime curves, and whether `NoiseModule` is enabled. Generate independent per-spawn trajectories across the entire loop duration (wrapping lifetimes cleanly modulo loop length) rather than looping a handful of fixed particle slots.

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

## 5. Native Resolution Ceiling & Dynamic Preview Gate

- **Measure native resolution bounds**: Inspect the native pixel dimensions of the main background and full-frame layout layers before presenting the preview gate. Clearly report which target resolutions/aspect ratios fit **1× native** (no upscaling needed) and which exceed native bounds and require **AI upscaling**.
- **Gate complex motion with a single dynamic preview**: Static 5-region screenshot checks cannot catch particle density, strobing, trajectory repetition, or loop rhythm issues. When a scene contains active particles, light sweeps, or Spine motion, render one baseline-resolution dynamic preview (such as native 1080p) and get user confirmation on motion quality before batch-rendering 2K/4K or additional aspect ratios.
- **Protect existing outputs during iteration**: Every tuning or preview render must write to a distinct versioned filename and check that the target path does not already exist before invoking `ffmpeg`. Never overwrite previously delivered renders or delete existing files in the output folder without explicit user confirmation.
