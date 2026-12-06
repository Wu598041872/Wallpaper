---
name: wallpaper
description: 提取、AI 超分并 1:1 还原米哈游启动器（HoYoPlay）与绝区零等 Unity 游戏内动态壁纸为无 UI 的 1080p/2K/4K 60fps 视频。当用户提供启动器或游戏活动界面截图并要求提取、超分或重建动态壁纸时使用；不要用于普通静态壁纸搜索、Wallpaper Engine 拆包、非米哈游游戏或通用视频转码。
license: MIT
compatibility: Windows（PowerShell、ffmpeg/ffprobe、Python 3.10+）；AI 超分需要 realesrgan-ncnn-vulkan 与支持 Vulkan 的 GPU；游戏内 Unity .blk 还原已在绝区零（mhy1）实测，星穹铁道与原神待实机验证；暂不支持网页背景动态壁纸提取。
metadata:
  version: "0.4.0"
---

# wallpaper — HoYoverse Dynamic Wallpaper Extractor & Reconstructor

Extract clean, UI-free dynamic wallpapers from **HoYoPlay (米哈游启动器)** and **in-game Unity UI scenes** (verified on *Zenless Zone Zero* `mhy1`; *Honkai: Star Rail* / *Genshin Impact* follow the same pipeline with per-game binary verification), with optional GPU AI super-resolution to 2K/4K 60fps.

## Phase 0: Local Tool Discovery & Setup (Required First Step)

Never hardcode machine-specific drive letters or assume tools are pre-installed. Check what is already available locally first, and **only** fetch what the active workflow needs.

### 1. Check What Is Already Installed Locally
Check `PATH`, common tool folders, and any directory the user mentions:
- **All workflows**: `ffmpeg`, `ffprobe`, Python 3.10+ (`py -3 --version`)
- **AI 2K/4K upscaling**: `realesrgan-ncnn-vulkan` (verify Vulkan GPU availability)
- **In-game Unity `.blk` extraction**: `AnimeStudio.CLI` (`Escartem/AnimeStudio`) and `.NET` SDK/runtime (`dotnet --list-runtimes`)
- **1:1 Unity UI Prefab GPU reconstruction**: Python packages `pillow`, `numpy`, `moderngl`
- **Auto-detect paths**: Check running processes (`HYP`, `ZenlessZoneZero`, `StarRail`, `YuanShen`) and `%APPDATA%\miHoYo\HYP` before asking the user for game paths.

### 2. Ask Before Downloading or Overwriting
- If any required tool is missing, list the exact missing tool(s) and **ask the user where to store them** (e.g., `D:\Tools\wallpaper`)—and optionally where final outputs should be saved—before downloading or building anything.
- Never place tools or temp files inside a game install directory (breaks integrity checks) or write to `C:` without permission.
- **No silent overwrites**: Never pass `-y` to `ffmpeg` or overwrite existing output files (including inside Python/GPU render scripts) without explicit user confirmation; iterative tuning builds must use distinct versioned filenames, and cleanup may remove only temporary scratch folders—never existing renders in the output directory.
- **Failure recovery**: If upscaling or rendering fails mid-way, keep intermediate folders (extracted frames, split RGB layers, dumped JSON), report which step stopped, and resume from the last completed artifact instead of restarting from scratch.

### 3. Upstream Sources for Missing Tools
After the user confirms `<TOOLS_DIR>`:
- **Real-ESRGAN NCNN Vulkan**: Download `https://github.com/xinntao/Real-ESRGAN/releases/download/v0.2.5.0/realesrgan-ncnn-vulkan-20220424-windows.zip` and extract to `<TOOLS_DIR>\realesrgan\`.
- **AnimeStudio CLI**: Download `https://github.com/Escartem/AnimeStudio/archive/refs/heads/master.zip`, build `AnimeStudio.CLI\AnimeStudio.CLI.csproj` with `dotnet build -c Release`, copy the `Release` output to `<TOOLS_DIR>\AnimeStudio.CLI\`, and add `run_animestudio.bat` with `set DOTNET_ROLL_FORWARD=Major` before `dotnet "%~dp0AnimeStudio.CLI.dll" %*`. *(If upstream `master` fails to compile on the local SDK, report the error and ask the user before switching SDK/branch.)*
- **FFmpeg**: `winget install Gyan.FFmpeg` or extract a release build into `<TOOLS_DIR>\ffmpeg\`.
- **Python GPU packages** (Workflow B only): `pip install pillow numpy moderngl`.

---

## Workflow A: HoYoPlay / 米哈游启动器动态壁纸提取

Launcher backgrounds are cached by HoYoPlay's embedded Chromium (`HYP.exe`) as sequential 1 MiB WebM chunks under `%APPDATA%\miHoYo\HYP\1_1\fedata\Cache\Cache_Data\`.

### 1. Inspect & Reassemble with Script
1. List candidate streams (read-only) using the bundled script:
   ```powershell
   py -3 scripts/reassemble_hoyoplay_webm.py --list
   ```
2. Preview the selected candidate (`--dry-run`), then stitch without overwriting existing files:
   ```powershell
   py -3 scripts/reassemble_hoyoplay_webm.py --index 0 --output "<OUTPUT_DIR>\<name>_1080p60.webm" --dry-run
   py -3 scripts/reassemble_hoyoplay_webm.py --index 0 --output "<OUTPUT_DIR>\<name>_1080p60.webm"
   ```
3. Verify zero decode errors and inspect stream metadata:
   ```powershell
   ffmpeg -v error -i "<output.webm>" -f null -
   ffprobe -v error -show_format -show_streams "<output.webm>"
   ```
4. Extract a preview frame (`-frames:v 1`) and confirm with the host's image viewer that it matches the user's screenshot.

### 2. User Confirmation Gate Before Encoding / AI Upscaling
Before running H.264 transcoding or heavy GPU upscaling, show the preview frame and ask the user:
1. Whether they want native 1080p MP4 only, or also 2K/4K 60fps AI upscaling.
2. Whether to keep the original `.webm` alongside `.mp4`.

### 3. Transcode & Optional 2K / 4K 60fps AI Upscale
- **Native MP4** (refuses overwrite via `-n`):
  ```powershell
  ffmpeg -n -v error -i "<output.webm>" -c:v libx264 -crf 16 -preset medium -pix_fmt yuv420p -c:a aac -b:a 192k -movflags +faststart "<output.mp4>"
  ```
- **AI Upscale** (only if user confirmed):
  1. Extract lossless frames using `-fps_mode passthrough` (do **not** use `-vsync 0`, removed in FFmpeg 7+).
  2. Run `realesrgan-ncnn-vulkan.exe -i frames_in -o frames_out -n realesr-animevideov3 -s 2 -f png -j 2:2:4` (lower to `-t 256 -j 1:1:2` if a 3D game is open).
  3. Encode 4K 60fps directly from `frames_out`, and 2K 60fps (`2560×1440`) via Lanczos downscale from 4K (`-vf "scale=2560:1440:flags=lanczos"`), preserving audio (`-map 0:v:0 -map 1:a:0 -shortest`).
  4. Visually inspect a 1:1 4K crop, then remove temporary frame folders only after outputs are verified.

---

## Workflow B: 游戏内（Unity 引擎）动态壁纸提取与 1:1 还原

> [!NOTE]
> Binary Prefab parsing below is verified on **Zenless Zone Zero (`mhy1`)**. For *Honkai: Star Rail* (`SR`) or *Genshin Impact* (`GI`), inspect the exported TypeTree / raw bytes first instead of assuming identical byte offsets. When a scene includes `ParticleSystem` VFX, Additive/HDR glow, Spine 2D rigs, or custom C# helpers, read [references/unity-vfx-and-rendering.md](references/unity-vfx-and-rendering.md) before writing renderer code.

### 1. Confirm Video vs. Unity UI Prefab First
- Check `<GameData>\Persistent\Video` and `<GameData>\StreamingAssets\Video` for recent `.usm` files, and export `UsmInfo` (`TextAsset`) from `<GameData>\Persistent\Blocks\Data\` via `AnimeStudio.CLI`.
- If no matching full-screen `.usm` exists, proceed to `.blk` Prefab extraction below.

### 2. Locate Target `.blk` Bundles Without Full-Disk Scans
1. Build a JSON `AssetMap` on `<GameData>\Persistent\Blocks` (`--game ZZZ|SR|GI --map_op AssetMap --map_type JSON --silent`).
2. If assets live in `<GameData>\StreamingAssets\Blocks` (10,000+ files), **never scan the whole folder**. Stage only `.blk` files modified on/after the relevant patch date into a temp folder using **same-volume hardlinks** (`New-Item -ItemType HardLink`, works without admin) or targeted copies, then build an `AssetMap` filtered to `--types Texture2D --types AnimationClip --types Animator`.
3. Search the JSON map for the event/character codename to identify the **Texture/Prefab `.blk`** and **Animation `.blk`**.

### 3. Export Lossless PNG Layers & `.anim` YAML Curves
- **Always filter shared bundles with `--names "<regex>"`**: Never dump an entire `.blk` unfiltered when it contains unrelated scenes or hundreds of animation clips; filter by the target scene/effect prefix regex first.
- **Textures**: Export with `--types Texture2D --group_assets None --silent`.
  - Guard against Windows case-collisions (use `.NET` inline case-sensitive regex `(?-i)^Name$`), duplicate texture names inside one `.blk` (export by `PathID`), and cross-bundle external sprites referenced from another `.blk`.
- **Spine 2D Prefabs (`.skel` + `.atlas`)**: If the Prefab uses `SkeletonGraphic`, export `.atlas`, `.skel`, and atlas `Texture2D`, then bake 60fps deformed vertices using the matching `spine-csharp` runtime after warming up physics constraints for 2 loops.
- **Animation Curves**: Always use `--export_type Convert` (Unity `.anim` YAML) with `--names "<regex>"`. Do **not** use `--export_type JSON` on ZZZ `AnimationClip`s (`ZZZACLClip` fails JSON serialization).

### 4. Dump Unity Prefab Hierarchy & Entry/FadeIn End States
When TypeTrees are stripped (`Object.ToType()` returns `null`), run a single full-field C# dumper against `AnimeStudio.csproj` (copying `x64\*.dll` and launching via `dotnet <tool>.dll`; see [references/unity-vfx-and-rendering.md](references/unity-vfx-and-rendering.md) §1 for the full field checklist and `CAB-*` lookup):
- Export a JSON scene tree in back-to-front `Transform.m_Children` order including `GameObject.m_IsActive`, `RectTransform` layout fields (`anchorMin`, `anchorMax`, `anchoredPosition`, `sizeDelta`, `pivot`), `Sprite`/`Material`/`Texture` `PathID` references, `Graphic.m_Color`, and raw `ParticleSystem` bytes.
- **Inspect entry/FadeIn clips alongside Loop clips**: Nodes visible in the static Prefab may fade out during entry while replacement layers fade in. Never stack mutually exclusive fade layers simultaneously, and verify blend modes against the in-game screenshot instead of assuming Additive blending.

### 5. Art-Style Texture Check & Safe RGB+Alpha AI Upscaling
Before running AI upscaling, inspect 1:1 crops of raw layers to match the artwork style:
- **Clean cel-shaded / sharp line-art**: Upscale layers 2× with the bundled RGB+Alpha split/merge script (supports `--dry-run` and `--resume`):
  > [!CAUTION]
  > Passing 4-channel RGBA PNGs directly to `realesrgan-ncnn-vulkan` while a GPU workload is active can trigger `vkQueueSubmit failed -4` (`VK_ERROR_DEVICE_LOST`) and black outputs.
  ```powershell
  py -3 scripts/upscale_rgba_safe.py --input-dir "<raw_layers>" --output-dir "<upscaled_layers>" --realesrgan "<TOOLS_DIR>\realesrgan\realesrgan-ncnn-vulkan.exe" --resume --clean-temp
  ```
- **Textured / retro grain / matte-painted art**: AI denoising can flatten intentional surface grain. Offer a **zero-AI native-texture 2K/4K path** (1× lossless art with premultiplied Catmull-Rom/bicubic GPU sampling + target-resolution real-time VFX, matching in-game 4K rendering; see [references/unity-vfx-and-rendering.md](references/unity-vfx-and-rendering.md) §5), alongside **native 1080p 60fps `1×`** and optional AI 2K/4K.

### 6. 1:1 GPU Scene Rendering, Self-Audit & Confirmation Gate
Render the scene tree in Python with `moderngl` piping raw `rgb24` frames to `ffmpeg`.

1. **Automated Letterbox & 5-Region Self-Audit** (before showing a preview to the user):
   Run the bundled audit script against the user's in-game screenshot:
   ```powershell
   py -3 scripts/compare_regions.py --reference "<screenshot.png>" --render "<preview.png>" --output-dir "<audit_dir>"
   ```
   Use the host's image viewer to inspect all 5 side-by-side crops (`top_left`, `top_right`, `center`, `bottom_left`, `bottom_right`) and resolve discrepancies before presenting the preview:
   - **Viewport & aspect ratio**: Match measured letterbox bars; if full-bleed 16:9 exposes unpainted foreground edges, proactively offer letterboxed 16:9 or 21:9 ultrawide.
   - **Runtime layout overrides**: Check whether runtime scripts reset static Prefab scales or apply group-level camera/anchor offsets inconsistently across background, midground, and foreground parent groups; compensate child groups consistently.
   - **Corner/edge overlays & blend modes**: Align edge-anchored layers by minimizing pixel error on UI-free regions, hide inactive vignette/mask overlays absent from the screenshot, and verify glow/FX colors are not blown out.
   - **VFX, particles & strict seamless looping**: Never invent procedural particles/glow or tiny repeating slot loops by eye—parse binary `ParticleSystem` data with `py -3 scripts/parse_unity_particle.py --input <dump.json>`, verify `Material`/shader flags, and composite Additive/HDR VFX in linear space per [references/unity-vfx-and-rendering.md](references/unity-vfx-and-rendering.md). Compute loop duration from verified repeat periods and assert exact `t=0` vs `t=loop_dur` zero-diff wrap before final encoding.
2. **Mandatory User Confirmation Gate**:
   - Show the verified preview frame first—**never** batch-render final videos before confirmation.
   - Report the native pixel dimensions of key full-frame layers, state which resolutions/aspect ratios fit **1× native** versus **zero-AI native-texture 2K/4K** or **AI-upscaled 2K/4K**, and ask which outputs to render and whether to keep the layered source kit.
   - If the scene includes active particles, light sweeps, or Spine motion, deliver **one baseline-resolution dynamic preview** (e.g., native 1080p) for motion confirmation before batch-rendering higher resolutions or additional aspect ratios.
3. **Final Render, Reusable Asset Archive & Cleanup**:
   - Render confirmed outputs to non-overwriting filenames at 60fps (`libx264 -crf 16 -pix_fmt yuv420p -color_primaries bt709 -color_trc bt709 -colorspace bt709 -movflags +faststart`; pre-check target paths and refuse silent overwrite).
   - **Optional reusable layered archive**: If the user chose to keep layered assets, also organize cross-bundle VFX textures, `.anim` clips, dumped Prefab/Material/Particle JSON configs, and a relative-path standalone render script into clean subfolders inside the layered asset folder so future re-renders need no re-unpacking.
   - Delete only temporary work folders, hardlinks, audit crops, and intermediate frames after final outputs pass verification—never delete prior renders in the user's output folder without explicit confirmation.
