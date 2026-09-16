param(
    [string]$InstallRoot = "C:\Users\91939\Documents\Evidence Collection on Agent\WorkspaceV7"
)

$ErrorActionPreference = "Stop"
Set-StrictMode -Version Latest

$SourceRoot = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
$Parent = Split-Path -Parent $InstallRoot
$Timestamp = (Get-Date).ToUniversalTime().ToString("yyyyMMdd-HHmmss-fff-UTC")
$LogDir = Join-Path $Parent "install-logs"
$LogPath = Join-Path $LogDir "workspace-v7-install-$Timestamp.log"
$Stage = Join-Path $Parent ".WorkspaceV7-stage-$Timestamp"
$Backup = Join-Path $Parent "WorkspaceV7-backup-$Timestamp"
$FrozenV63 = [IO.Path]::GetFullPath("C:\Users\91939\Documents\Evidence Collection on Agent\Agent")
$EchoRoot = [IO.Path]::GetFullPath("C:\Users\91939\Downloads\Echo-Music-main\Echo-Music-main")
$CanonicalInstall = [IO.Path]::GetFullPath($InstallRoot)
$CanonicalSource = [IO.Path]::GetFullPath($SourceRoot)

function Test-SameOrChild([string]$Candidate, [string]$Root) {
    $candidateFull = [IO.Path]::GetFullPath($Candidate).TrimEnd('\')
    $rootFull = [IO.Path]::GetFullPath($Root).TrimEnd('\')
    return $candidateFull.Equals($rootFull, [StringComparison]::OrdinalIgnoreCase) -or
        $candidateFull.StartsWith($rootFull + [IO.Path]::DirectorySeparatorChar, [StringComparison]::OrdinalIgnoreCase)
}

function Get-TreeFingerprint([string]$Root) {
    if (-not (Test-Path -LiteralPath $Root)) {
        return $null
    }
    $resolved = (Resolve-Path -LiteralPath $Root).Path.TrimEnd('\')
    $records = @()
    $totalBytes = [int64]0
    Get-ChildItem -LiteralPath $resolved -Recurse -File -Force |
        Sort-Object FullName |
        ForEach-Object {
            $relative = $_.FullName.Substring($resolved.Length).TrimStart('\').Replace('\', '/')
            $hash = (Get-FileHash -Algorithm SHA256 -LiteralPath $_.FullName).Hash.ToLowerInvariant()
            $records += "$relative`t$($_.Length)`t$hash"
            $totalBytes += [int64]$_.Length
        }
    $payload = [Text.Encoding]::UTF8.GetBytes(($records -join "`n"))
    $sha = [Security.Cryptography.SHA256]::Create()
    try {
        $digest = ([BitConverter]::ToString($sha.ComputeHash($payload))).Replace('-', '').ToLowerInvariant()
    }
    finally {
        $sha.Dispose()
    }
    return [PSCustomObject]@{
        file_count = $records.Count
        total_bytes = $totalBytes
        sha256 = $digest
    }
}

New-Item -ItemType Directory -Path $LogDir -Force | Out-Null
Start-Transcript -Path $LogPath -Force | Out-Null

function Fail([string]$Message) {
    throw $Message
}

try {
    Write-Host "AI Engineering Workspace V7 - transactional installer" -ForegroundColor Cyan
    Write-Host "Source:  $SourceRoot"
    Write-Host "Target:  $InstallRoot"
    Write-Host "Log:     $LogPath"

    if (Test-SameOrChild $CanonicalInstall $FrozenV63) {
        Fail "Refusing to install at or inside the frozen V6.3 Workspace."
    }
    if (Test-SameOrChild $CanonicalInstall $EchoRoot) {
        Fail "Refusing to install at or inside the Echo Music repository."
    }
    if ((Test-SameOrChild $CanonicalInstall $CanonicalSource) -or (Test-SameOrChild $CanonicalSource $CanonicalInstall)) {
        Fail "Source and installation directories must not overlap."
    }

    $Python = Get-Command python -ErrorAction Stop
    $Git = Get-Command git -ErrorAction Stop
    & $Python.Source -c "import sys; assert sys.version_info >= (3, 11), sys.version"
    if ($LASTEXITCODE -ne 0) { Fail "Python 3.11 or newer is required." }
    & $Git.Source --version
    if ($LASTEXITCODE -ne 0) { Fail "Git is unavailable." }

    & $Python.Source (Join-Path $SourceRoot "main.py") verify-release --root $SourceRoot
    if ($LASTEXITCODE -ne 0) { Fail "Source release manifest verification failed." }

    if (Test-Path -LiteralPath $Stage) { Remove-Item -LiteralPath $Stage -Recurse -Force }
    New-Item -ItemType Directory -Path $Stage -Force | Out-Null
    Get-ChildItem -LiteralPath $SourceRoot -Force | ForEach-Object {
        Copy-Item -LiteralPath $_.FullName -Destination $Stage -Recurse -Force
    }
    foreach ($Generated in @("runtime", "acceptance-logs")) {
        $GeneratedPath = Join-Path $Stage $Generated
        if (Test-Path -LiteralPath $GeneratedPath) {
            Remove-Item -LiteralPath $GeneratedPath -Recurse -Force
        }
    }
    Get-ChildItem -LiteralPath $Stage -Recurse -Directory -Force |
        Where-Object { $_.Name -eq "__pycache__" } |
        Remove-Item -Recurse -Force -ErrorAction SilentlyContinue
    Get-ChildItem -LiteralPath $Stage -Recurse -File -Force |
        Where-Object { $_.Extension -in @(".pyc", ".pyo") } |
        Remove-Item -Force -ErrorAction SilentlyContinue

    & $Python.Source (Join-Path $Stage "main.py") verify-release --root $Stage
    if ($LASTEXITCODE -ne 0) { Fail "Staged release manifest verification failed." }
    & $Python.Source (Join-Path $Stage "main.py") self-test --start-dir (Join-Path $Stage "tests")
    if ($LASTEXITCODE -ne 0) { Fail "Staged offline acceptance failed." }

    $RuntimeFingerprintBefore = Get-TreeFingerprint (Join-Path $InstallRoot "runtime")
    if ($null -ne $RuntimeFingerprintBefore) {
        Write-Host "Existing runtime detected: files=$($RuntimeFingerprintBefore.file_count) bytes=$($RuntimeFingerprintBefore.total_bytes) sha256=$($RuntimeFingerprintBefore.sha256)"
    }

    $MovedExisting = $false
    if (Test-Path -LiteralPath $InstallRoot) {
        Move-Item -LiteralPath $InstallRoot -Destination $Backup
        $MovedExisting = $true
    }
    try {
        Move-Item -LiteralPath $Stage -Destination $InstallRoot
        if ($MovedExisting -and $null -ne $RuntimeFingerprintBefore) {
            $BackupRuntime = Join-Path $Backup "runtime"
            $InstalledRuntime = Join-Path $InstallRoot "runtime"
            if (-not (Test-Path -LiteralPath $BackupRuntime)) {
                Fail "Previous runtime disappeared from the transactional backup."
            }
            Copy-Item -LiteralPath $BackupRuntime -Destination $InstalledRuntime -Recurse -Force
            $RuntimeFingerprintAfter = Get-TreeFingerprint $InstalledRuntime
            if ($null -eq $RuntimeFingerprintAfter -or
                $RuntimeFingerprintAfter.file_count -ne $RuntimeFingerprintBefore.file_count -or
                $RuntimeFingerprintAfter.total_bytes -ne $RuntimeFingerprintBefore.total_bytes -or
                $RuntimeFingerprintAfter.sha256 -ne $RuntimeFingerprintBefore.sha256) {
                Fail "Runtime preservation fingerprint mismatch; previous installation will be restored."
            }
            Write-Host "RUNTIME_PRESERVATION: PASS files=$($RuntimeFingerprintAfter.file_count) bytes=$($RuntimeFingerprintAfter.total_bytes) sha256=$($RuntimeFingerprintAfter.sha256)"
        }
    }
    catch {
        if (Test-Path -LiteralPath $InstallRoot) {
            Remove-Item -LiteralPath $InstallRoot -Recurse -Force
        }
        if ($MovedExisting -and (Test-Path -LiteralPath $Backup)) {
            Move-Item -LiteralPath $Backup -Destination $InstallRoot
        }
        throw
    }

    & $Python.Source (Join-Path $InstallRoot "main.py") verify-release --root $InstallRoot
    if ($LASTEXITCODE -ne 0) {
        if (Test-Path -LiteralPath $InstallRoot) {
            Remove-Item -LiteralPath $InstallRoot -Recurse -Force
        }
        if ($MovedExisting -and (Test-Path -LiteralPath $Backup)) {
            Move-Item -LiteralPath $Backup -Destination $InstallRoot
        }
        Fail "Installed release verification failed; previous installation restored."
    }

    Write-Host ""
    Write-Host "INSTALLATION_ACCEPTANCE: PASS" -ForegroundColor Green
    Write-Host "Installed: $InstallRoot"
    if ($MovedExisting) {
        Write-Host "Previous V7 backup preserved: $Backup"
    }
    Write-Host "Frozen V6.3 and Echo Music were not targeted."
}
catch {
    Write-Host ""
    Write-Host "INSTALLATION_ACCEPTANCE: FAIL" -ForegroundColor Red
    Write-Host $_.Exception.Message -ForegroundColor Red
    if (Test-Path -LiteralPath $Stage) {
        Remove-Item -LiteralPath $Stage -Recurse -Force -ErrorAction SilentlyContinue
    }
    exit 1
}
finally {
    Stop-Transcript | Out-Null
}
