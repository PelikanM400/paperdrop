# Shared checks for the staged bundle and the installed Windows application.
$script:PreviewSetupName = 'PaperDrop-Setup-win-x64.exe'
$script:PreviousPreviewVersion = '0.3.5-windows-preview'
$script:PreviousPreviewCommit = '4a0a0b400fc5cbf1f535073b57f14bff839fc7fa'
# The locally verified installer and SHA256SUMS from successful Actions run 51902948511.
$script:PreviousPreviewInstallerSha256 = '8913268355f9a043d34f8d235d565aac35d9c0f7d6b6da5eec1dd5ce196bef6e'
$script:PreviewExeName = 'PaperDrop.exe'
$script:PreviewShortcutName = 'PaperDrop Preview.lnk'
$script:PreviewUninstallKeyName = '{5AD8237C-B81D-4476-AF83-48B3BA63874B}_is1'
$script:PreviewAssetNames = @(
    'ui.html',
    'fonts/source-han-sans-cn.woff2',
    'fonts/noto-serif-sc.woff2',
    'fonts/FONT-NOTICE.txt',
    'fonts/OFL.txt',
    'fonts/OFL-NotoSerifSC.txt',
    'fonts/SOURCES-NotoSerifSC.txt'
)

function Assert-PreviewWindows {
    if ($env:OS -ne 'Windows_NT' -or
        [Runtime.InteropServices.RuntimeInformation]::OSArchitecture -ne 'X64' -or
        [Runtime.InteropServices.RuntimeInformation]::ProcessArchitecture -ne 'X64') {
        throw 'PaperDrop Preview packaging requires x64 PowerShell on Windows x64.'
    }
    # The classic PowerShell executable can get a compatibility OS version from .NET.
    $script:WindowsBuild = [int](Get-ItemPropertyValue -LiteralPath 'HKLM:\SOFTWARE\Microsoft\Windows NT\CurrentVersion' -Name CurrentBuildNumber)
    if ($script:WindowsBuild -lt 22000) {
        throw 'PaperDrop Preview packaging requires Windows 11 x64 or an x64 runner with the Windows build number >= 22000.'
    }
}

function Assert-NativeSuccess([string] $Action) {
    if ($LASTEXITCODE -ne 0) { throw "$Action failed (exit $LASTEXITCODE)." }
}

function Assert-FileHash([string] $Path, [string] $Expected) {
    $actual = (Get-FileHash -LiteralPath $Path -Algorithm SHA256).Hash.ToLowerInvariant()
    if ($actual -cne $Expected.ToLowerInvariant()) {
        throw "SHA-256 mismatch for ${Path}: expected $Expected, got $actual."
    }
    return $actual
}

function Assert-X64GuiExe([string] $Path) {
    $reader = [IO.BinaryReader]::new([IO.File]::OpenRead($Path))
    try {
        if ($reader.ReadUInt16() -ne 0x5A4D) { throw "Missing MZ header: $Path" }
        $reader.BaseStream.Position = 0x3C
        $pe = [long]$reader.ReadUInt32()
        if ($pe -lt 0x40 -or ($pe + 94) -gt $reader.BaseStream.Length) {
            throw "Invalid PE header offset: $Path"
        }
        $reader.BaseStream.Position = $pe
        if ($reader.ReadUInt32() -ne 0x4550 -or $reader.ReadUInt16() -ne 0x8664) {
            throw "Not a Windows x64 executable: $Path"
        }
        $reader.BaseStream.Position = $pe + 20
        if ($reader.ReadUInt16() -lt 70) { throw "Truncated PE optional header: $Path" }
        $reader.BaseStream.Position = $pe + 24
        if ($reader.ReadUInt16() -ne 0x20B) { throw "Not a PE32+ executable: $Path" }
        $reader.BaseStream.Position = $pe + 24 + 68
        if ($reader.ReadUInt16() -ne 2) { throw "Not a GUI subsystem executable: $Path" }
    }
    finally { $reader.Dispose() }
}

function Assert-PreviewPayload([string] $Root, [string] $Repo, [string] $PillowVersion, [switch] $SkipExe) {
    if (-not $SkipExe) { Assert-X64GuiExe (Join-Path $Root $script:PreviewExeName) }
    $assets = Join-Path $Root '_internal/paperdrop/assets'
    foreach ($name in $script:PreviewAssetNames) {
        $source = Join-Path (Join-Path $Repo 'src/paperdrop/assets') $name
        $hash = (Get-FileHash -LiteralPath $source -Algorithm SHA256).Hash
        $null = Assert-FileHash (Join-Path $assets $name) $hash
    }
    $licenseHash = (Get-FileHash -LiteralPath (Join-Path $Repo 'LICENSE') -Algorithm SHA256).Hash
    $null = Assert-FileHash (Join-Path $Root 'LICENSE.txt') $licenseHash
    foreach ($license in @(
        'licenses/Python-LICENSE.txt',
        'licenses/PyInstaller-COPYING.txt',
        'licenses/PyInstaller-hooks-contrib-LICENSE.txt',
        "_internal/pillow-$PillowVersion.dist-info/licenses/LICENSE"
    )) {
        if ((Get-Item -LiteralPath (Join-Path $Root $license)).Length -lt 1) {
            throw "Missing or empty installed license: $license"
        }
    }
}

function Write-PreviewJson([string] $Path, $Value) {
    [IO.File]::WriteAllText($Path, ($Value | ConvertTo-Json -Depth 8) + "`n", [Text.UTF8Encoding]::new($false))
}

function Assert-PreviewSmokeReport([string] $Path, [string[]] $RequiredFlags = @('ok')) {
    if (-not (Test-Path -LiteralPath $Path -PathType Leaf)) { throw "The installed EXE did not write $Path." }
    $reportText = [Text.UTF8Encoding]::new($false, $true).GetString([IO.File]::ReadAllBytes($Path))
    if (-not $reportText.TrimStart([char]0xFEFF).TrimStart().StartsWith('{')) {
        throw "The installed EXE report $Path must be a UTF-8 JSON object, not an array or scalar."
    }
    $result = ConvertFrom-Json -InputObject $reportText.TrimStart([char]0xFEFF) -ErrorAction Stop
    foreach ($key in $RequiredFlags) {
        $flag = $result.PSObject.Properties[$key]
        if (-not $flag -or $flag.Name -cne $key -or $flag.Value -isnot [bool] -or -not $flag.Value) {
            throw "The installed EXE report $Path must contain boolean ${key}:true."
        }
    }
    return $result
}

function Invoke-PreviewProcess([string] $File, [string[]] $Arguments, [switch] $ExpectFailure) {
    # Start-Process joins arguments. Callers quote each value containing a path.
    # -Wait waits for the Inno Setup uninstaller's temporary child as well.
    $child = Start-Process -FilePath $File -ArgumentList $Arguments -Wait -PassThru
    if ($ExpectFailure) {
        if ($child.ExitCode -eq 0) { throw "$File unexpectedly returned success." }
        return $child.ExitCode
    }
    if ($child.ExitCode -ne 0) { throw "$File failed (exit $($child.ExitCode))." }
}
