<p align="center">
  <img src="assets/readme/hero.svg" width="100%" alt="Wallpaper — AI agent skill for extracting, AI-upscaling, and 1:1 reconstructing HoYoverse dynamic wallpapers in 2K/4K 60fps" />
</p>

An agent skill for **Antigravity**, **Claude Code**, **Codex**, and other `SKILL.md`-compatible coding agents. Give your agent a screenshot of a HoYoverse launcher background or an in-game event screen, and it extracts clean, UI-free **1080p / 2K / 4K 60fps** dynamic wallpapers.

## What It Extracts

| Source | Underlying Format | Output |
| :--- | :--- | :--- |
| **HoYoPlay / 米哈游启动器** | Chromium 1 MB WebM cache chunks (`1A 45 DF A3`) | Lossless `.webm` + H.264 `.mp4` + optional 2K/4K 60fps AI upscale |
| **In-Game Unity Events / Menus** (*Zenless Zone Zero* `mhy1`, *Honkai: Star Rail*, *Genshin Impact*) | Layered `Texture2D` PNGs + `RectTransform` Prefab + `AnimationClip` Hermite curves | All original lossless transparent PNG layers + 1:1 OpenGL-composited 2K/4K 60fps seamless looping `.mp4` |

## How It Works

<p align="center">
  <img src="assets/readme/pipeline.svg" width="100%" alt="Dual extraction pipeline: Phase 0 checks local tools and asks where to save missing ones, Track A reassembles HoYoPlay WebM caches, Track B unpacks Unity mhy1 .blk Prefabs and renders 4K 60fps seamless loops on GPU" />
</p>

### Built-In Guardrails & Hard-Won Fixes

- **Portable & non-intrusive (Phase 0)**: Checks local `PATH` and existing directories first. If a tool (`ffmpeg`, `realesrgan-ncnn-vulkan`, `AnimeStudio.CLI`) is missing, it **asks where to save it** before downloading or building—never polluting the game directory or system drive.
- **No blind full-disk scans**: Uses symlink date-filtering on `StreamingAssets\Blocks` so only recent patch `.blk` bundles are indexed instead of 10,000+ unchanged files.
- **TypeTree-stripped `mhy1` Prefab recovery**: Reads `RectTransform`'s fixed 40-byte binary tail and matches `Sprite`/`Material` `PathID`s directly from raw bytes.
- **Safe RGBA 2× AI upscaling**: Splits RGB and Alpha before calling `realesrgan-ncnn-vulkan` (`realesr-animevideov3`) and resizes Alpha via Lanczos—avoiding Vulkan `vkQueueSubmit failed -4` (`VK_ERROR_DEVICE_LOST`) crashes when a 3D game is open on the GPU.
- **Visual verification before full render**: Always renders a `t=0` preview frame to align viewport offsets and stretch-anchored corner layers against the in-game screenshot before encoding 4K/2K 60fps video.

## Quick Start

### 1. Install the Skill

#### Recommended: One-Line CLI (`npx skills`)

```bash
npx skills add Wu598041872/Wallpaper --skill Wallpaper
```

Or send this directly to any Agent that supports installing skills:

```text
请帮我安装 Wallpaper：运行 npx skills add Wu598041872/Wallpaper --skill Wallpaper
```

#### Alternative: Manual `git clone` + Symlink

Clone this repository and copy or symlink the folder into your agent's global skills directory:

```powershell
# Example: clone to a shared skills folder
git clone https://github.com/Wu598041872/Wallpaper.git D:\Skills\Wallpaper

# Antigravity
New-Item -ItemType SymbolicLink -Path "$env:USERPROFILE\.gemini\config\skills\Wallpaper" -Target "D:\Skills\Wallpaper"

# Claude Code / Codex / Cross-Agent (.agents)
New-Item -ItemType SymbolicLink -Path "$env:USERPROFILE\.claude\skills\Wallpaper" -Target "D:\Skills\Wallpaper"
New-Item -ItemType SymbolicLink -Path "$env:USERPROFILE\.codex\skills\Wallpaper" -Target "D:\Skills\Wallpaper"
New-Item -ItemType SymbolicLink -Path "$env:USERPROFILE\.agents\skills\Wallpaper" -Target "D:\Skills\Wallpaper"
```

### 2. Update the Skill

```bash
# If installed via npx skills
npx skills update

# If installed via git clone
git -C D:\Skills\Wallpaper pull
```

### 3. Trigger in Chat

Attach a screenshot of the launcher or in-game event screen and prompt your agent:

```text
帮我找一下这个启动器动态壁纸在哪，提取出来并超分一个 2K 和 4K 60fps 版本。
```

```text
帮我把游戏里这个活动界面背后的动态壁纸 1:1 提取还原成无 UI 的 16:9 2K 和 4K 循环视频。
```

## Requirements

Tools are checked locally on demand (only what the active workflow needs):

- **All workflows**: `ffmpeg`, `ffprobe`
- **2K / 4K AI upscaling**: `realesrgan-ncnn-vulkan` (Vulkan-capable GPU recommended)
- **In-game Unity `.blk` reconstruction**: `.NET` SDK/runtime (`Escartem/AnimeStudio` CLI) + Python 3 (`pillow`, `numpy`, `moderngl`)

## Notes & Disclaimer

- Most HoYoverse 2D launcher/event assets are authored at **1080p height** (`1920×1080` or `2580×1080` ultrawide). The 2K/4K outputs are produced by AI-upscaling the original lossless frames/layers before GPU compositing.
- For personal desktop wallpaper and technical research use only. All game artwork and assets belong to their respective copyright holders (HoYoverse / miHoYo).
