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
  - **Windows Case-Collision & Duplicate-Name Gotcha**: A `.blk` can contain both `bg` and `Bg` (use `.NET` inline case-sensitive regex `(?-i)^Bg$`), or two different prefabs sharing the same texture name (e.g., two `Bg` textures in one `.blk`, where `AnimeStudio.CLI` skips the second). Export duplicates by `PathID` via C# dumper, and check `AssetMap` for **cross-bundle external sprites** when an `Image` node has no matching `Sprite` inside the same `.blk`.
- **Spine 2D Character Prefabs (`.skel` + `.atlas`)**:
  - When a Prefab uses `SkeletonGraphic` / `SpineSkeletonGraphicRenderTexture`, export its `.atlas` and `.skel` `TextAsset`s alongside its atlas `Texture2D`.
  - Use the matching `EsotericSoftware/spine-runtimes` (`spine-csharp/src`, e.g., branch `4.3`) to bake 60fps deformed mesh/region vertices and triangles after warming up physics constraints for 2 loops. *(In Spine 4.3 `RegionAttachment`, `ComputeWorldVertices` and `Sequence.GetUVs` already match `[0..7]` index-for-index—do not remap UVs.)*
- **Animation Curves**:
  ```powershell
  "<TOOLS_DIR>\AnimeStudio.CLI\run_animestudio.bat" "<anim.blk>" "<out_dir>" --game ZZZ --names "<prefix>" --types AnimationClip --export_type Convert --silent
  ```
  - **Important**: Always use `--export_type Convert` (outputs Unity `.anim` YAML). Do **not** use `--export_type JSON` on ZZZ `AnimationClip`s (fails on `ZZZACLClip.m_TransformData`).

### 4. Dump the Exact Unity Prefab Hierarchy & `FadeIn.anim` End States
Because ZZZ `.blk` bundles strip TypeTrees, `Object.ToType()` returns `null` for `RectTransform` and `Image`. Build/run a lightweight C# dumper referencing `AnimeStudio.csproj` (e.g., `<TOOLS_DIR>\DumpPrefab`) that:
- Loads the target `.blk` with `AssetsManager` (`GameType.ZZZ`).
- Traverses `Transform.m_Children` from the root `GameObject` in exact back-to-front draw order.
- Reads `GameObject.m_IsActive` (the very last byte of `go.GetRawData()`).
- Reads `RectTransform`'s fixed 40-byte binary tail (`anchorMin`, `anchorMax`, `anchoredPosition`, `sizeDelta`, `pivot`) via `tr.GetRawData()`.
- Scans `MonoBehaviour` raw bytes at 4-byte alignment for known `Sprite` / `Material` `PathID`s, and reads `Graphic.m_Color` (4 floats) at byte offset `44..60`.
- Outputs a JSON scene tree with every layer's exact active state, transforms, sprite name, and RGBA color.
- **ALWAYS inspect `*FadeIn.anim` end values (not just `*Loop.anim`)**: A node that starts visible in the Prefab may be faded OUT at the end of `FadeIn.anim` (e.g., `Jewel/F01` `floatValue0: 1.0 → -0.01`, `MaskBlack` `alpha: 1 → 0`), while its replacement (`Jewel/F01 (1)`) fades IN (`alpha: 0 → 1`). Never render both simultaneously, and **never assume Additive blending** unless verified—stacking duplicate layers or forcing Additive blows out painted colors and inner linework.

### 5. AI Upscale Transparent PNG Layers to 4K (Safe RGB+Alpha Pipeline)
> [!CAUTION]
> **`realesrgan-ncnn-vulkan` RGBA Bug**: Running `realesrgan-ncnn-vulkan` directly on 4-channel RGBA PNGs while a 3D game is running on the GPU triggers `vkQueueSubmit failed -4` (`VK_ERROR_DEVICE_LOST`) and produces black images.

Always upscale transparent PNG layers by splitting RGB and Alpha:
1. Export 3-channel RGB PNGs (`im.convert('RGB')`).
2. Run `realesrgan-ncnn-vulkan.exe -n realesr-animevideov3 -s 2 -t 256 -f png -j 1:1:2` on the RGB folder.
3. Upscale each original Alpha channel 2× with Pillow `Image.Resampling.LANCZOS` (clean edges, zero halos).
4. Merge 2× RGB + 2× Alpha back into crisp 4K-native RGBA PNGs.
*(Note: Always offer a **native 1080p 60fps `1×` option without AI upscaling** as well, since some users prefer pure untouched original pixel art.)*

### 6. 1:1 GPU Scene Rendering & Mandatory Self-Verification Loop
Render the scene tree in Python using `moderngl` (OpenGL standalone context) piping raw `rgb24` frames directly to `ffmpeg`.

> [!IMPORTANT]
> **Proactive Self-Audit Rule (Do NOT wait for the user to spot visual bugs!)**
> Before presenting a preview or rendering full videos, **you MUST run an automated pixel-level & visual side-by-side self-audit against the user's in-game screenshot** and fix every discrepancy yourself:

1. **Measure exact in-game viewport & letterbox bars from the user's screenshot**:
   - Do not guess top/bottom black bar heights. Scan the middle columns of the user's screenshot for dark rows (`mean < 12`) and convert to 1080p pixels (e.g., `~102px` top/bottom bars → visible height `~876px`).
   - Check whether full-bleed 16:9 exposes unpainted bottom edges of foreground sprites (e.g., `Cow01` bottom cutoff). If so, proactively propose/render **16:9 letterbox** and/or **21:9 ultrawide** (`3440×1440` / `5120×2160`) to eliminate clipping cleanly.
2. **Generate 1:1 side-by-side comparison crops (`[game_crop | render_crop]`) across ALL 5 regions** (top-left, top-right, center, bottom-left, bottom-right) and inspect every crop with `read_file`:
   - **Runtime script scale resets**: Static Prefab scales on background layers (`BgImg` `1.20×`, `Cloud` `1.14×`) are often reset to `1.00×` at runtime by layout scripts (`MonoActivityBGSetting`). Verify landmark positions (e.g., background objects, cloud edges behind characters) against the screenshot.
   - **Per-group Y offsets (`Bg` vs `Middle` vs `Front`)**: If you apply a camera Y shift (e.g., `cam_y = -74`) to compensate `Bg` (`-66`) and `Middle` (`-74`), verify child groups under `Front` (whose `lp.y = 0`, such as `Front/Apple`)—compensate their Y by `-74` so they don't float `74px` too high!
   - **Corner-anchored foreground silhouettes (`Dec/A01..A04`)**: Use pixel-error minimization (`mean(|render - game|)`) on UI-free regions of the user's screenshot to solve the exact `(dec_x, dec_y_bot)` coordinates instead of eyeballing. Check whether top vignette layers (`A03/A04`) or vertical stripe overlays (`Front/Noise`) actually appear in-game—hide any that cause unwanted dark fog or vertical bars.
   - **Material & blend-mode check**: Compare center FX/star lines side-by-side against the screenshot; verify colors and inner details aren't washed out by wrong Additive blending or double-drawn `FadeIn` layers.
3. **Reconstruct atmosphere layers (`TV_Noise` & `LoopPar` ParticleSystems)**:
   - Real-ESRGAN smooths out original hand-painted paper grain, and Unity Prefabs often contain `Root/TV_Noise` (frosted film grain) plus `LoopPar/Star` (twinkling stars) and `LoopPar/DustPar01` (drifting film-dust specks).
   - Add a subtle static frosted film-grain shader pass (underneath letterbox bars) and seamless integer-period looping star/dust particles so the final render matches the game's live tactile feel.
4. **Seamless loop duration**: Compute the LCM of the main loop duration and any sub-animation loops (accounting for rotational symmetry—e.g., a 20s 8-armed star repeats visually every 2.5s, so `LCM(6s, 2.5s) = 30.0s`). All procedural particles must use exact integer cycles per loop duration.
5. **User Confirmation Gate Before Final Render (MANDATORY)**:
   - After passing the self-audit above, **NEVER render final videos directly without user confirmation**.
   - **Always generate and show a clean preview image** first.
   - **Always ask the user** before rendering:
     1. Which resolution(s) and aspect ratio(s) they want (e.g., native 1080p60 `1×`, 16:9 2K60 / 4K60, 21:9 ultrawide `3440×1440` / `5120×2160`).
     2. Whether they want to keep the extracted layered assets folder (`<name>_分层素材`) alongside the videos.
   - Only proceed to full video rendering **after** the user reviews the preview and confirms.
6. **Render & clean up**:
   - Render the user-confirmed resolutions at 60fps (`libx264 -crf 16 -pix_fmt yuv420p -color_primaries bt709 -color_trc bt709 -colorspace bt709 -movflags +faststart`).
   - Save final videos (and layered assets folder if requested) to the user's chosen output folder and delete all temporary work folders, symlinks, preview JPGs, and intermediate frames.
