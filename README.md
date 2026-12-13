<div align="center">

<img src="docs/assets/zhicun.png" alt="直存图标" width="96" height="96" />

# 直存 · Zhicun

**在电脑或手机上保存网页视频、下载直链与磁力资源、转换音视频格式。两端都能独立运行。**

[![支持平台](https://img.shields.io/badge/Platform-Windows%20x64%20%7C%20Android%2013%2B%20arm64-2563eb?style=flat-square)](#-快速上手)
[![正式版](https://img.shields.io/badge/Version-v1.0.2-4f8cff?style=flat-square)](https://github.com/bielit/zhicun/releases/latest)
[![License: GPL v3](https://img.shields.io/badge/License-GPLv3-blue.svg?style=flat-square)](LICENSE)

</div>

## 下载直存

支持 **Windows 64 位** 和 **Android 13+ 64 位（ARM64）**。点击下表链接进入最新正式版发布页，在 **Assets（附件）** 中按文件后缀选择一个包。

| 正式版下载 | 文件与大小 | 选择建议 |
| :--- | :--- | :--- |
| [Windows 轻量按需版](https://github.com/bielit/zhicun/releases/latest) | `-lite.zip` · 约 39 MB | 主要做网页视频原样直存、多线程直链或磁力下载，或电脑已有 FFmpeg |
| [Windows 完整离线版](https://github.com/bielit/zhicun/releases/latest) | `-full.zip` · 约 121 MB | 没装 FFmpeg，经常转换格式或合并高清音视频，或需要一次备齐扩展 |
| [Android 独立版](https://github.com/bielit/zhicun/releases/latest) | `.apk` · 约 66 MB | 在手机上直接下载、转换和分享，无需连接电脑 |

**没装 FFmpeg，又常做转码或高清音画合流，直接选完整离线版更省流量。** 轻量版加上在线补装的转码扩展包合计约 **153 MB**，比完整离线版多约 **32 MB**。只用磁力下载时，轻量版首次使用另装约 4.8 MB 的磁力扩展即可。

[快速上手与迁移](#-快速上手) · [使用指南](使用指南.txt) · [功能对照](#-双端与多形态一览) · [自动化接口](#-机器人与智能体轻生态) · [更新日志](CHANGELOG.md) · [隐私与合规](#-隐私承诺与合规说明)

---

## ✨ 核心功能亮点

### 🧲 磁力链接与种子下载

- 粘贴磁力链接或打开 `.torrent` 文件，按关键词或后缀筛选，勾选要下载的文件。支持按顺序优先下载、暂停与断点续传。多文件任务在成品库「磁力合集」中集中管理。
- Windows 默认直连，可在设置中改用代理。等待寻源超过 20 秒时会显示排查提示，也可运行「一键网络体检」。默认「适度回馈」，上传限速 1500 KB/s，分享比达到 1.0 或满 30 分钟后停止做种。
- Android 内置磁力模块，默认「仅在 Wi-Fi 下下载」与「下完即停」。切换到移动网络会暂停，重新连上 Wi-Fi 后续传。

### 🖥️ Windows 桌面、后台引擎与 Web 调试台

双击 `直存.exe` 打开窗口，关闭时可以退出或缩到托盘继续下载。只想在后台运行时，双击 `启动无界面引擎.cmd`。开启 Web 调试台后，可在本机浏览器查看任务、试跑链接、管理临时文件和调整自动化设置。

### 🎬 网页视频解析与原样直存

- 粘贴网页链接后查看可选画质、音轨、编码、原始格式与预计保存后缀。可用选项取决于来源提供的内容和账号权限。
- 默认勾选「不转格式，保留原文件」。单个文件已包含所需画面和声音时可直接保存。高清画质如果分开提供视频和音频，即使保留原编码，也需要 FFmpeg 合流。
- 可导入自己的浏览器登录凭证，设置系统代理或自定义代理，并测试连接。

### 🎞️ 格式转换与六套预设
- 电脑端与手机端均设有专门的**「格式转换」**页面：一次拖入或选取多个本地文件后，后台自动探测真实后缀与音视频轨：
  - **视频文件**：自动开放通用高清 MP4（支持 1080p 60fps 极速直通）、社交畅发瘦身版、高音质 MP3（320kbps）、M4A 音频提取、调色板 GIF 动图、无损重封装 6 套预设（无声视频自动置灰纯音频选项）；
  - **纯音频文件**（如 WAV、FLAC、MP3 等）：自动识别并仅展示合理音频目标格式（MP3 / M4A / 无损重封装）；
  - **不支持转换的文件**（文档、压缩包、静态图或损坏文件）：醒目标注「不支持转换」及原因，自动跳过不阻塞同批合法文件；手机端转换完成后自动释放私有临时副本，不白占存储空间。

### ⚡ 直链下载与文件整理

- Windows 可选 1–16 线程，Android 可选 1–8 线程。文件至少 1 MiB、来源支持分段请求且提供强 `ETag` 或有效的 `Last-Modified` 时，才会尝试并发下载。每段都核对版本和字节范围。
- 缺少可靠版本标记时自动使用单连接。只有弱 `ETag` 也会这样处理。此时中断后可能从头下载，避免把不同版本拼成一个文件。
- 可按后缀自动归类，收藏常用路径。Android 支持系统分享、打开磁力链接和种子文件。

### 🤖 自动化任务与临时文件

- 任务完成后返回本机成品路径与限时提取链接。同机程序可直接读取文件，其他设备可按授权提取。
- 可设置目标体积、时长、频率和并发限制。自动化任务使用独立临时区，默认按 60 分钟和 2 GB 的限制清理。需要长期保留的文件请及时另存。
- 默认只监听本机，管理员和机器人分开授权。磁力投递默认关闭，启用后仍需在电脑上选文件确认。

### 检查更新

在电脑或手机的「设置 → 关于」中查看当前版本、打开项目主页或检查更新。

---

## 📱 双端与多形态一览

| 功能模块 | Windows 64 位便携版 | Android 13+ 64 位（ARM64） | Windows 64 位后台引擎 / Web 调试台 |
| :--- | :---: | :---: | :---: |
| 获取与运行方式 | 下载 ZIP 解压双击 `直存.exe` | 下载 APK 安装 | 双击 `启动无界面引擎.cmd` |
| 网页视频解析 + 默认保留原文件 + 后缀预览 | ✅ 原生桌面界面 | ✅ 内置引擎，脱离电脑可用 | ✅ 3 动作标准接口 + Web 试跑 |
| 磁力链接 / 种子下载 + 选文件 + 一键网络体检 | ✅ 按需扩展（轻量版）/ 离线内置（完整版） | ✅ 内置磁力模块 | ✅ 可选接收待确认磁力（需桌面确认） |
| 独立「格式转换」页（自动判别音视频/不可转） | ✅ 支持多文件拖拽 | ✅ 支持系统多选文件 | ✅ 按预设与目标体积自动压瘦 |
| 多线程直链下载 + 断点续传 + 后缀归类 | ✅ 1–16 线程（默认 8） | ✅ 1–8 线程（默认 4） | ✅ 支持普通文件直链交付 |
| 任务队列三子页签 + 搜索 + 直达成品库 | ✅ 支持 | ✅ 支持 | ✅ Web 实时队列与脱敏排查 |
| 成品库独立分区（含「磁力合集」）+ 5 种排序 | ✅ 支持 | ✅ 支持 | ✅ 独立机器人临时区与自动扫地 |
| 独立「关于」页（项目地址 / 版本 / 检查更新） | ✅ 支持 | ✅ 支持 | — |
| 局域网扫码 / 6 位码双端互传 | ✅ 提供局域网服务 | ✅ 扫码配对、推任务与拉成品 | ✅ 兼容手机局域网服务 |
| 现代极简深浅主题与专属图标 | ✅ 石墨深灰 / 陶瓷白 + 深浅托盘 | ✅ 同步双色主题 + 自适应图标 | ✅ 同步双色主题（适配手机浏览器） |

---

## 🚀 快速上手

### Windows 64 位

1. 在[最新正式版](https://github.com/bielit/zhicun/releases/latest)中选一个 ZIP，完整解压到可写的文件夹，双击 `直存.exe`。
2. 粘贴链接，按内容选择「解析视频」「多线程直链下载」或「解析磁力」。确认画质、文件和保存位置后开始下载。需要扩展时按提示安装，也可在「设置 → 工具」中管理。
3. 在「任务队列」查看进度，在「成品库」打开文件或定位目录。要使用 Web 调试台，先在「设置 → 自动化与机器人」中启用，再用本机浏览器访问 [本机管理页](http://localhost:8766/admin)。

> [!WARNING]
> **卸载或清理前先备份成品。** 默认下载的视频和文件就在 `直存.exe` 同级的 `data/直存` 文件夹中。**删除整个程序目录前，务必把成品复制到程序目录之外，确认备份能打开。** 如需保留设置和任务记录，也请备份相关数据。退出窗口和托盘中的后台引擎后再清理。

### Android 13+ 64 位（ARM64）

首次使用可从[最新正式版](https://github.com/bielit/zhicun/releases/latest)下载 APK，在手机上安装并打开。可直接粘贴链接，也可从其他应用分享链接到「直存」。

> [!IMPORTANT]
> **从「拾影工坊」迁移时，请保留旧版直到新版验证完成。** 「直存」使用新的应用编号 `cn.zhicun.app`，旧版设置、登录凭证、任务队列和私有数据不会自动迁移。
>
> 1. 先备份旧版重要记录和文件，导出需要的登录凭证并妥善保管。
> 2. 安装新版「直存」，按需重新设置、导入凭证或重建任务。试下载一个文件，确认能打开成品。
> 3. 确认新版可用、旧版重要数据已备份后，再卸载「拾影工坊」。

更多操作见[使用指南](使用指南.txt)，版本变化见[更新日志](CHANGELOG.md)。

---

## 🤖 机器人与智能体轻生态

Windows 后台引擎通过 `/api/auto/v1` 提供以下接口。

1. **解析摸底**（`POST /api/auto/v1/inspect`）：只查标题、作者、时长、封面与可选画质，不下载完整视频。
2. **交付成品**（`POST /api/auto/v1/deliver`）：受理视频抓取（支持按指定 MB 自动压瘦与音频提取）或多线程普通文件直链下载，返回本机路径和限时提取链接。
3. **查进度与取消**（`GET /api/auto/v1/jobs/{id}`、`POST /api/auto/v1/jobs/{id}/cancel`）：追踪实时进度、获取成品结果或随时中止。
4. **待确认磁力投递（默认关闭）**（`POST /api/auto/v1/torrents`）：在电脑设置开启开关后，机器人可将磁力链接投递至电脑待确认队列，需在电脑上人工选文件确认后开始下载。

仓库提供两份接入示例。
- **聊天机器人对接示范**：见 [integrations/qq-bot-example/](integrations/qq-bot-example/)；
- **AI 智能体工具示范**：见 [integrations/agent-tool-example/](integrations/agent-tool-example/)。

---

<details>
<summary><b>🛠️ 开发者指南 · Windows 源码运行、打包与 Android 编译</b></summary>

以下命令均在 **Windows 64 位** 上执行。在仓库根目录打开 PowerShell，首次构建需要联网。

### 1. Windows 源码运行和便携包

首次运行使用引导脚本准备 Python 3.12、隔离环境与媒体工具。已有可用的 64 位 Python 3.12 时可复用。

```powershell
powershell.exe -NoProfile -STA -ExecutionPolicy Bypass -File .\desktop\scripts\bootstrap.ps1
```

以后可双击 `desktop\打开直存.vbs` 或 `desktop\备用启动.cmd`。需要无界面运行时，在环境准备好后执行以下命令。

```powershell
.\desktop\runtime\.venv\Scripts\python.exe -m desktop.app.main --headless --web-admin
```

构建两个 Windows 便携包可使用下列命令。只需一个版本时，将 `both` 改为 `lite` 或 `full`。

```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\desktop\scripts\package-win.ps1 -Flavor both
```

### 2. Android Debug 测试版（开发者和贡献者）

目标设备为 **Android 13+ 64 位（ARM64，最低 API 33）**。Debug 使用独立应用编号 `cn.zhicun.app.debug` 和调试签名，不需要正式签名配置。

- 安装 JDK 17.0.17。当前构建脚本固定查找系统 Program Files 下的 `Java\jdk-17.0.17`，仅设置 `JAVA_HOME` 无法覆盖脚本里的路径。
- 安装 Android SDK Platform 36 和 Build Tools 36.1.0，接受 SDK 许可。SDK 不在默认位置时，先将 `ANDROID_HOME` 指向 SDK 根目录。
- 准备 64 位 Python 3.12（含 `venv` 和 `pip`），确保 `py -3.12` 可用。首次构建需要下载解析器和 Gradle 依赖，仓库已包含 Gradle Wrapper。

干净克隆后依次运行以下命令。第一步为构建脚本提供下载解析器所用的 Python 环境。若已按上节准备好桌面环境，可跳过第一步。

```powershell
py -3.12 -m venv .\desktop\runtime\.venv
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\android\scripts\build.ps1 -Variant Debug -Abi arm64
```

测试包输出到 `android\app\build\outputs\apk\debug\app-debug.apk`。

### 3. Android Release 正式包（仅维护者）

完成上述工具和依赖准备后，维护者还须**自备原正式发布签名配置**，包括签名文件、别名及相应密码。通过本机签名配置或构建环境提供，切勿提交到仓库。脚本不会自动生成正式发布签名，缺少原签名时请使用 Debug 构建。

```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\android\scripts\build.ps1 -Variant Release -Abi arm64
```

正式包应用编号为 `cn.zhicun.app`，仅发布 ARM64。构建脚本读取根目录 `version.json`，并调用 `verify-apk.ps1` 核对原发布证书、应用编号、版本、最低 API 33 和架构等。验证通过后再发布。

</details>

---

## 📁 项目结构

```text
zhicun/
├── version.json           # 电脑端、Web 后台与安卓端唯一产品版本号真源
├── shared/                # 双端共用的解析、多线程下载、文件名清洗、安全策略与契约定义
│   ├── contracts/         # 统一任务契约、预设定义、中文错误码与局域网接口规范
│   ├── engine/            # 解析器、多线程切块下载、目标体积压瘦与工作进程
│   └── tests/             # 核心引擎与随机压力防复发自动化测试
├── desktop/               # Windows 桌面端、统一无界面后台引擎与 Web 调试管理台
│   ├── app/               # 统一引擎服务、磁力扩展与下载、更新检查、自动化护栏与桌面 UI
│   ├── deps/              # 桌面完整依赖与无界面轻量化依赖清单
│   ├── scripts/           # 环境装配、离线校验、绿色便携打包脚本与无界面快捷入口
│   └── tests/             # 桌面、磁力、更新检查、引擎与随机压力自动化测试
├── android/               # Android 独立端（Kotlin + Jetpack Compose，Android 13+ 64 位 ARM64）
│   ├── app/               # 5 页移动端界面、独立休眠磁力模块、更新检查、格式转换与扫码配对
│   └── scripts/           # 构建、验包与设备校验脚本
├── integrations/          # 聊天机器人与 AI 智能体轻量薄壳对接示范
├── docs/                  # 架构设计、版本蓝图与轻量化图标资源
├── CHANGELOG.md           # 历次公开版本更新日志
├── 使用指南.txt            # 面向日常用户的大白话全功能说明
└── LICENSE                # GNU GPLv3 开源协议全文
```

---

## 🔒 隐私承诺与合规说明

- **完全本地化**：直存不包含任何云端账号系统、统计上报、广告或第三方中转服务器；所有解析记录、任务队列与成品文件仅保存在你的本地设备。
- **凭据本地加密与只进不出**：主动导入的个人浏览器登录凭证在 Windows 与 Android 上均采用系统级本地加密保护；Web 后台对登录凭证严格执行“只进不出”，排查详情在展示与复制前均自动脱敏。
- **合规边界**：本工具仅面向合法授权与公开可访问内容的离线保存、格式整理和高速下载。**不支持、也不提供**任何 DRM 加密破解、付费墙绕过或反机器人验证绕过能力。
- **免责声明**：使用本软件时请严格遵守你所在地区的法律法规及各内容平台的服务条款，因不当使用产生的一切后果由使用者自行承担。

---

## 📄 开源协议

本项目基于 **[GNU General Public License v3.0 (GPLv3)](LICENSE)** 协议开源。

你可以自由下载、使用、学习与修改本项目的源码；如果你对本项目进行了修改并重新分发，请同样以 GPLv3 协议完整公开修改后的源代码，并保留原作者版权声明。
