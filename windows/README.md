# PaperDrop on Windows 11 x64 / Windows 11 x64 安装指南

**v0.3.6 GitHub pre-release / GitHub 预发布版** · [中文](#安装与使用) · [English](#install-and-use)

## Install and use

1. Download [PaperDrop-Setup-win-x64.exe](https://github.com/PelikanM400/paperdrop/releases/download/v0.3.6/PaperDrop-Setup-win-x64.exe) from the [v0.3.6 release page](https://github.com/PelikanM400/paperdrop/releases/tag/v0.3.6). If the release or asset is not listed yet, wait for publication. Run the installer for your own Windows account. It bundles its runtime and does not require administrator access, a separate Python installation or a command line.
2. The installer is **unsigned**. If SmartScreen or your organization's policy blocks it, stop and check with your IT team or the release maintainer. Do not turn off protections or change policy to install it.
3. Open the **PaperDrop Preview** entry in the **Start** menu. Settings open in your default browser and run locally. Choose and check a public wallpaper manifest; confirm before saving. To change the wallpaper now, use the manual update action and confirm, then check the actual Windows desktop.
4. For daily changes, choose a time and explicitly confirm to enable the schedule. Installing does not change your wallpaper or enable any scheduled task. An upgrade from the manual-only Windows preview keeps your settings but does not turn on scheduling: you still need to choose a time and confirm.

### Schedule and uninstall

- PaperDrop runs the daily task in your Windows account. If the scheduled check was missed, signing in to **the same account** can trigger a catch-up check, but not before the configured time. PaperDrop does not wake your PC. A check need not change the desktop if the current wallpaper is already up to date.
- To change the daily time, edit it in Settings and confirm. Pause or resume the schedule there as well. A paused schedule stays paused after a restart; resume it explicitly to run automatically again. Manual updates are still available.
- Use **Exit settings** in the page before closing the browser tab. To uninstall, open **Settings → Apps → Installed apps**, find **PaperDrop Preview**, then select **Uninstall**. This removes the app, its Start menu entry and its scheduled task for your account. It keeps your PaperDrop configuration and does not restore the previous wallpaper. To change the wallpaper yourself, use **Settings → Personalization → Background**.

## 安装与使用

1. 从 [GitHub v0.3.6 发布页](https://github.com/PelikanM400/paperdrop/releases/tag/v0.3.6)下载 [PaperDrop-Setup-win-x64.exe](https://github.com/PelikanM400/paperdrop/releases/download/v0.3.6/PaperDrop-Setup-win-x64.exe)。如果发布页或附件尚未出现，请等正式公开后再下载。双击安装到当前 Windows 账户；安装器自带运行环境，不需要管理员权限、另装 Python 或运行命令行。
2. 安装器**未签名**。如果 SmartScreen 或组织策略阻止运行，请停止并联系 IT 或发布负责人，不要为了安装而关闭防护或更改组织策略。
3. 在「开始」菜单打开 **PaperDrop Preview**；本机设置页会在默认浏览器打开。选择公开壁纸清单，先检查，再确认保存。如需立即换图，在设置页发起并确认手动换图，然后查看 Windows 桌面是否真的换了图。
4. 需要每日换图时，在设置页选择时间并确认启用。安装不会更换壁纸，也不会启用任何定时任务。从仅支持手动换图的 Windows 预览版升级会保留配置，但不会自动开启定时；仍须选时间并确认。

### 定时与卸载

- 每日任务以当前 Windows 账户运行。错过当日定时检查时，由**同一账户**登录可触发补检，不会早于设置的时间。PaperDrop 不会唤醒电脑。如果桌面已是当天的壁纸，检查不一定会换图。
- 在设置页改时间并确认，也可暂停或恢复定时。重启后仍保持暂停，须主动恢复才会再自动执行。暂停时仍可手动换图。
- 在网页点「退出设置」再关闭网页。卸载时打开「设置 → 应用 → 已安装的应用」，找到 **PaperDrop Preview** 后选择「卸载」。这会移除程序、开始菜单入口和此账户的 PaperDrop 定时任务，保留用户配置，不会恢复旧壁纸。若要自行换回，请到「设置 → 个性化 → 背景」选择原来的图片。

## Windows 11 acceptance / 真机验收

Windows installer CI has verified the v0.3.6 candidate on the Windows Server runner, including installation, reinstallation, the task lifecycle and uninstallation; see the [specific run](https://github.com/PelikanM400/paperdrop/actions/runs/51917361948/tree/532f629da49c71151028a4bb60058ce8018d17b4). The older manual-preview build does not verify this release. The following checks on an interactive Windows 11 x64 PC remain pending, including a real daily trigger and a visible desktop change. CI on a Windows Server runner does not establish these results or policy compatibility.

v0.3.6 候选已在 Windows Server 运行器通过安装、重装、定时任务生命周期和卸载验证，见[本次运行记录](https://github.com/PelikanM400/paperdrop/actions/runs/51917361948/tree/532f629da49c71151028a4bb60058ce8018d17b4)。旧手动预览的构建不能验证这版。以下 Windows 11 x64 真机项目仍待同事检查，包括到点自动触发及桌面实际显示。Windows Server 运行器的 CI 也不能代替这些结果或证明符合组织策略。

- Open Settings from Start. Confirm that install/upgrade neither changes the desktop nor enables a task. Confirm a manual change and inspect the desktop. / 从「开始」打开设置，检查安装或升级不换图、不启用定时；确认一次手动换图，再观察桌面。
- Confirm a daily schedule and wait for it to fire. Miss a run while signed out, then test same-account sign-in before and after the configured time; check that the task does not wake the PC. / 确认定时并等待到点自动触发；测试错过一次后设置时间前后的同账户登录，确认任务不会唤醒电脑。
- Edit the time, pause, restart and confirm it stays paused; resume and check the next run. Uninstall and check that the corresponding task is gone, configuration remains and the wallpaper is unchanged. / 改时间、暂停、重启并确认未恢复；恢复后检查下一次运行。卸载后确认对应任务已去除、配置保留且壁纸不变。

Report the Windows version, installer version or SHA-256 (if available), steps and exact error. Redact any credentials, browser address-bar tokens and private images. / 反馈请附 Windows 版本、安装器版本或 SHA-256（如有）、步骤和错误原文；遮盖凭据、浏览器地址栏令牌和私有图片。

## 维护者：构建与取件 / Maintainers

只有经授权的维护者才触发构建和发布。仓库的 `.github/workflows/windows-preview.yml` 使用 `windows-exe-preview` 分支与 `windows-2025` x64 运行器。授权推送后，按**候选提交**查找运行并等待成功，再从运行页面的 **Artifacts** 取件。只有工作流已在默认分支时，才可用 `gh workflow run windows-preview.yml --ref windows-exe-preview` 手动触发。Actions 产物与 GitHub Release 是不同渠道；公开仓库的 Actions 产物不是私密分发，工作流不会自动发版。源码包包含构建和验证脚本，不包含工作流或 CI 产物；构建应使用干净的 Git 检出，以便记录候选提交。

本地 Windows 构建需要 Windows 11 x64、x64 PowerShell、Git、常规 CPython 3.14.11 x64 和联网访问 PyPI / GitHub 的权限。运行：

```powershell
.\windows\Build-Preview.ps1
# 只在没有现有 PaperDrop 安装的一次性 Windows 用户或机器上运行：
.\windows\Test-PreviewInstaller.ps1
```

默认输出 `dist/windows-preview`；重建时指定一个新的空 `-OutputDirectory`，验证时传同一参数。脚本锁定构建用 wheel 的版本、SHA-256 与 Inno Setup 7.1.1 下载校验值。自动引导编译器安装可能需要构建机管理员权限；这和应用安装权限无关。已有可信的 Inno Setup 7.1.1 时可用 `-IsccPath 'C:\…\ISCC.exe'`。这固定了构建输入和流程，不保证不同机器生成逐字节相同的 EXE。

在干净运行器上验证候选：检查安装后的 `PaperDrop.exe --smoke-report <绝对路径>` 的退出状态与报告、开始菜单快捷方式、卸载清理，并核对 `build-info.json` / `verification.json` 中的提交和安装器 SHA-256。

公开安装器附件名为 `PaperDrop-Setup-win-x64.exe`。同一标签还应提供对应的 Python wheel 和源码包，避免现有 pipx 安装选中较新标签后找不到 wheel。确保一份 `SHA256SUMS` 写入所有最终附件文件名，且校验值匹配实际发布的字节。不要随 Release 附上 CI 元数据、日志或私有测试资料。发布后应匿名读回预发布标签及附件并核对哈希；未完成这些验证前不要把它们写成通过。
