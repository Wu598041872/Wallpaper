<p align="center">
  <img src="assets/readme/hero-zh.gif" width="100%" alt="wallpaper — 提取、AI 超分并 1:1 还原米哈游启动器与游戏内 1080p/2K/4K 60fps 动态壁纸的 Agent Skill" />
</p>

<p align="center">
  <a href="./README.md">English</a> · <strong>简体中文</strong>
</p>

一个用于提取、AI 超分并 1:1 还原米哈游启动器（HoYoPlay）及游戏内 Unity 活动界面**无 UI 的 1080p / 2K / 4K 60fps** 动态壁纸的 Agent Skill。

## 支持提取的来源

| 来源 | 底层格式 | 输出产物 | 验证状态 |
| :--- | :--- | :--- | :--- |
| **米哈游启动器（HoYoPlay）** | Chromium 1 MiB WebM 缓存分片（`1A 45 DF A3`） | 无损 `.webm` + H.264 `.mp4` + 可选 2K/4K 60fps AI 超分 | Windows 已实测 |
| **游戏内 Unity 活动/菜单界面** | 分层 `Texture2D` PNG + `RectTransform` Prefab + `AnimationClip` 曲线 | 原始无损透明 PNG 分层素材 + 1:1 GPU 合成无缝循环 `.mp4` | **绝区零（`mhy1`）已实测**；星穹铁道与原神待实机验证 |
| **网页背景动态壁纸** | *（规划中）* | *（暂未实现）* | 后续版本计划 |

## 工作流程

<p align="center">
  <img src="assets/readme/pipeline-zh.svg" width="100%" alt="三阶段动态壁纸处理流程：Phase 0 先检测本机工具并询问缺失工具保存路径；路线 A 拼接 HoYoPlay WebM 缓存并超分；路线 B 解包 Unity .blk 分层素材，安全分离 RGB 与 Alpha 超分并经 5 区域自检后 GPU 1:1 渲染" />
</p>

### 内置确定性脚本与防翻车保护

- **零硬编码、不污染游戏目录（Phase 0）**：优先检测本机 `PATH` 与已有工具目录；缺失工具时先说明原因并**询问保存目录**再下载或编译，绝不写入游戏安装目录。
- **内置可复现脚本（`scripts/`）**：
  - `scripts/reassemble_hoyoplay_webm.py` — 扫描 HoYoPlay `Cache_Data`，支持只读列出候选（`--list`）、无写入预览（`--dry-run`）与默认防覆盖拼接。
  - `scripts/upscale_rgba_safe.py` — 自动分离 RGB 与 Alpha 通道再调用 `realesrgan-ncnn-vulkan`，并将 Alpha 以 Lanczos 放大后合并，彻底规避 Vulkan `VK_ERROR_DEVICE_LOST` 黑图崩溃，并支持 `--resume` 断点续跑。
  - `scripts/parse_unity_particle.py` — 解析 Unity 2019.4 / 绝区零 `ParticleSystem` 二进制数据（支持 `.bin`、`.b64` 与 Prefab 导出 `.json`），自动处理 `MinMaxGradient` 的 `minColor`/`maxColor` 顺序与 ZZZ Emission LOD 尾字节。
  - `scripts/compare_regions.py` — 自动测量游戏截图黑边高度，生成 5 区域 1:1 并排对比裁剪图与像素误差指标。
- **质感匹配与预览确认门禁**：按原画质感提供**零 AI 原生纹理 Catmull-Rom 2K/4K**（保留纸纹/笔触颗粒）或 **AI 超分 2K/4K**；正式渲染前先展示校验后的预览图并询问分辨率、画幅比例及是否归档完整分层素材包。

## 快速开始

### 1. 安装 Skill

#### 推荐：命令行一键安装（`npx skills`）

```bash
npx skills add Wu598041872/Wallpaper --skill wallpaper
```

或者直接发给支持安装 Skill 的 Agent：

```text
请帮我安装 wallpaper skill：https://github.com/Wu598041872/Wallpaper
```

#### 备选：手动 `git clone` + 目录联接（Windows 无需管理员权限）

```powershell
git clone https://github.com/Wu598041872/Wallpaper.git D:\Skills\wallpaper

# 使用 Junction 链接到各 Agent 技能目录（普通权限可用）
New-Item -ItemType Junction -Path "$env:USERPROFILE\.agents\skills\wallpaper" -Target "D:\Skills\wallpaper"
New-Item -ItemType Junction -Path "$env:USERPROFILE\.gemini\config\skills\wallpaper" -Target "D:\Skills\wallpaper"
New-Item -ItemType Junction -Path "$env:USERPROFILE\.claude\skills\wallpaper" -Target "D:\Skills\wallpaper"
New-Item -ItemType Junction -Path "$env:USERPROFILE\.codex\skills\wallpaper" -Target "D:\Skills\wallpaper"
```

### 2. 对话触发示例

附上启动器或游戏活动界面截图，然后发送：

```text
帮我找一下这个启动器动态壁纸在哪，提取出来并超分一个 2K 和 4K 60fps 版本。
```

```text
帮我把游戏里这个活动界面背后的动态壁纸 1:1 提取还原成无 UI 的 16:9 2K 和 4K 循环视频。
```

## 兼容范围与环境要求

- **操作系统**：**仅支持 Windows**（依赖 `%APPDATA%\miHoYo\HYP`、PowerShell 及 Real-ESRGAN / AnimeStudio Windows 构建）。
- **基础流程**：Python 3.10+、`ffmpeg`、`ffprobe`。
- **2K / 4K AI 超分**：`realesrgan-ncnn-vulkan` + 支持 Vulkan 的独立显卡。
- **游戏内 Unity `.blk` 还原**：`.NET` SDK/运行时（`Escartem/AnimeStudio` CLI）+ Python 包（`pillow`、`numpy`、`moderngl`）。

## 适用边界、数据与隐私说明

- **不适用场景**：普通静态壁纸搜索、Wallpaper Engine 创意工坊拆包、非米哈游游戏、通用视频转码，以及网页背景动态壁纸提取（尚未实现）。
- **只读访问游戏数据**：仅读取 `%APPDATA%\miHoYo\HYP` 与用户指定的游戏数据目录，绝不修改或写入任何游戏安装文件。
- **下载、覆盖与渲染均需确认**：下载开源工具前询问保存路径，默认拒绝静默覆盖已有成品文件，执行 2K/4K 正式渲染前先展示预览并等待确认。
- **零凭据、零上传**：不需要 API Key、账号或登录，也不上传任何本地文件。
- **版权声明**：仅供个人桌面壁纸与技术研究使用，游戏美术资源版权归原著作权方（米哈游 / HoYoverse）所有。

## 开发与测试

```powershell
py -3 -m unittest discover -s tests -v
```

## 许可证

[MIT](./LICENSE)
