# PaperDrop

**English** · [中文](#paperdrop纸落)

A small daily wallpaper client. Choose a public wallpaper source and a time;
PaperDrop downloads, verifies and applies the image for you. No account or API key is required.

## Install and configure

### Windows 11 x64 (v0.3.6 pre-release)

Download [PaperDrop-Setup-win-x64.exe](https://github.com/PelikanM400/paperdrop/releases/download/v0.3.6/PaperDrop-Setup-win-x64.exe) from the [v0.3.6 GitHub pre-release](https://github.com/PelikanM400/paperdrop/releases/tag/v0.3.6), run it, then open **PaperDrop Preview** from the Start menu. No separate Python installation or command line is needed.

Installing does not change your wallpaper or enable a schedule. Use Settings to change it manually, or choose a daily time and confirm to enable automatic changes. You still need to choose a time and confirm after upgrading from the manual preview. If a run was missed, the same account can get a catch-up check at sign-in, no earlier than the configured time; it does not wake the PC. You can change the time or pause and resume; a pause survives restart. Uninstall removes PaperDrop's task for your account, keeps your settings and does not restore the previous wallpaper.

The installer is unsigned. If SmartScreen or your organization's policy blocks it, stop; do not turn off protections. See the [Windows guide](windows/README.md). Real scheduled runs and visible desktop results on a Windows 11 tester's PC still need verification.

### macOS and Linux (Xfce)

With Homebrew available:

```bash
brew install pelikanm400/tap/paperdrop
```

Then run `paperdrop install` from a desktop terminal to open settings. Choose a
source and time, check the settings, then apply them to enable daily changes.
Nothing is enabled before you confirm. The macOS helper is built during Brew installation.
See the [Homebrew guide](docs/homebrew.md) for requirements, migration and removal;
[pipx and other setup methods](docs/README.md) remain available.

The [Homebrew tap](https://github.com/PelikanM400/homebrew-tap) packages 0.3.5;
it is not being updated for v0.3.6.

## Everyday commands

For macOS and Linux Xfce:

| Command | Purpose |
|---|---|
| `paperdrop update` | Fetch and apply the current wallpaper now. |
| `paperdrop upgrade` | Upgrade a standard pipx installation; Brew installations show the `brew upgrade` command instead. |
| `paperdrop status` | Show the current configuration and wallpaper status. |
| `paperdrop ui` | Open settings; on first use, configure the source and daily schedule. |

Brew users upgrade with `brew upgrade pelikanm400/tap/paperdrop`. With pipx,
`paperdrop upgrade --no-ui` skips settings. Closing the browser does not stop the
local settings service; press **Ctrl+C** in its terminal to exit. Settings listen
on `127.0.0.1` only.

## About

Built by AI agents through Hermes (DeepSeek, with OpenAI Codex/GPT participation);
the owner supplies requirements, accepts the result and decides releases.
Releases require independent agent review and anonymous artifact verification.

[MIT](LICENSE). The bundled Noto Serif SC and Source Han Sans CN fonts use the SIL Open Font License.
PaperDrop includes no wallpaper images; remote image rights remain with their owners.

---

# PaperDrop（纸落）

[English](#paperdrop) · **中文**

一个小型每日壁纸客户端。选择公开图源和更换时间，纸落会自动下载、校验并设置壁纸，不需要账号或 API 密钥。

## 安装与首次设置

### Windows 11 x64（v0.3.6 预发布版）

从 [GitHub v0.3.6 预发布页](https://github.com/PelikanM400/paperdrop/releases/tag/v0.3.6)下载 [PaperDrop-Setup-win-x64.exe](https://github.com/PelikanM400/paperdrop/releases/download/v0.3.6/PaperDrop-Setup-win-x64.exe)，双击安装，再从「开始」菜单打开 **PaperDrop Preview**。不用另装 Python，也不用命令行。

安装不会更换壁纸或启用定时。可在设置页手动换图，也可选择每日时间并确认启用自动换图；从仅支持手动换图的预览版升级后，仍须选时间并确认。错过时，同一账户登录可补检，不早于设置的时间，也不唤醒电脑。时间可调整，定时可暂停或恢复；暂停后重启仍停。卸载会移除此账户的 PaperDrop 定时任务，保留配置，不恢复旧壁纸。

安装器未签名；如果 SmartScreen 或组织策略阻止运行，请停止，不要关闭防护。详见 [Windows 指南](windows/README.md)。真实定时触发与桌面显示效果仍待同事在 Windows 11 电脑上验证。

### macOS 与 Linux（Xfce）

已有 Homebrew 时运行：

```bash
brew install pelikanm400/tap/paperdrop
```

然后在桌面终端运行 `paperdrop install` 打开设置页。选择图源和时间，检查后点击应用，才会启用每日更换；确认前不自动启用。macOS 原生组件在 Brew 安装时编译，无需另行手动构建。
环境准备、旧安装迁移和卸载见 [Homebrew 指南](docs/homebrew.md)；[pipx 等安装方式](docs/README.md)继续保留。

[Homebrew tap](https://github.com/PelikanM400/homebrew-tap) 提供 0.3.5，本次不随 v0.3.6 更新。

## 常用命令

适用于 macOS 与 Linux Xfce：

| 命令 | 作用 |
|---|---|
| `paperdrop update` | 立即获取并更换壁纸。 |
| `paperdrop upgrade` | 升级标准 pipx 安装；Brew 安装版会提示使用 `brew upgrade`。 |
| `paperdrop status` | 查看当前配置和壁纸状态。 |
| `paperdrop ui` | 打开设置页；首次使用时设置图源和每日更换时间。 |

Brew 安装版用 `brew upgrade pelikanm400/tap/paperdrop` 升级。pipx 版加 `--no-ui` 可跳过升级后的网页。关闭网页不会停止本地设置服务，在原终端按 **Ctrl+C** 退出。设置页仅监听本机 `127.0.0.1`。

## 项目说明

本项目由 AI agent 构建：Hermes 会话驱动 DeepSeek，OpenAI Codex/GPT 参与部分实现与排查；作者负责需求、验收和发布决定。发布须经过独立 agent 复审和匿名制品核验。

软件采用 [MIT 许可证](LICENSE)，随包 Noto Serif SC 与思源黑体采用 SIL Open Font License。软件不附带壁纸，远程图片版权及使用许可归原权利人。
