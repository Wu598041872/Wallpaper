---
name: Wallpaper
description: >-
  Extract, AI-upscale (2K/4K 60fps), and 1:1 reconstruct dynamic wallpapers from
  HoYoverse launchers (HoYoPlay / 米哈游启动器 WebM cache) and Unity-based HoYoverse
  games (Zenless Zone Zero / Honkai: Star Rail / Genshin Impact .blk Prefabs,
  layered Texture2D PNGs, and AnimationClip curves). Portable across machines:
  checks local tools first and asks the user where to save tools before downloading.
---

# Wallpaper — HoYoverse Dynamic Wallpaper Extractor & Reconstructor

Portable, end-to-end runbook for extracting clean, UI-free dynamic wallpapers from both **HoYoPlay (米哈游启动器)** and **in-game Unity UI scenes** (e.g., *Zenless Zone Zero* `mhy1` / *Honkai: Star Rail* / *Genshin Impact* `.blk` bundles), with optional GPU AI super-resolution to 2K/4K 60fps.

---

## Phase 0: Local Tool Discovery & Setup (Required First Step)

Never hardcode machine-specific drive letters or assume tools are pre-installed. Always check what is already available on the user's machine first, and **only** fetch what the current task actually requires.

### 1. Check What Is Already Installed Locally
Check `PATH`, common tool directories, and any folder the user mentions:
- **Always needed (video verification & encoding)**: `ffmpeg`, `ffprobe`
- **Needed for AI 2K/4K upscaling**: `realesrgan-ncnn-vulkan` (plus check GPU via `nvidia-smi` / Vulkan support)
- **Needed for in-game Unity `.blk` extraction**: `AnimeStudio.CLI` (`Escartem/AnimeStudio`, supports ZZZ `mhy1`, HSR, GI) and `.NET` SDK/runtime (`dotnet --list-runtimes` / `dotnet --version`)
- **Needed for 1:1 Unity UI Prefab GPU reconstruction**: Python 3 with `pillow`, `numpy`, `moderngl`
- **Auto-detect launcher / game paths**: Check running processes (`HYP`, `ZenlessZoneZero`, `StarRail`, `YuanShen`) and `%APPDATA%\miHoYo\HYP` before asking the user for paths.

### 2. Ask Before Downloading Missing Tools
If any required tool is **not** found locally:
1. Tell the user which specific tool(s) are missing and why they are needed.
2. **Ask the user where they would like the downloaded tools to be stored** (e.g., a dedicated folder on a non-system drive such as `D:\Tools\Wallpaper` or `G:\Antigravity`)—and optionally where final wallpapers should be saved—**before downloading or compiling anything**.
3. Never install or leave large tools/temp files inside the game's install directory (which can break launcher integrity checks) or clutter the `C:` system drive without permission.

### 3. Upstream Sources for Missing Tools
Once the user confirms their `<TOOLS_DIR>`:
- **Real-ESRGAN NCNN Vulkan** (includes `realesr-animevideov3`, `realesrgan-x4plus-anime`, `realesrgan-x4plus`):
  - Download `https://github.com/xinntao/Real-ESRGAN/releases/download/v0.2.5.0/realesrgan-ncnn-vulkan-20220424-windows.zip` and extract to `<TOOLS_DIR>\realesrgan\`.
- **AnimeStudio CLI** (`Escartem/AnimeStudio`, actively maintained for ZZZ `mhy1` & HSR/GI):
  - Download `https://github.com/Escartem/AnimeStudio/archive/refs/heads/master.zip` and build `AnimeStudio.CLI\AnimeStudio.CLI.csproj` with `dotnet build -c Release`.
  - Copy the compiled `Release` output to `<TOOLS_DIR>\AnimeStudio.CLI\` and create a `run_animestudio.bat` wrapper:
    ```bat
    @echo off
    set DOTNET_ROLL_FORWARD=Major
    dotnet "%~dp0AnimeStudio.CLI.dll" %*
    ```
    *(Setting `DOTNET_ROLL_FORWARD=Major` allows a `net10.0` build to run smoothly on newer `.NET` runtimes if the exact runtime isn't installed.)*
- **FFmpeg**: Install via `winget install Gyan.FFmpeg` or download a release build into `<TOOLS_DIR>\ffmpeg\`.
- **Python GPU rendering packages** (only for Workflow B step 6): `pip install pillow numpy moderngl`.

---

## Workflow A: HoYoPlay / 米哈游启动器动态壁纸提取

Launcher dynamic backgrounds are **not** stored inside the game folder—they are cached as sequential 1 MB WebM chunks by HoYoPlay's embedded Chromium (`HYP.exe`).

### 1. Locate WebM Cache Chunks
Inspect `%APPDATA%\miHoYo\HYP\1_1\fedata\Cache\Cache_Data\`:
- Sort `f_*` files by `LastWriteTime` descending (matching when the user opened the launcher).
- Inspect the first 16 bytes of recent files: a WebM stream starts with EBML magic bytes `1A 45 DF A3`.
- Collect that starting `1,048,576`-byte chunk and all consecutive hex-named `1,048,576`-byte chunks (`f_00012a`, `f_00012b`, ...) up to and including the final smaller tail chunk (`< 1,048,576` bytes) with the same timestamp.

### 2. Reassemble & Verify
1. Concatenate the chunks in exact hex order into `<OUTPUT_DIR>\<name>_1080p60.webm`.
2. Verify zero decode errors and inspect stream metadata:
   ```powershell
   ffmpeg -v error -i output.webm -f null -
   ffprobe -v error -show_format -show_streams output.webm
   ```
3. Extract a preview frame (`-frames:v 1`) and visually verify it matches the user's screenshot.
4. Transcode a broadly compatible MP4:
   ```powershell
   ffmpeg -y -v error -i output.webm -c:v libx264 -crf 16 -preset medium -pix_fmt yuv420p -c:a aac -b:a 192k -movflags +faststart output.mp4
   ```

### 3. Optional 2K / 4K 60fps AI Upscale
1. Extract lossless frames (use `-fps_mode passthrough`; do **not** use `-vsync 0`, which FFmpeg 7+ removed):
   ```powershell
   ffmpeg -y -v error -i source.webm -fps_mode passthrough -compression_level 1 "frames_in\frame_%04d.png"
   ```
2. Upscale 2× to 4K on GPU with `realesr-animevideov3`:
   ```powershell
   "<TOOLS_DIR>\realesrgan\realesrgan-ncnn-vulkan.exe" -i frames_in -o frames_out -n realesr-animevideov3 -s 2 -f png -j 2:2:4
   ```
   *(If a 3D game is running on the GPU, lower VRAM pressure with `-t 256 -j 1:1:2`.)*
3. Encode **4K 60fps** directly from `frames_out`, and encode **2K 60fps** (`2560×1440`) by Lanczos-downscaling from the 4K AI frames (`-vf "scale=2560:1440:flags=lanczos"`) for cleaner anti-aliasing. Preserve original audio (`-map 0:v:0 -map 1:a:0 -shortest`).
4. Visually inspect a 1:1 4K crop and delete all temporary frame folders.

---

## Workflow B: 游戏内（Unity 引擎）动态壁纸提取与 1:1 还原

In-game event/menu backgrounds in HoYoverse Unity games are often **not** pre-rendered `.usm` videos—they are **real-time Unity 2D layered UI Prefabs** animated by `AnimationClip` curves.

### 1. Determine Video vs. Unity UI Prefab First
- Scan `<GameData>\Persistent\Video` and `<GameData>\StreamingAssets\Video` for recent `.usm` files and read their IVF (`DKIF`) dimensions from the first `@SFV` chunk.
- Export `UsmInfo` (`TextAsset`) from `<GameData>\Persistent\Blocks\Data\` via `AnimeStudio.CLI` to verify the complete in-game video registry.
- If no matching full-screen `.usm` video exists, proceed to Unity `.blk` extraction below.

### 2. Locate the Target `.blk` Bundles
1. Build a JSON `AssetMap` on `<GameData>\Persistent\Blocks`:
   ```powershell
   "<TOOLS_DIR>\AnimeStudio.CLI\run_animestudio.bat" "<GameData>\Persistent\Blocks" "<TEMP>\map" --game ZZZ --map_op AssetMap --map_type JSON --map_name persistent_map --silent
   ```
   *(Adjust `--game` to `ZZZ`, `SR`, or `GI` as appropriate.)*
2. If assets live in `<GameData>\StreamingAssets\Blocks` (which can have 10,000+ files), **do not scan the entire directory**. Create a temporary folder of symlinks pointing only to `.blk` files modified on/after the relevant patch date, and build an `AssetMap` filtered to `--types Texture2D --types AnimationClip --types Animator`.
3. Search the JSON maps for event/character codenames to identify:
   - The **Texture + Prefab `.blk`** (holds the layered `Texture2D` assets and root UI `GameObject`).
   - The **Animation `.blk`** (holds `*Loop`, `*FadeIn`, and sub-loop `AnimationClip`s).

### 3. Export Lossless PNG Layers & `.anim` YAML Curves
- **Textures**:
  ```powershell
  "<TOOLS_DIR>\AnimeStudio.CLI\run_animestudio.bat" "<target.blk>" "<out_dir>" --game ZZZ --names "<regex>" --types Texture2D --group_assets None --silent
  ```
  - **Windows Case-Collision Gotcha**: A `.blk` can contain both `bg` and `Bg`. Because Windows filenames and `--names` regex are case-insensitive by default, use `.NET` inline case-sensitive regex `(?-i)^Bg$` to extract exact-case textures cleanly.
- **Animation Curves**:
  ```powershell
  "<TOOLS_DIR>\AnimeStudio.CLI\run_animestudio.bat" "<anim.blk>" "<out_dir>" --game ZZZ --names "<prefix>" --types AnimationClip --export_type Convert --silent
  ```
  - **Important**: Always use `--export_type Convert` (outputs Unity `.anim` YAML). Do **not** use `--export_type JSON` on ZZZ `AnimationClip`s (fails on `ZZZACLClip.m_TransformData`).

### 4. Dump the Exact Unity Prefab Hierarchy
Because ZZZ `.blk` bundles strip TypeTrees, `Object.ToType()` returns `null` for `RectTransform` and `Image`. Build/run a lightweight C# dumper referencing `AnimeStudio.csproj` (e.g., `<TOOLS_DIR>\DumpPrefab`) that:
- Loads the target `.blk` with `AssetsManager` (`GameType.ZZZ`).
- Traverses `Transform.m_Children` from the root `GameObject` in exact back-to-front draw order.
- Reads `RectTransform`'s fixed 40-byte binary tail (`anchorMin`, `anchorMax`, `anchoredPosition`, `sizeDelta`, `pivot`) via `tr.GetRawData()`.
- Scans `MonoBehaviour` raw bytes at 4-byte alignment for known `Sprite` / `Material` `PathID`s, and reads `Graphic.m_Color` (4 floats) at byte offset `44..60`.
- Outputs a JSON scene tree with every layer's exact transforms, sprite name, and RGBA color.

### 5. AI Upscale Transparent PNG Layers to 4K (Safe RGB+Alpha Pipeline)
> [!CAUTION]
> **`realesrgan-ncnn-vulkan` RGBA Bug**: Running `realesrgan-ncnn-vulkan` directly on 4-channel RGBA PNGs while a 3D game is running on the GPU triggers `vkQueueSubmit failed -4` (`VK_ERROR_DEVICE_LOST`) and produces black images.

Always upscale transparent PNG layers by splitting RGB and Alpha:
1. Export 3-channel RGB PNGs (`im.convert('RGB')`).
2. Run `realesrgan-ncnn-vulkan.exe -n realesr-animevideov3 -s 2 -t 256 -f png -j 1:1:2` on the RGB folder.
3. Upscale each original Alpha channel 2× with Pillow `Image.Resampling.LANCZOS` (clean edges, zero halos).
4. Merge 2× RGB + 2× Alpha back into crisp 4K-native RGBA PNGs.

### 6. 1:1 GPU Scene Rendering & Visual Verification
Render the scene tree in Python using `moderngl` (OpenGL standalone context) piping raw `rgb24` frames directly to `ffmpeg`:
1. **Transform & animation math**: `M_world = M_parent @ T(lx, ly) @ R(rotZ) @ S(sx, sy)`. Apply `.anim` `m_AnchoredPosition` deltas relative to base `anchoredPosition`, evaluate float/scale curves with exact cubic Hermite splines, interpolate rotation quaternions cleanly, and use additive blending (`SRC_ALPHA, ONE`) for glow/star overlays.
2. **Always render a `t=0` 1080p preview first** and visually compare against the user's in-game screenshot before rendering full videos:
   - Hide fade-in/transition masks (`BgMask`, `MaskBlack`, `alpha=0` nodes).
   - Check viewport Y-offset (in-game Events pages often sit below a top header bar, requiring a vertical camera shift + slight `~1.015×` zoom so top/bottom edges have zero seams).
   - **Resolve stretch & corner anchors for the target aspect ratio (CRITICAL)**: Prefab `localPosition` values for corner-anchored foreground/vignette layers (e.g., `Dec/A01..A04` with `anchoredPosition=(0,0)` and `pivot` at `(0,0)/(1,0)/(0,1)/(1,1)`) are often baked against an ultrawide editor canvas (such as `3040px` wide → `localPosition.x = ±1520`). On a 16:9 `1920×1080` viewport, you **must** re-anchor BOTH **X and Y** to the actual viewport edges (`±960, ±540`), otherwise corner foreground silhouettes get pushed off-screen or shifted outward.
   - Pin stretch-anchored noise/overlay strips (`Noise/A01..A03`) to the actual `±540` viewport edge as well.
3. **Seamless loop duration**: Compute the LCM of the main loop duration and any sub-animation loops (accounting for rotational symmetry—e.g., a 20s 8-armed star repeats visually every 2.5s, so `LCM(6s, 2.5s) = 30.0s`).
4. **Render 4K (`3840×2160`) and 2K (`2560×1440`) natively at 60fps** (`libx264 -crf 16 -pix_fmt yuv420p -color_primaries bt709 -color_trc bt709 -colorspace bt709 -movflags +faststart`).
5. **Verify & clean up**: Inspect a mid-loop frame and a 1:1 4K crop, save outputs to the user's chosen output folder, and delete all temporary work folders/symlinks/intermediate frames.
