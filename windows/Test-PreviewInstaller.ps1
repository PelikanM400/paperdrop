#requires -Version 5.1
[CmdletBinding()]
param([string] $OutputDirectory)

Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'
. (Join-Path $PSScriptRoot 'Packaging-Common.ps1')
Assert-PreviewWindows

$repo = (Get-Item -LiteralPath (Join-Path $PSScriptRoot '..')).FullName
if (-not $OutputDirectory) { $OutputDirectory = Join-Path $repo 'dist/windows-preview' }
$output = (Get-Item -LiteralPath $OutputDirectory).FullName
$setup = Join-Path $output $script:PreviewSetupName
$info = Get-Content -LiteralPath (Join-Path $output 'build-info.json') -Raw -Encoding UTF8 | ConvertFrom-Json
$sha = (Get-Content -LiteralPath (Join-Path $output 'SHA256SUMS') -Raw -Encoding ASCII).TrimEnd()
if ($info.installer -cne $script:PreviewSetupName -or $info.installerSha256 -cnotmatch '^[a-f0-9]{64}$' -or
    $sha -cne "$($info.installerSha256)  $script:PreviewSetupName") {
    throw 'Checksum manifest and build metadata do not describe the preview installer.'
}
$null = Assert-FileHash $setup $info.installerSha256
Assert-X64GuiExe $setup

$programs = [Environment]::GetFolderPath('Programs')
if (-not [IO.Path]::IsPathRooted($programs)) { throw 'The current user has no Programs folder.' }
$shortcut = Join-Path $programs $script:PreviewShortcutName
$uninstallSubkey = 'Software\Microsoft\Windows\CurrentVersion\Uninstall\' + $script:PreviewUninstallKeyName
$uninstallKey = 'HKCU:\' + $uninstallSubkey
$machineKey = 'HKLM:\' + $uninstallSubkey
if ((Test-Path -LiteralPath $shortcut) -or (Test-Path -LiteralPath $uninstallKey) -or
    (Test-Path -LiteralPath $machineKey)) {
    throw 'A PaperDrop Preview installation or shortcut already exists. Use a clean, disposable Windows user or runner.'
}

# The registry and Start Menu are for this user; the installed files use a separate
# fresh path with spaces to exercise quoting. Never test on a user's existing copy.
$tempRoot = if ($env:RUNNER_TEMP) { $env:RUNNER_TEMP } else { [IO.Path]::GetTempPath() }
$testRoot = Join-Path $tempRoot ('PaperDrop Preview smoke ' + [guid]::NewGuid().ToString('N'))
$null = New-Item -ItemType Directory -Path $testRoot
$installDir = Join-Path $testRoot 'Installed app'
$app = Join-Path $installDir $script:PreviewExeName
$report = Join-Path $testRoot 'Smoke report.json'
$installLog = Join-Path $testRoot 'install.log'
$uninstallLog = Join-Path $testRoot 'uninstall.log'
$failure = $null
$uninstalled = $false

try {
    Invoke-PreviewProcess $setup @(
        '/VERYSILENT', '/SUPPRESSMSGBOXES', '/NORESTART', '/RESTARTEXITCODE=99', '/SP-',
        ('/DIR="{0}"' -f $installDir), ('/LOG="{0}"' -f $installLog)
    )
    Assert-PreviewPayload $installDir $repo $info.pillow

    if (Test-Path -LiteralPath $machineKey) { throw 'Unexpected per-machine uninstall registration.' }
    $registration = Get-ItemProperty -LiteralPath $uninstallKey
    if ($registration.DisplayName -cne 'PaperDrop Preview' -or
        $registration.InstallLocation.TrimEnd('\') -ne $installDir) {
        throw 'The current-user uninstall registration does not describe the isolated install.'
    }

    if (-not (Test-Path -LiteralPath $shortcut -PathType Leaf)) { throw "Start Menu shortcut is missing: $shortcut" }
    $shell = New-Object -ComObject WScript.Shell
    $link = $shell.CreateShortcut($shortcut)
    if ($link.TargetPath -ne $app -or $link.Arguments -ne '' -or $link.WorkingDirectory -ne $installDir) {
        throw "Start Menu shortcut has the wrong target, arguments or working directory: $shortcut"
    }

    Invoke-PreviewProcess $app @('--smoke-report', ('"{0}"' -f $report))
    Assert-PreviewSmokeReport $report
}
catch { $failure = $_ }
finally {
    try {
        if (Test-Path -LiteralPath $installDir -PathType Container) {
            $uninstallers = @(Get-ChildItem -LiteralPath $installDir -Filter 'unins*.exe' -File)
            if ($uninstallers.Count -ne 1) { throw "Expected one uninstaller under $installDir." }
            Invoke-PreviewProcess $uninstallers[0].FullName @(
                '/VERYSILENT', '/SUPPRESSMSGBOXES', '/NORESTART', ('/LOG="{0}"' -f $uninstallLog)
            )
            if ((Test-Path -LiteralPath $installDir) -or (Test-Path -LiteralPath $shortcut) -or
                (Test-Path -LiteralPath $uninstallKey) -or (Test-Path -LiteralPath $machineKey)) {
                throw 'Uninstall left the installation directory, Start Menu shortcut or uninstall registration behind.'
            }
            $uninstalled = $true
        }
    }
    catch {
        if (-not $failure) { $failure = $_ } else { Write-Warning "Uninstall also failed: $_" }
    }
}
if ($failure -or -not $uninstalled) {
    Write-Warning "Windows smoke test failed; diagnostics retained at $testRoot"
    foreach ($log in @($installLog, $uninstallLog)) {
        if (Test-Path -LiteralPath $log -PathType Leaf) { Get-Content -LiteralPath $log -Tail 35 | Write-Host }
    }
    if ($failure) { throw $failure }
    throw 'No isolated PaperDrop installation was uninstalled.'
}

foreach ($file in @($installLog, $uninstallLog)) {
    Copy-Item -LiteralPath $file -Destination $output
}
Copy-Item -LiteralPath $report -Destination (Join-Path $output 'smoke-report.json')
Write-PreviewJson (Join-Path $output 'verification.json') ([ordered]@{
    ok = $true
    sourceCommit = $info.sourceCommit
    installerSha256 = $info.installerSha256
    windowsBuild = $script:WindowsBuild
    architecture = 'x64'
    silentInstallExitCode = 0
    installedGuiExe = $script:PreviewExeName
    sourceAssetByteMatches = $script:PreviewAssetNames
    perUserUninstallRegistration = $true
    startMenuShortcutVerified = $true
    installedExeExitCode = 0
    smokeReportOk = $true
    silentUninstallExitCode = 0
    appDirectoryRemoved = $true
    shortcutRemoved = $true
    uninstallRegistrationRemoved = $true
})
Remove-Item -LiteralPath $testRoot -Recurse -Force
Write-Host "Verified the Windows x64 install, installed GUI EXE, Start Menu shortcut and uninstall: $output"
