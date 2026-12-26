#requires -Version 5.1
[CmdletBinding()]
param(
    [string] $OutputDirectory,
    # Optional verified 0.3.5 preview installer from Actions run 51902948511.
    [string] $PreviousInstallerPath,
    [string] $Python = 'python'
)

Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'
. (Join-Path $PSScriptRoot 'Packaging-Common.ps1')
Assert-PreviewWindows

$repo = (Get-Item -LiteralPath (Join-Path $PSScriptRoot '..')).FullName
$pythonPath = (Get-Command $Python -CommandType Application | Select-Object -First 1).Source
if (-not $OutputDirectory) { $OutputDirectory = Join-Path $repo 'dist/windows-preview' }
$output = (Get-Item -LiteralPath $OutputDirectory).FullName
$setup = Join-Path $output $script:PreviewSetupName
$info = Get-Content -LiteralPath (Join-Path $output 'build-info.json') -Raw -Encoding UTF8 | ConvertFrom-Json
$sha = (Get-Content -LiteralPath (Join-Path $output 'SHA256SUMS') -Raw -Encoding ASCII).TrimEnd()
$headCommit = & git -C $repo rev-parse HEAD
Assert-NativeSuccess 'Read the source commit'
if ($info.sourceCommit -cne $headCommit -or $info.installer -cne $script:PreviewSetupName -or
    $info.installerSha256 -cnotmatch '^[a-f0-9]{64}$' -or
    $sha -cne "$($info.installerSha256)  $script:PreviewSetupName") {
    throw 'Checksum manifest and build metadata do not describe this checkout and installer.'
}
$null = Assert-FileHash $setup $info.installerSha256
Assert-X64GuiExe $setup
$signatureStatus = (Get-AuthenticodeSignature -LiteralPath $setup).Status
if ($signatureStatus -ne 'NotSigned' -or $info.installerSigned -isnot [bool] -or $info.installerSigned) {
    throw "Expected an unsigned installer; Authenticode status is $signatureStatus."
}
if ($PreviousInstallerPath) {
    $PreviousInstallerPath = (Get-Item -LiteralPath $PreviousInstallerPath).FullName
    $null = Assert-FileHash $PreviousInstallerPath $script:PreviousPreviewInstallerSha256
    Assert-X64GuiExe $PreviousInstallerPath
}

$programs = [Environment]::GetFolderPath('Programs')
if (-not [IO.Path]::IsPathRooted($programs) -or -not [IO.Path]::IsPathRooted($env:LOCALAPPDATA)) {
    throw 'The current user has no Programs or LocalAppData folder.'
}
$shortcut = Join-Path $programs $script:PreviewShortcutName
$uninstallSubkey = 'Software\Microsoft\Windows\CurrentVersion\Uninstall\' + $script:PreviewUninstallKeyName
$uninstallKey = 'HKCU:\' + $uninstallSubkey
$machineKey = 'HKLM:\' + $uninstallSubkey
$userData = Join-Path $env:LOCALAPPDATA 'PaperDrop'
$config = Join-Path $userData 'config.json'
if ((Test-Path -LiteralPath $shortcut) -or (Test-Path -LiteralPath $uninstallKey) -or
    (Test-Path -LiteralPath $machineKey) -or (Test-Path -LiteralPath $userData) -or
    $env:PAPERDROP_HOME -or $env:PAPERDROP_CONFIG) {
    throw 'Existing PaperDrop installation, user data or environment override. Use a clean, disposable Windows user or runner.'
}

# Test a custom install path with spaces and no /DIR on subsequent installs.
$tempRoot = if ($env:RUNNER_TEMP) { $env:RUNNER_TEMP } else { [IO.Path]::GetTempPath() }
$testRoot = Join-Path $tempRoot ('PaperDrop installer smoke ' + [guid]::NewGuid().ToString('N'))
$null = New-Item -ItemType Directory -Path $testRoot
$installDir = Join-Path $testRoot 'Installed app'
$app = Join-Path $installDir $script:PreviewExeName
$report = Join-Path $testRoot 'smoke-report.json'
$scheduleReport = Join-Path $testRoot 'schedule-smoke-report.json'
$evidence = [ordered]@{
    ok = $false
    sourceCommit = $info.sourceCommit
    sourceDirty = $info.sourceDirty
    packageVersion = $info.packageVersion
    installerSha256 = $info.installerSha256
    installerSigned = $false
    installerAuthenticodeStatus = [string]$signatureStatus
    windowsBuild = $script:WindowsBuild
    architecture = 'x64'
    interactiveWindows11DesktopVerified = $false
    previousPreviewUpgrade = [ordered]@{
        exercised = $false
        reason = 'No verified previous installer supplied; same-version reinstall is mandatory.'
    }
    schedulerVerified = $false
}
$failure = $null
$stage = 'initializing test'
$installationAttempted = $false
$dataCreated = $false

function Install-PaperDrop([string] $Installer, [string] $Log, [string] $Directory, [switch] $ExpectFailure) {
    $arguments = @('/VERYSILENT', '/SUPPRESSMSGBOXES', '/NORESTART', '/RESTARTEXITCODE=99', '/SP-',
                   ('/LOG="{0}"' -f (Join-Path $testRoot $Log)))
    if ($Directory) { $arguments += '/DIR="{0}"' -f $Directory }
    Invoke-PreviewProcess $Installer $arguments -ExpectFailure:$ExpectFailure
}

function Assert-InstalledPaperDrop([string] $DisplayVersion) {
    if (Test-Path -LiteralPath $machineKey) { throw 'Unexpected per-machine uninstall registration.' }
    $registration = Get-ItemProperty -LiteralPath $uninstallKey
    if ($registration.DisplayName -cne 'PaperDrop Preview' -or
        $registration.DisplayVersion -cne $DisplayVersion -or
        $registration.InstallLocation.TrimEnd('\') -ne $installDir) {
        throw 'The current-user uninstall registration does not describe the expected version and install path.'
    }
    if (-not (Test-Path -LiteralPath $shortcut -PathType Leaf)) { throw "Start Menu shortcut is missing: $shortcut" }
    $shell = New-Object -ComObject WScript.Shell
    $link = $shell.CreateShortcut($shortcut)
    if ($link.TargetPath -ne $app -or $link.Arguments -ne '' -or $link.WorkingDirectory -ne $installDir) {
        throw "Start Menu shortcut has the wrong target, arguments or working directory: $shortcut"
    }
    Assert-X64GuiExe $app
}

function Uninstall-PaperDrop([string] $Log, [switch] $ExpectFailure) {
    $uninstallers = @(Get-ChildItem -LiteralPath $installDir -Filter 'unins*.exe' -File)
    if ($uninstallers.Count -ne 1) { throw "Expected one uninstaller under $installDir." }
    Invoke-PreviewProcess $uninstallers[0].FullName @(
        '/VERYSILENT', '/SUPPRESSMSGBOXES', '/NORESTART', ('/LOG="{0}"' -f (Join-Path $testRoot $Log))
    ) -ExpectFailure:$ExpectFailure
    if (-not $ExpectFailure) {
        if ((Test-Path -LiteralPath $installDir) -or (Test-Path -LiteralPath $shortcut) -or
            (Test-Path -LiteralPath $uninstallKey) -or (Test-Path -LiteralPath $machineKey)) {
            throw 'Uninstall left the installation directory, Start Menu shortcut or uninstall registration behind.'
        }
    }
}

function Assert-InstallerLog([string] $Log, [string] $Message) {
    if (-not (Select-String -LiteralPath (Join-Path $testRoot $Log) -Pattern $Message -SimpleMatch -Quiet)) {
        throw "Log $Log did not contain the expected message: $Message"
    }
}

function Get-DesktopWallpaperRegistryValue {
    # A non-visual check only. No wallpaper APIs are invoked by this test.
    [Microsoft.Win32.Registry]::GetValue('HKEY_CURRENT_USER\Control Panel\Desktop', 'WallPaper', $null)
}

function Assert-NoPaperDropTasks {
    # Inspect the OS independently of the EXE's smoke report. Only read here;
    # a pre-existing match means this is not an isolated test account.
    $tasks = @(Get-ScheduledTask -ErrorAction Stop | Where-Object {
        $_.TaskName -like 'PaperDrop*' -or $_.TaskPath -like '\PaperDrop*' -or
        @($_.Actions | Where-Object {
            if ($null -eq $_) { return $false }
            $execute = $_.PSObject.Properties['Execute']
            $execute -and $execute.Value -and $execute.Value.Trim('"') -ieq $app
        }).Count -gt 0
    })
    if ($tasks.Count -gt 0) {
        $matchingNames = ($tasks | ForEach-Object { $_.TaskPath + $_.TaskName }) -join ', '
        throw "Expected no PaperDrop tasks for this disposable test, found: $matchingNames"
    }
}

function Get-PausedTaskFixture([string] $Mode) {
    $fixture = Join-Path $PSScriptRoot 'installer_task_fixture.py'
    $snapshot = & $pythonPath -I $fixture $Mode $app
    Assert-NativeSuccess "Paused task fixture ($Mode)"
    return ($snapshot | ConvertFrom-Json -ErrorAction Stop)
}

function Assert-PausedTaskPreserved($Expected) {
    $actual = Get-PausedTaskFixture 'inspect'
    if ($actual.enabled -or $actual.dailyTime -cne $Expected.dailyTime -or
        $actual.taskXmlSha256 -cne $Expected.taskXmlSha256 -or $actual.lastRun -cne $Expected.lastRun) {
        throw 'The paused task definition, status or last run changed.'
    }
}

try {
    $stage = 'confirm no existing PaperDrop task'
    Assert-NoPaperDropTasks
    $stage = 'clean install'
    $wallpaper = Get-DesktopWallpaperRegistryValue
    $installationAttempted = $true
    if ($PreviousInstallerPath) {
        Write-Host 'Installing the SHA-256-verified 0.3.5 preview baseline.'
        Install-PaperDrop $PreviousInstallerPath 'install-previous.log' $installDir
        Assert-InstalledPaperDrop $script:PreviousPreviewVersion
    }
    else {
        Write-Host $evidence.previousPreviewUpgrade.reason
        Install-PaperDrop $setup 'install.log' $installDir
        Assert-InstalledPaperDrop $info.installerVersion
    }
    if (Test-Path -LiteralPath $userData) { throw 'Installation unexpectedly created a user data directory.' }
    Assert-NoPaperDropTasks

    $stage = 'in-place upgrade or reinstall'
    $null = New-Item -ItemType Directory -Path $userData
    $dataCreated = $true
    Write-PreviewJson $config ([ordered]@{ schedule = @{ daily_time = '14:27'; catch_up_on_login = $false } })
    $configHash = (Get-FileHash -LiteralPath $config -Algorithm SHA256).Hash
    if ($PreviousInstallerPath) {
        Install-PaperDrop $setup 'install.log'
        Assert-InstalledPaperDrop $info.installerVersion
        $null = Assert-FileHash $config $configHash
        Assert-NoPaperDropTasks
        $evidence.previousPreviewUpgrade = [ordered]@{
            exercised = $true
            previousSourceCommit = $script:PreviousPreviewCommit
            previousInstallerSha256 = $script:PreviousPreviewInstallerSha256
            sameAbsoluteInstallPath = $true
            userConfigPreserved = $true
            noPaperDropTaskCreated = $true
        }
    }
    Install-PaperDrop $setup 'reinstall.log'
    Assert-InstalledPaperDrop $info.installerVersion
    $null = Assert-FileHash $config $configHash
    Assert-NoPaperDropTasks
    $evidence.sameVersionReinstall = [ordered]@{
        exitCode = 0
        sameAbsoluteInstallPath = $true
        userConfigPreserved = $true
        noPaperDropTaskCreated = $true
    }
    Assert-PreviewPayload $installDir $repo $info.pillow
    $evidence.install = [ordered]@{
        exitCode = 0
        guiExe = $script:PreviewExeName
        sourceAssetByteMatches = $script:PreviewAssetNames
        perUserRegistration = $true
        startMenuShortcutVerified = $true
        noPaperDropTaskCreated = $true
    }

    $stage = 'refusing to move an existing install'
    $differentDir = Join-Path $testRoot 'Moved app (must not exist)'
    $moveExit = Install-PaperDrop $setup 'reinstall-different-path.log' $differentDir -ExpectFailure
    Assert-InstallerLog 'reinstall-different-path.log' 'PaperDrop is already installed at'
    if (Test-Path -LiteralPath $differentDir) { throw 'The installer created the rejected alternate path.' }
    Assert-InstalledPaperDrop $info.installerVersion
    $evidence.sameVersionReinstall.changeDirectoryRejectedExitCode = $moveExit

    $stage = 'installed EXE bundle smoke'
    Invoke-PreviewProcess $app @('--smoke-report', ('"{0}"' -f $report))
    $bundleSmoke = Assert-PreviewSmokeReport $report
    if ($bundleSmoke.version -cne $info.packageVersion) { throw 'The running bundle did not report the built version.' }
    $evidence.bundleSmokeVerified = $true

    $stage = 'installed EXE Task Scheduler lifecycle'
    Invoke-PreviewProcess $app @('--schedule-smoke-report', ('"{0}"' -f $scheduleReport))
    $scheduleFlags = @('ok', 'registered', 'executed', 'pause_verified', 'resume_verified', 'removed')
    $scheduler = Assert-PreviewSmokeReport $scheduleReport $scheduleFlags
    $evidence.scheduler = [ordered]@{ exitCode = 0 }
    foreach ($flag in $scheduleFlags) { $evidence.scheduler[$flag] = $scheduler.PSObject.Properties[$flag].Value }
    Assert-NoPaperDropTasks
    $evidence.schedulerVerified = $true

    $stage = 'reinstall preserves a real, paused owned task'
    $paused = Get-PausedTaskFixture 'create'
    Install-PaperDrop $setup 'reinstall-paused.log'
    Assert-InstalledPaperDrop $info.installerVersion
    Assert-PausedTaskPreserved $paused
    $null = Assert-FileHash $config $configHash
    $evidence.pausedTaskReinstall = [ordered]@{
        exitCode = 0
        sameAbsoluteInstallPath = $true
        userConfigPreserved = $true
        taskRemainedPaused = $true
        taskDefinitionSha256 = $paused.taskXmlSha256
        taskLastRunUnchanged = $true
    }

    $stage = 'uninstall refuses deletion if cleanup cannot start'
    $appBackup = Join-Path $testRoot 'Temporarily relocated PaperDrop.exe'
    Move-Item -LiteralPath $app -Destination $appBackup
    try {
        $blockedExit = Uninstall-PaperDrop 'uninstall-blocked.log' -ExpectFailure
        Assert-InstallerLog 'uninstall-blocked.log' 'Uninstall stopped before deleting any PaperDrop files.'
        Assert-PreviewPayload $installDir $repo $info.pillow -SkipExe
        $null = Assert-FileHash $config $configHash
    }
    finally { Move-Item -LiteralPath $appBackup -Destination $app }
    Assert-InstalledPaperDrop $info.installerVersion
    Assert-PausedTaskPreserved $paused
    $evidence.uninstallBlockedOnCleanupFailure = [ordered]@{
        exitCode = $blockedExit
        programRetained = $true
        taskRetained = $true
    }

    $stage = 'uninstall removes the paused owned task'
    Uninstall-PaperDrop 'uninstall.log'
    Assert-InstallerLog 'uninstall.log' 'PaperDrop scheduled task cleanup completed.'
    Assert-NoPaperDropTasks
    $null = Assert-FileHash $config $configHash
    if ((Get-DesktopWallpaperRegistryValue) -cne $wallpaper) { throw 'The desktop wallpaper registry value changed during the test.' }
    $evidence.uninstall = [ordered]@{
        exitCode = 0
        taskCleanupHookCompleted = $true
        ownedPausedTaskRemoved = $true
        appDirectoryRemoved = $true
        shortcutRemoved = $true
        registrationRemoved = $true
        userConfigPreserved = $true
    }

    $stage = 'uninstall also succeeds when the owned task is already absent'
    Install-PaperDrop $setup 'install-no-task.log' $installDir
    Assert-InstalledPaperDrop $info.installerVersion
    Assert-NoPaperDropTasks
    Uninstall-PaperDrop 'uninstall-no-task.log'
    Assert-InstallerLog 'uninstall-no-task.log' 'PaperDrop scheduled task cleanup completed.'
    Assert-NoPaperDropTasks
    $null = Assert-FileHash $config $configHash
    if ((Get-DesktopWallpaperRegistryValue) -cne $wallpaper) { throw 'The desktop wallpaper registry value changed during the test.' }
    $evidence.uninstallWhenTaskAbsent = [ordered]@{ exitCode = 0; appDirectoryRemoved = $true; userConfigPreserved = $true }
    $evidence.wallpaperRegistryValueUnchanged = $true
    $evidence.ok = $true
}
catch {
    $failure = $_
    $evidence.failedStage = $stage
    $evidence.error = $failure.Exception.Message
}
finally {
    if ($failure -and $installationAttempted -and (Test-Path -LiteralPath $installDir -PathType Container)) {
        try { Uninstall-PaperDrop 'uninstall-recovery.log' }
        catch { Write-Warning "Recovery uninstall failed: $_" }
    }
    # Logs and actual reports survive failures, without publishing an unverified installer.
    foreach ($file in (Get-ChildItem -LiteralPath $testRoot -File)) {
        if ($file.Extension -eq '.log' -or $file.Name -in @('smoke-report.json', 'schedule-smoke-report.json')) {
            Copy-Item -LiteralPath $file.FullName -Destination $output -Force
        }
    }
    Write-PreviewJson (Join-Path $output 'verification.json') $evidence
}
if ($failure) {
    Write-Warning "Windows Installer verification failed at '$stage'; diagnostics retained at $testRoot"
    foreach ($file in (Get-ChildItem -LiteralPath $testRoot -Filter '*.log' -File)) {
        Write-Host "--- $($file.Name) (last 18 lines) ---"
        Get-Content -LiteralPath $file.FullName -Tail 18 | Write-Host
    }
    if (Test-Path -LiteralPath $scheduleReport -PathType Leaf) { Get-Content -LiteralPath $scheduleReport -Raw -Encoding UTF8 | Write-Host }
    throw $failure
}
if ($dataCreated) {
    Remove-Item -LiteralPath $config -Force
    $lockFile = Join-Path $userData 'schedule.lock'
    if ((Test-Path -LiteralPath $lockFile -PathType Leaf) -and (Get-Item -LiteralPath $lockFile).Length -eq 0) {
        Remove-Item -LiteralPath $lockFile -Force
    }
    if (@(Get-ChildItem -LiteralPath $userData -Force).Count -eq 0) { Remove-Item -LiteralPath $userData }
}
Remove-Item -LiteralPath $testRoot -Recurse -Force
Write-Host "Verified unattended Windows x64 install, in-place reinstall, Task Scheduler lifecycle and uninstall: $output"