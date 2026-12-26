#requires -Version 5.1
[CmdletBinding()]
param([string] $ScratchDirectory = [IO.Path]::GetTempPath(), [string] $PreviousInstallerPath)

Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'
. (Join-Path $PSScriptRoot 'Packaging-Common.ps1')

$root = Join-Path (Get-Item -LiteralPath $ScratchDirectory).FullName ('packaging checks ' + [guid]::NewGuid().ToString('N'))
$null = New-Item -ItemType Directory -Path $root
$checks = 0

function Assert-Rejected([scriptblock] $Action, [string] $MessagePattern) {
    try { $null = & $Action }
    catch {
        if ($_.Exception.Message -notmatch $MessagePattern) { throw }
        return
    }
    throw "Expected a failure matching: $MessagePattern"
}

try {
    foreach ($file in (Get-ChildItem -LiteralPath $PSScriptRoot -Filter '*.ps1' -File)) {
        $tokens = $parseErrors = $null
        $null = [System.Management.Automation.Language.Parser]::ParseFile($file.FullName, [ref]$tokens, [ref]$parseErrors)
        if ($parseErrors) { throw "PowerShell parse failed for $($file.Name): $parseErrors" }
        $checks++
    }

    $report = Join-Path $root 'smoke report.json'
    $flags = @('ok', 'registered', 'executed', 'pause_verified', 'resume_verified', 'removed')
    $expected = [ordered]@{ ok = $true; registered = $true; executed = $true; pause_verified = $true; resume_verified = $true; removed = $true }
    Assert-Rejected { Assert-PreviewSmokeReport $report $flags } 'did not write'
    $checks++
    Write-PreviewJson $report $expected
    $valid = Assert-PreviewSmokeReport $report $flags
    if (-not $valid.removed) { throw 'The validator did not return the parsed report.' }
    $checks++
    foreach ($bad in @('false', '"true"', '1', 'null')) {
        $expected.executed = (ConvertFrom-Json -InputObject $bad)
        Write-PreviewJson $report $expected
        Assert-Rejected { Assert-PreviewSmokeReport $report $flags } 'executed:true'
        $checks++
    }
    $expected.Remove('executed')
    $expected['Executed'] = $true
    Write-PreviewJson $report $expected
    Assert-Rejected { Assert-PreviewSmokeReport $report $flags } 'executed:true'
    $checks++
    foreach ($bad in @('[{"ok":true}]', 'true')) {
        [IO.File]::WriteAllText($report, $bad, [Text.UTF8Encoding]::new($false))
        Assert-Rejected { Assert-PreviewSmokeReport $report $flags } 'must be a UTF-8 JSON object'
        $checks++
    }
    $process = (Get-Process -Id $PID).Path
    Invoke-PreviewProcess $process @('-NoProfile', '-NonInteractive', '-Command', '"exit 0"')
    $checks++
    Assert-Rejected { Invoke-PreviewProcess $process @('-NoProfile', '-NonInteractive', '-Command', '"exit 7"') } 'exit 7'
    $checks++
    $exitCode = Invoke-PreviewProcess $process @('-NoProfile', '-NonInteractive', '-Command', '"exit 9"') -ExpectFailure
    if ($exitCode -ne 9) { throw 'The launcher did not preserve the expected nonzero exit code.' }
    $checks++
    Assert-Rejected { Invoke-PreviewProcess $process @('-NoProfile', '-NonInteractive', '-Command', '"exit 0"') -ExpectFailure } 'unexpectedly returned success'
    $checks++
    if ($PreviousInstallerPath) {
        $null = Assert-FileHash $PreviousInstallerPath $script:PreviousPreviewInstallerSha256
        Assert-X64GuiExe $PreviousInstallerPath
        $checks++
    }
}
finally { Remove-Item -LiteralPath $root -Recurse -Force }
Write-Host "Passed $checks packaging helper checks. No Windows install or Task Scheduler operations were tested here."