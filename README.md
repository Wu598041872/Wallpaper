<p align="center">
  <img src="assets/readme/hero.gif" width="100%" alt="wallpaper — AI agent skill for extracting, AI-upscaling, and 1:1 reconstructing HoYoverse dynamic wallpapers in 1080p/2K/4K 60fps" />
</p>

<p align="center">
  <strong>English</strong> · <a href="./README.zh-CN.md">简体中文</a>
</p>

An Agent Skill for extracting, AI-upscaling, and 1:1 reconstructing clean, UI-free **1080p / 2K / 4K 60fps** dynamic wallpapers from HoYoverse launchers and in-game Unity event screens.

## What It Extracts

| Source | Underlying Format | Output | Verification Status |
| :--- | :--- | :--- | :--- |
| **HoYoPlay / 米哈游启动器** | Chromium 1 MiB WebM cache chunks (`1A 45 DF A3`) | Lossless `.webm` + H.264 `.mp4` + optional 2K/4K 60fps AI upscale | Verified on Windows |
| **In-Game Unity Events / Menus** | Layered `Texture2D` PNGs + `RectTransform` Prefab + `AnimationClip` curves | Lossless transparent PNG layers + 1:1 GPU-composited seamless looping `.mp4` | Verified on *Zenless Zone Zero* (`mhy1`); *Honkai: Star Rail* & *Genshin Impact* pending real-machine verification |
| **Web Page Animated Backgrounds** | *(Planned)* | *(Not yet implemented)* | Planned for future release |

## How It Works

<p align="center">
  <img src="assets/readme/pipeline.svg" width="100%" alt="Dual extraction pipeline: Phase 0 checks local tools and asks where to save missing ones, Track A reassembles HoYoPlay WebM caches, Track B unpacks Unity .blk Prefabs and renders 4K 60fps seamless loops on GPU" />
</p>

### Built-In Scripts & Guardrails

- **Portable & non-intrusive (Phase 0)**: Checks local `PATH` and existing directories first. If a tool is missing, it asks where to save it before downloading or building—never modifying game directories.
- **Deterministic helper scripts (`scripts/`)**:
  - `scripts/reassemble_hoyoplay_webm.py` — Scans HoYoPlay `Cache_Data`, lists candidates (`--list`), previews (`--dry-run`), and stitches WebM chunks with overwrite protection.
  - `scripts/upscale_rgba_safe.py` — Splits RGB and Alpha before calling `realesrgan-ncnn-vulkan` and merges Lanczos-resized Alpha back, avoiding Vulkan `VK_ERROR_DEVICE_LOST` crashes and supporting `--resume`.
  - `scripts/parse_unity_particle.py` — Parses Unity 2019.4 / ZZZ `ParticleSystem` binary payloads (`.bin`, `.b64`, or Prefab dump `.json`) into structured JSON, handling `MinMaxGradient` `minColor`/`maxColor` order and ZZZ's Emission LOD tail automatically.
  - `scripts/compare_regions.py` — Measures screenshot letterbox bars and builds 5-region 1:1 side-by-side comparison crops with pixel-error metrics.
- **Fidelity & confirmation gates**: Inspects artwork texture/grain style (offering zero-AI Catmull-Rom native-texture 2K/4K alongside AI upscaling), verifies a preview frame, and asks for resolution/aspect-ratio/archive choices before running final video encoding.

## Quick Start

### 1. Install the Skill

#### Recommended: One-Line CLI (`npx skills`)

```bash
npx skills add Wu598041872/Wallpaper --skill wallpaper
```

Or ask your agent directly:

```text
请帮我安装 wallpaper skill：https://github.com/Wu598041872/Wallpaper
```

#### Alternative: Manual `git clone` + Junction (No Admin Required on Windows)

```powershell
git clone https://github.com/Wu598041872/Wallpaper.git D:\Skills\wallpaper

# Link to your agent skill directories using Junction (works without admin)
New-Item -ItemType Junction -Path "$env:USERPROFILE\.agents\skills\wallpaper" -Target "D:\Skills\wallpaper"
New-Item -ItemType Junction -Path "$env:USERPROFILE\.gemini\config\skills\wallpaper" -Target "D:\Skills\wallpaper"
New-Item -ItemType Junction -Path "$env:USERPROFILE\.claude\skills\wallpaper" -Target "D:\Skills\wallpaper"
New-Item -ItemType Junction -Path "$env:USERPROFILE\.codex\skills\wallpaper" -Target "D:\Skills\wallpaper"
```

### 2. Trigger in Chat

Attach a screenshot of the launcher or in-game event screen and prompt your agent:

```text
帮我找一下这个启动器动态壁纸在哪，提取出来并超分一个 2K 和 4K 60fps 版本。
```

```text
帮我把游戏里这个活动界面背后的动态壁纸 1:1 提取还原成无 UI 的 16:9 2K 和 4K 循环视频。
```

## Compatibility & Requirements

- **OS**: **Windows only** (uses `%APPDATA%\miHoYo\HYP`, PowerShell, and Windows builds of Real-ESRGAN / AnimeStudio).
- **All workflows**: Python 3.10+, `ffmpeg`, `ffprobe`.
- **2K / 4K AI upscaling**: `realesrgan-ncnn-vulkan` + Vulkan-capable GPU.
- **In-game Unity `.blk` reconstruction**: `.NET` SDK/runtime (`Escartem/AnimeStudio` CLI) + Python packages (`pillow`, `numpy`, `moderngl`).

## Scope, Data & Privacy Boundaries

- **When NOT to use**: Generic desktop wallpaper searches, Wallpaper Engine Workshop unpacking, non-HoYoverse games, general video transcoding, or web page background extraction (not yet implemented).
- **Local read-only access to game data**: Only reads `%APPDATA%\miHoYo\HYP` and the user-specified game data folder; never modifies or writes into game install directories.
- **Explicit confirmation before external downloads or heavy writes**: Asks for a target directory before downloading missing open-source tools from GitHub/winget, refuses silent overwrites of existing outputs, and asks before running full 2K/4K renders.
- **No credentials or telemetry**: Requires no API keys, accounts, or logins, and uploads no local files.
- **Copyright**: For personal desktop wallpaper and technical research use only. All game artwork and assets belong to their respective copyright holders (HoYoverse / miHoYo).

## Development & Verification

```powershell
py -3 -m unittest discover -s tests -v
```

## License

[MIT](./LICENSE)
