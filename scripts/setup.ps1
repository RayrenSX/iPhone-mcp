[CmdletBinding()]
param(
    [string]$Python,
    [string]$MirrorPath,
    [ValidateSet('on_demand', 'continuous')][string]$CaptureMode = 'continuous',
    [switch]$DeviceHubRuntime,
    [switch]$EnableAutomationApi,
    [switch]$SkipCodex,
    [switch]$SkipDoctor
)
$ErrorActionPreference = 'Stop'
$repoRoot = Split-Path $PSScriptRoot -Parent
if ($env:OS -ne 'Windows_NT') { throw 'This setup requires Windows 10/11 x64.' }
if ($DeviceHubRuntime -and (-not $MirrorPath -or $CaptureMode -ne 'continuous')) {
    throw 'Specify -MirrorPath for a known Device Hub build and select continuous capture.'
}

function Run-Checked([string]$Command, [string[]]$Arguments) {
    & $Command @Arguments
    if ($LASTEXITCODE -ne 0) { throw "Command failed (exit $LASTEXITCODE): $Command" }
}

$managedRuntime = $false
$runtimeFolder = Join-Path $env:LOCALAPPDATA 'iPhone-mcp'
$runtimeRecord = Join-Path $runtimeFolder 'runtime.json'
$saved = $null
if (Test-Path -LiteralPath $runtimeRecord -PathType Leaf) {
    try { $saved = Get-Content -LiteralPath $runtimeRecord -Raw | ConvertFrom-Json }
    catch { Write-Verbose 'Could not read the saved iPhoneMirror runtime selection.' }
}
$sessionId = [Diagnostics.Process]::GetCurrentProcess().SessionId
$running = @(Get-Process iPhoneMirror -ErrorAction SilentlyContinue | Where-Object SessionId -EQ $sessionId)
if (-not $MirrorPath) {
    if ($saved.deviceHubSha256 -and $saved.executable) { $MirrorPath = $saved.executable }
    elseif ($running.Count -gt 0) { $MirrorPath = $running[0].Path }
}
$savedDigest = $null
if ($MirrorPath) {
    $mirrorExe = (Resolve-Path -LiteralPath $MirrorPath).Path
    if ($DeviceHubRuntime -and [IO.Path]::GetFileName($mirrorExe) -ine 'iPhoneMirror.exe') {
        throw '-MirrorPath must point to the selected Device Hub build of iPhoneMirror.exe.'
    }
    $hasRuntimeMarker = Test-Path -LiteralPath (Join-Path (Split-Path $mirrorExe -Parent) 'mcp-runtime.json')
    if (-not $DeviceHubRuntime -and $saved.deviceHubSha256 -and $saved.executable -eq $mirrorExe) {
        $savedDigest = $saved.deviceHubSha256
        if ((Get-FileHash -LiteralPath $mirrorExe -Algorithm SHA256).Hash -ine $savedDigest) {
            throw 'The saved Device Hub build changed. Rerun setup.ps1 with -DeviceHubRuntime and -MirrorPath.'
        }
    }
    $managedRuntime = $DeviceHubRuntime -or $hasRuntimeMarker -or [bool]$savedDigest
    if ($managedRuntime -and ($running | Where-Object { $_.Path -ne $mirrorExe })) {
        throw 'Close the other iPhoneMirror installation normally before selecting this Device Hub build.'
    }
    if (-not $running -or $DeviceHubRuntime) {
        if ($managedRuntime) {
            Start-Process -FilePath $mirrorExe -ArgumentList '--automation-background' `
                -WorkingDirectory (Split-Path $mirrorExe -Parent) -WindowStyle Hidden
        }
        else { Start-Process -FilePath $mirrorExe -WindowStyle Hidden }
        Start-Sleep -Seconds 3
    }
}
if ($EnableAutomationApi -and -not $managedRuntime) { & "$PSScriptRoot/enable-api.ps1" }

$venvPython = Join-Path $repoRoot '.venv/Scripts/python.exe'
if (-not (Test-Path -LiteralPath $venvPython)) {
    if ($Python) {
        $pythonExe = (Get-Command $Python -ErrorAction Stop).Source
    } else {
        $pythonExe = $null
        foreach ($candidate in @('py', 'python', 'python3')) {
            $found = Get-Command $candidate -ErrorAction SilentlyContinue
            if (-not $found) { continue }
            $resolved = & $found.Source -c 'import sys; print(sys.executable) if sys.version_info >= (3, 11) else sys.exit(1)' 2>$null
            if ($LASTEXITCODE -eq 0 -and $resolved -and (Test-Path -LiteralPath "$resolved")) {
                $pythonExe = "$resolved"; break
            }
        }
        if (-not $pythonExe) { throw 'Install Python 3.11+ (recommended 3.13), then rerun. See docs/SETUP.md.' }
    }
    Run-Checked $pythonExe @('-c', 'import sys; assert sys.version_info >= (3,11), "Python 3.11+ required"')
    Run-Checked $pythonExe @('-m', 'venv', (Join-Path $repoRoot '.venv'))
}
Run-Checked $venvPython @('-m', 'pip', 'install', '-e', $repoRoot)
Run-Checked $venvPython @('-m', 'pip', 'check')

if ($managedRuntime) {
    $runtimeConfig = @{ executable = $mirrorExe }
    if ($savedDigest) { $runtimeConfig.deviceHubSha256 = $savedDigest }
    if ($DeviceHubRuntime) {
        @'
import asyncio
import os
from iphonemirror_mcp.runtime import RuntimeClient

async def probe():
    os.environ['IPHONEMIRROR_LOCAL_KEY_STORE'] = '1'
    os.environ.pop('IPHONEMIRROR_API_KEY', None)
    os.environ.pop('IPHONEMIRROR_API_URL', None)
    client = RuntimeClient()
    try:
        for _ in range(10):
            try:
                status = await client.app_status()
                catalog = await client.request('GET', 'hub/actions', timeout=3)
                actions = catalog.get('actions')
                if (status.get('managementVersion') == 1 and status.get('background')
                        and status.get('apiRunning') and not status.get('mainWindowVisible')
                        and isinstance(actions, dict) and 'capabilities' in actions):
                    return
            except (RuntimeError, ValueError):
                pass
            await asyncio.sleep(0.5)
        raise SystemExit('Could not verify the running Device Hub API in background mode.')
    finally:
        await client.close()

asyncio.run(asyncio.wait_for(probe(), timeout=25))
'@ | & $venvPython -
        if ($LASTEXITCODE -ne 0) { throw 'Could not verify the selected Device Hub runtime.' }
        $verifiedProcess = Get-Process iPhoneMirror -ErrorAction SilentlyContinue |
            Where-Object { $_.SessionId -eq $sessionId -and $_.Path -eq $mirrorExe }
        if (-not $verifiedProcess) { throw 'The selected iPhoneMirror executable did not remain running.' }
        $runtimeConfig.deviceHubSha256 = (Get-FileHash -LiteralPath $mirrorExe -Algorithm SHA256).Hash.ToLowerInvariant()
    }
    New-Item -ItemType Directory -Path $runtimeFolder -Force | Out-Null
    $temporaryRecord = Join-Path $runtimeFolder ([Guid]::NewGuid().ToString('N') + '.tmp')
    try {
        [IO.File]::WriteAllText($temporaryRecord, ($runtimeConfig | ConvertTo-Json), [Text.UTF8Encoding]::new($false))
        if (Test-Path -LiteralPath $runtimeRecord) { [IO.File]::Replace($temporaryRecord, $runtimeRecord, [NullString]::Value) }
        else { [IO.File]::Move($temporaryRecord, $runtimeRecord) }
    } finally {
        if (Test-Path -LiteralPath $temporaryRecord) { Remove-Item -LiteralPath $temporaryRecord }
    }
}

$artifactDir = Join-Path $repoRoot 'artifacts'
New-Item -ItemType Directory -Path $artifactDir -Force | Out-Null
$config = @{ mcpServers = @{ 'iphone-mcp' = @{ command = $venvPython; args = @('-m', 'iphonemirror_mcp', '--local-key-store') } } }
$config | ConvertTo-Json -Depth 6 | Set-Content -LiteralPath (Join-Path $artifactDir 'mcp-config.json') -Encoding UTF8
if (-not $SkipCodex) {
    $codexExe = (Get-Command codex -ErrorAction Stop).Source
    Run-Checked $codexExe @('mcp', 'add', 'iphone-mcp', '--', $venvPython, '-m', 'iphonemirror_mcp', '--local-key-store')
}
Write-Host 'MCP configured. Generated artifacts/mcp-config.json for other clients. Open a new Codex session.'
if (-not $SkipDoctor) {
    if ($managedRuntime) {
        Write-Host "Preparing capture mode: $CaptureMode"
        & $venvPython "$PSScriptRoot/start-runtime.py" --mode $CaptureMode
        if ($LASTEXITCODE -ne 0) { throw 'Background runtime start failed; see the MCP response above.' }
    }
    & $venvPython "$PSScriptRoot/doctor.py"
    if ($LASTEXITCODE -ne 0) { throw 'Configured, but device validation failed. Follow docs/SETUP.md and rerun doctor.py.' }
}
