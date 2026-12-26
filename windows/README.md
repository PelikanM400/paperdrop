# PaperDrop Windows 11 x64 内测

这是独立的 Windows 预览版，不是 v0.3.5 正式发行。只测试手动换图，不提供每日自动换图或计划任务。不需要另外安装 Python。

## 同事怎么安装和测试

1. 从内测负责人取得 `PaperDrop-Setup-Preview-win-x64.exe` 和同一份构建的 `SHA256SUMS`。如需核对，在下载目录打开 PowerShell，运行 `Get-FileHash .\PaperDrop-Setup-Preview-win-x64.exe -Algorithm SHA256`，与 `SHA256SUMS` 中的值比对（大小写无关）。不一致就不要安装。
2. 双击安装程序，按提示安装到当前用户。安装器**没有代码签名**，SmartScreen 可能拦截或提示未知发布者；如果无法验证来源，或电脑的组织策略禁止运行，请停止并联系负责人，不要关闭或更改系统安全设置。应用安装无需管理员权限；安装完成不会自动运行程序，也不会改壁纸。
3. 安装完成后从「开始」菜单打开 **PaperDrop Preview**；设置页应在默认浏览器里打开。用负责人提供的**可公开访问且允许内测的图源**进行测试：确认设置页能打开，能加载或预览图片，然后主动执行一次页面上的手动换图操作，确认 Windows 桌面确实变更。保存配置与手动换图请按页面提示，不要在报告中发送带凭据的地址、浏览器地址栏令牌或私有图片。
4. 如需卸载，先关闭浏览器中的 PaperDrop 页面并退出正在运行的 PaperDrop，然后打开「设置 → 应用 → 已安装的应用 → PaperDrop Preview → 卸载」。卸载移除程序和开始菜单入口，不删除用户配置，不会自动恢复旧壁纸。要恢复之前的壁纸，请在「设置 → 个性化 → 背景」选择之前的图片。

报问题时请附 Windows 版本、安装器 SHA-256、操作步骤和错误消息（敏感信息先遮盖）。如果浏览器或内测图源无法访问，请单独说明；构建验证不代表图源、桌面使用效果或单位策略已通过。

## 维护者：构建与取件

先将 Windows 应用及 `windows/preview_entry.py` 的提交、打包提交集成到 `windows-exe-preview` 分支。以下命令由有权限的维护者在获准触发后执行；`origin` 必须是获准用于测试的 GitHub 仓库。需要限制下载范围时用授权的私有仓库；公开仓库上的 Actions 产物不等于私密分发。

```bash
# 在集成仓库、完成集成后（需要 git 和已登录的 gh）
git switch windows-exe-preview
sha=$(git rev-parse HEAD)
git push origin HEAD:refs/heads/windows-exe-preview

gh run list --workflow windows-preview.yml --branch windows-exe-preview --event push \
  --commit "$sha" --limit 5
# 从上面的列表取得本次提交的 Run ID（若工作流尚未出现在列表中，稍后重跑查询）
run_id=$(gh run list --workflow windows-preview.yml --branch windows-exe-preview --event push \
  --commit "$sha" --limit 1 --json databaseId --jq '.[0].databaseId')
test -n "$run_id" && gh run watch "$run_id" --exit-status && \
  gh run download "$run_id" --name paperdrop-windows-exe-preview --dir "windows-preview-$run_id"
```

指定分支的 push 足以触发。只有工作流已存在于默认分支时，GitHub 才允许手动触发：`gh workflow run windows-preview.yml --ref windows-exe-preview`。不要为内测单独把工作流推到默认分支。产物在成功的工作流运行页面底部 **Artifacts** 下，有效期 14 天，不生成 Release 或标签。先核对 `build-info.json` / `verification.json` 的提交和 SHA-256，再把 EXE、`SHA256SUMS` 发给同事。

本地 Windows 构建需要 Windows 11 x64、x64 PowerShell、Git、常规 CPython 3.14.11 x64 和联网访问 PyPI / GitHub 的权限。运行：

```powershell
.\windows\Build-Preview.ps1
# 仅在没有现有 PaperDrop Preview 的一次性 Windows 用户/机器上运行：
.\windows\Test-PreviewInstaller.ps1
```

默认输出 `dist/windows-preview`；重建时指定一个新的空 `-OutputDirectory`，验证时传同一参数。脚本锁定全部构建用 wheel 的版本、SHA-256 和 Inno Setup 7.1.1 下载校验值。自动引导编译器安装可能需要构建机管理员权限，和测试版应用安装权限无关。已有可信的 Inno Setup 7.1.1 时可用 `-IsccPath 'C:\…\ISCC.exe'`。可复现的是构建流程和依赖，不保证不同机器生成的 EXE 逐字节相同。

CI 使用 `windows-2025` x64 运行器，在隔离路径真实安装并执行安装后的 `PaperDrop.exe --smoke-report <绝对路径>`，读回报告和快捷方式，最后卸载并检查文件、快捷方式及注册表项已移除。`verification.json`、`smoke-report.json`、`install.log`、`uninstall.log` 随成功构建保留；这不代替 Windows 11 同事的浏览器和壁纸手动测试。
