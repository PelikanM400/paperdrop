#requires -Version 5.1
[CmdletBinding()]
param(
    [string] $Python = 'python',
    [string] $IsccPath,
    [string] $OutputDirectory,
    [switch] $KeepBuild
)

Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'
. (Join-Path $PSScriptRoot 'Packaging-Common.ps1')
Assert-PreviewWindows

$repo = (Get-Item -LiteralPath (Join-Path $PSScriptRoot '..')).FullName
$entry = Join-Path $PSScriptRoot 'preview_entry.py'
if (-not (Test-Path -LiteralPath $entry -PathType Leaf)) {
    throw 'Missing windows/preview_entry.py. Integrate the Windows app before building.'
}
if (-not $OutputDirectory) { $OutputDirectory = Join-Path $repo 'dist/windows-preview' }
$output = $ExecutionContext.SessionState.Path.GetUnresolvedProviderPathFromPSPath($OutputDirectory)
if ((Test-Path -LiteralPath $output) -and
    (-not (Test-Path -LiteralPath $output -PathType Container) -or
     @(Get-ChildItem -LiteralPath $output -Force).Count -gt 0)) {
    throw "Output directory is not empty: $output. Pick a fresh directory."
}

$pythonVersion = '3.14.11'
$innoVersion = '7.1.1'
$innoSetupHash = '8a5a6711c3766a6e5fb74f280ba0e3551e719ce94538d901fdbd1f8f9920b3f0'
$innoSetupUrl = 'https://github.com/jrsoftware/issrc/releases/download/is-7_1_1/innosetup-7.1.1-x64.exe'
$pythonPath = (Get-Command $Python -CommandType Application | Select-Object -First 1).Source
$platformCode = "import platform,sysconfig; print(platform.python_implementation(), platform.python_version(), sysconfig.get_platform(), sysconfig.get_config_var('Py_GIL_DISABLED') or 0)"
$platform = & $pythonPath -I -c $platformCode
Assert-NativeSuccess 'Inspect Python'
if ($platform -ne "CPython $pythonVersion win-amd64 0") {
    throw "Expected regular CPython $pythonVersion (Windows x64); found $platform."
}

$commit = & git -C $repo rev-parse HEAD
Assert-NativeSuccess 'Read the source commit'
$changes = @(& git -C $repo status --porcelain)
Assert-NativeSuccess 'Check the source tree'

# A unique work directory prevents stale Python modules or EXEs entering a new installer.
$work = Join-Path $repo ('build/windows-preview/' + [guid]::NewGuid().ToString('N'))
$null = New-Item -ItemType Directory -Path $work -Force
$oldPyInstallerCache = $env:PYINSTALLER_CONFIG_DIR
try {
    $env:PYINSTALLER_CONFIG_DIR = Join-Path $work 'pyinstaller-cache'
    $venv = Join-Path $work 'venv'
    & $pythonPath -I -m venv $venv
    Assert-NativeSuccess 'Create the build virtual environment'
    $venvPython = Join-Path $venv 'Scripts/python.exe'
    $pipOptions = @('-I', '-m', 'pip', '--isolated', '--disable-pip-version-check', '--no-cache-dir')
    $requirements = Join-Path $PSScriptRoot 'requirements-build.txt'
    & $venvPython @pipOptions install --index-url https://pypi.org/simple --only-binary=:all: --require-hashes -r $requirements
    Assert-NativeSuccess 'Install hash-locked Windows wheels'

    $wheelDir = Join-Path $work 'wheel'
    & $venvPython @pipOptions wheel --no-deps --no-build-isolation --no-index --wheel-dir $wheelDir $repo
    Assert-NativeSuccess 'Build the PaperDrop wheel'
    $wheels = @(Get-ChildItem -LiteralPath $wheelDir -Filter 'paperdrop-*.whl' -File)
    if ($wheels.Count -ne 1) { throw 'Expected exactly one PaperDrop wheel.' }
    & $venvPython @pipOptions install --no-deps --no-index $wheels[0].FullName
    Assert-NativeSuccess 'Install the PaperDrop wheel into the build environment'
    & $venvPython @pipOptions check
    Assert-NativeSuccess 'Verify installed Python requirements'

    $packageCode = "from importlib.metadata import version; from PIL import Image; import PIL; print(version('paperdrop')); print(PIL.__version__); print(version('PyInstaller'))"
    $versions = @(& $venvPython -I -c $packageCode)
    Assert-NativeSuccess 'Read versions and load the Pillow extension'
    if ($versions.Count -ne 3 -or $versions[0] -notmatch '^\d+\.\d+\.\d+$' -or
        $versions[1] -notmatch '^\d+\.\d+\.\d+$' -or [version]$versions[1] -lt [version]'13.0.0') {
        throw "Unexpected package versions: $versions"
    }
    $appVersion = $versions[0]
    $pillowVersion = $versions[1]

    $bundleDist = Join-Path $work 'bundle'
    $freezeArgs = @(
        '-I', '-m', 'PyInstaller', '--noconfirm', '--clean', '--noupx',
        '--name', 'PaperDrop', '--onedir', '--windowed',
        '--distpath', $bundleDist, '--workpath', (Join-Path $work 'freeze'), '--specpath', $work,
        '--collect-data', 'paperdrop', '--copy-metadata', 'paperdrop',
        '--hidden-import', 'PIL.Image', '--copy-metadata', 'Pillow', $entry
    )
    & $venvPython @freezeArgs
    Assert-NativeSuccess 'Freeze the windowed app with PyInstaller'
    $stage = Join-Path $bundleDist 'PaperDrop'
    Copy-Item -LiteralPath (Join-Path $repo 'LICENSE') -Destination (Join-Path $stage 'LICENSE.txt')
    $licenses = Join-Path $stage 'licenses'
    $null = New-Item -ItemType Directory -Path $licenses
    $basePython = & $venvPython -I -c 'import sys; print(sys.base_prefix)'
    Assert-NativeSuccess 'Find the CPython license'
    Copy-Item -LiteralPath (Join-Path $basePython 'LICENSE.txt') -Destination (Join-Path $licenses 'Python-LICENSE.txt')
    $packages = Join-Path $venv 'Lib/site-packages'
    Copy-Item -Path (Join-Path $packages 'pyinstaller-*.dist-info/licenses/COPYING.txt') -Destination (Join-Path $licenses 'PyInstaller-COPYING.txt')
    Copy-Item -Path (Join-Path $packages 'pyinstaller_hooks_contrib-*.dist-info/licenses/LICENSE') -Destination (Join-Path $licenses 'PyInstaller-hooks-contrib-LICENSE.txt')
    Assert-PreviewPayload $stage $repo $pillowVersion

    if (-not $IsccPath) {
        $toolSetup = Join-Path $work 'inno-setup-x64.exe'
        $toolDir = Join-Path $work 'inno'
        $toolLog = Join-Path $work 'install-inno.log'
        Invoke-WebRequest -Uri $innoSetupUrl -OutFile $toolSetup -UseBasicParsing -TimeoutSec 180
        $null = Assert-FileHash $toolSetup $innoSetupHash
        Invoke-PreviewProcess $toolSetup @(
            '/VERYSILENT', '/SUPPRESSMSGBOXES', '/NORESTART', '/SP-', '/PORTABLE=1',
            ('/DIR="{0}"' -f $toolDir), ('/LOG="{0}"' -f $toolLog)
        )
        $IsccPath = Join-Path $toolDir 'ISCC.exe'
    }
    $compiler = Get-Item -LiteralPath $IsccPath
    $compilerVersion = & $compiler.FullName --version
    Assert-NativeSuccess 'Read the Inno Setup compiler engine version'
    if ($compilerVersion -ne $innoVersion) {
        throw "Expected Inno Setup ISCC.exe $innoVersion, found $compilerVersion at $compiler."
    }

    $compiled = Join-Path $work 'installer'
    $null = New-Item -ItemType Directory -Path $compiled
    $iss = Join-Path $PSScriptRoot 'PaperDropPreview.iss'
    & $compiler.FullName "--define=StageDir=$stage" "--define=BaseVersion=$appVersion" "--output-dir=$compiled" --no-signing $iss
    Assert-NativeSuccess 'Compile the installer with Inno Setup'
    $setup = Join-Path $compiled $script:PreviewSetupName
    Assert-X64GuiExe $setup
    $installerHash = (Get-FileHash -LiteralPath $setup -Algorithm SHA256).Hash.ToLowerInvariant()

    $null = New-Item -ItemType Directory -Path $output -Force
    Copy-Item -LiteralPath $setup -Destination (Join-Path $output $script:PreviewSetupName)
    $null = Assert-FileHash (Join-Path $output $script:PreviewSetupName) $installerHash
    [IO.File]::WriteAllText((Join-Path $output 'SHA256SUMS'), "$installerHash  $script:PreviewSetupName`n", [Text.Encoding]::ASCII)
    Write-PreviewJson (Join-Path $output 'build-info.json') ([ordered]@{
        sourceCommit = $commit
        sourceDirty = ($changes.Count -gt 0)
        packageVersion = $appVersion
        installerVersion = $appVersion
        python = $pythonVersion
        pillow = $pillowVersion
        pyinstaller = $versions[2]
        innoSetup = $compilerVersion
        architecture = 'x64'
        windowsBuild = $script:WindowsBuild
        installer = $script:PreviewSetupName
        installerSha256 = $installerHash
        installerSigned = $false
    })
    Write-Host "Installer and build metadata: $output"
    if (-not $KeepBuild) { Remove-Item -LiteralPath $work -Recurse -Force }
}
catch {
    Write-Warning "Build failed. Scratch directory retained for diagnostics: $work"
    $bootstrapLog = Join-Path $work 'install-inno.log'
    if (Test-Path -LiteralPath $bootstrapLog -PathType Leaf) { Get-Content -LiteralPath $bootstrapLog -Tail 35 | Write-Host }
    throw
}
finally {
    $env:PYINSTALLER_CONFIG_DIR = $oldPyInstallerCache
}
