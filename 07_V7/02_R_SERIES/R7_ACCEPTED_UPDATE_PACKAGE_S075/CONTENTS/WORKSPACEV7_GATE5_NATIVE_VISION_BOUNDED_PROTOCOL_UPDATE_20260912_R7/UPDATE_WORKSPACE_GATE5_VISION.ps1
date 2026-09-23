param(
    [string]$WorkspaceRoot = ""
)

Set-StrictMode -Version Latest
$ErrorActionPreference = "Stop"
# Read-only pre-install Python probes must not leave __pycache__ files in the live Workspace.
$env:PYTHONDONTWRITEBYTECODE = "1"

$PackageRoot = Split-Path -Parent $MyInvocation.MyCommand.Path
$ManifestPath = Join-Path $PackageRoot "UPDATE_MANIFEST.json"
$PayloadRoot = Join-Path $PackageRoot "payload"
$PythonRunner = Join-Path $PackageRoot "RUN_PYTHON_GATE.py"
if ([string]::IsNullOrWhiteSpace($WorkspaceRoot)) {
    $WorkspaceRoot = Join-Path $env:USERPROFILE "Documents\Evidence Collection on Agent\WorkspaceV7"
}
$WorkspaceRoot = [IO.Path]::GetFullPath($WorkspaceRoot)
$Timestamp = Get-Date -Format "yyyyMMdd-HHmmss"
$EvidenceRoot = Join-Path $PackageRoot ("run-evidence\" + $Timestamp)
New-Item -ItemType Directory -Path $EvidenceRoot -Force | Out-Null
$TranscriptPath = Join-Path $EvidenceRoot "UPDATE_TRANSCRIPT.log"
$TranscriptStarted = $false

$StageParent = Join-Path $env:TEMP ("WorkspaceV7-Gate5Vision-" + [guid]::NewGuid().ToString("N"))
$StageRoot = Join-Path $StageParent "implementation"
$BackupRoot = $null
$InstallStarted = $false
$Python = $null
$Manifest = $null
$ExitCode = 1

function Step([string]$Name) {
    Write-Host ""
    Write-Host ("========== {0} ==========" -f $Name) -ForegroundColor Cyan
}

function Get-Sha256([string]$Path) {
    return (Get-FileHash -LiteralPath $Path -Algorithm SHA256).Hash.ToLowerInvariant()
}

function Join-Relative([string]$Root, [string]$Relative) {
    return Join-Path $Root ($Relative.Replace('/', '\'))
}

function Invoke-AtomicReplace([string]$PreparedSource, [string]$Destination) {
    if (-not (Test-Path -LiteralPath $PreparedSource -PathType Leaf)) {
        throw "Atomic replace source is missing: $PreparedSource"
    }
    if (-not (Test-Path -LiteralPath $Destination -PathType Leaf)) {
        throw "Atomic replace destination is missing: $Destination"
    }
    $TransientBackup = $Destination + ".native-vision-swap-backup-" + [guid]::NewGuid().ToString("N")
    try {
        # Windows PowerShell 5.1 coerces bare $null passed to a .NET string parameter
        # into an empty string. File.Replace then rejects that empty backup path.
        # Use a real same-directory backup path and remove it after the atomic swap.
        [IO.File]::Replace($PreparedSource, $Destination, $TransientBackup)
    }
    finally {
        if (Test-Path -LiteralPath $TransientBackup -PathType Leaf) {
            Remove-Item -LiteralPath $TransientBackup -Force
        }
    }
}

function Test-AtomicReplacePrimitive {
    $ProbeRoot = Join-Path $EvidenceRoot "atomic-replace-probe"
    if (Test-Path -LiteralPath $ProbeRoot) { Remove-Item -LiteralPath $ProbeRoot -Recurse -Force }
    New-Item -ItemType Directory -Path $ProbeRoot -Force | Out-Null
    $Destination = Join-Path $ProbeRoot "destination.bin"
    $Forward = Join-Path $ProbeRoot "forward.bin"
    $Restore = Join-Path $ProbeRoot "restore.bin"
    $OldBytes = [Text.Encoding]::UTF8.GetBytes("WORKSPACE-V7-OLD")
    $NewBytes = [Text.Encoding]::UTF8.GetBytes("WORKSPACE-V7-NEW")
    try {
        [IO.File]::WriteAllBytes($Destination, $OldBytes)
        [IO.File]::WriteAllBytes($Forward, $NewBytes)
        $OldHash = Get-Sha256 $Destination
        $NewHash = Get-Sha256 $Forward
        Invoke-AtomicReplace $Forward $Destination
        if ((Get-Sha256 $Destination) -ne $NewHash) {
            throw "Atomic replace forward probe produced unexpected destination bytes."
        }
        [IO.File]::WriteAllBytes($Restore, $OldBytes)
        Invoke-AtomicReplace $Restore $Destination
        if ((Get-Sha256 $Destination) -ne $OldHash) {
            throw "Atomic replace rollback probe produced unexpected destination bytes."
        }
        $Residue = @(Get-ChildItem -LiteralPath $ProbeRoot -File | Where-Object { $_.Name -like '*.native-vision-swap-backup-*' })
        if ($Residue.Count -ne 0) {
            throw "Atomic replace probe left transient backup residue."
        }
        Write-Host "Atomic replace primitive: PASS" -ForegroundColor Green
    }
    finally {
        if (Test-Path -LiteralPath $ProbeRoot) {
            Remove-Item -LiteralPath $ProbeRoot -Recurse -Force
        }
    }
}

function Recover-KnownFailedUpdateResidue {
    # Before deleting anything, prove every update-owned live destination is still
    # the exact old preimage. Only the two known R3 temp suffixes are eligible.
    foreach ($Item in $Manifest.files) {
        $Relative = [string]$Item.path
        $Destination = Join-Relative $WorkspaceRoot $Relative
        if ([string]$Item.action -eq "replace") {
            if (-not (Test-Path -LiteralPath $Destination -PathType Leaf)) {
                throw ("Residue recovery blocked; required live preimage file is missing: {0}" -f $Relative)
            }
            if ((Get-Sha256 $Destination) -ne [string]$Item.pre_sha256) {
                throw ("Residue recovery blocked; live file is not the sealed preimage: {0}" -f $Relative)
            }
            if ((Get-Item -LiteralPath $Destination).Length -ne [int64]$Item.pre_size_bytes) {
                throw ("Residue recovery blocked; live file size is not the sealed preimage: {0}" -f $Relative)
            }
        }
        elseif ([string]$Item.action -eq "create") {
            if (Test-Path -LiteralPath $Destination) {
                throw ("Residue recovery blocked; update-owned created file exists: {0}" -f $Relative)
            }
        }
        else {
            throw ("Unsupported update action during residue recovery: {0}" -f $Item.action)
        }
    }

    $ValidatedResidue = @()
    foreach ($Item in $Manifest.files) {
        $Relative = [string]$Item.path
        $Destination = Join-Relative $WorkspaceRoot $Relative
        $InstallTemp = $Destination + ".native-vision-update-tmp"
        if (Test-Path -LiteralPath $InstallTemp -PathType Leaf) {
            if ((Get-Sha256 $InstallTemp) -ne [string]$Item.post_sha256 -or
                (Get-Item -LiteralPath $InstallTemp).Length -ne [int64]$Item.post_size_bytes) {
                throw ("Residue recovery blocked; install temp is not the sealed candidate: {0}" -f $InstallTemp)
            }
            $ValidatedResidue += $InstallTemp
        }
        $RollbackTemp = $Destination + ".rollback-tmp"
        if (Test-Path -LiteralPath $RollbackTemp -PathType Leaf) {
            if ([string]$Item.action -ne "replace") {
                throw ("Residue recovery blocked; unexpected rollback temp for create action: {0}" -f $RollbackTemp)
            }
            if ((Get-Sha256 $RollbackTemp) -ne [string]$Item.pre_sha256 -or
                (Get-Item -LiteralPath $RollbackTemp).Length -ne [int64]$Item.pre_size_bytes) {
                throw ("Residue recovery blocked; rollback temp is not the sealed preimage: {0}" -f $RollbackTemp)
            }
            $ValidatedResidue += $RollbackTemp
        }
    }

    foreach ($Path in $ValidatedResidue) {
        Remove-Item -LiteralPath $Path -Force
        Write-Host ("Removed verified failed-update residue: {0}" -f $Path) -ForegroundColor Yellow
    }
    Write-Host ("Verified failed-update residue cleanup complete; files_removed={0}" -f $ValidatedResidue.Count) -ForegroundColor Green
}

function Invoke-Python([string]$WorkingDirectory, [string[]]$Arguments, [string]$LogName) {
    $LogPath = Join-Path $EvidenceRoot $LogName
    Write-Host ("[PYTHON] {0}" -f ($Arguments -join ' ')) -ForegroundColor DarkCyan
    if (-not (Test-Path -LiteralPath $PythonRunner -PathType Leaf)) {
        throw "Verified Python gate runner is missing: $PythonRunner"
    }
    & $Python $PythonRunner --cwd $WorkingDirectory --log $LogPath -- @Arguments
    $rc = $LASTEXITCODE
    if ($rc -ne 0) {
        throw ("Python gate failed with exit code {0}: {1}; evidence={2}" -f $rc, ($Arguments -join ' '), $LogPath)
    }
}

function Assert-TestCount([string]$LogName, [int]$Expected) {
    $LogPath = Join-Path $EvidenceRoot $LogName
    $Pattern = "^Ran {0} tests in " -f $Expected
    if (-not (Select-String -LiteralPath $LogPath -Pattern $Pattern -Quiet)) {
        throw ("Offline suite did not emit the exact expected test count {0}: {1}" -f $Expected, $LogPath)
    }
    Write-Host ("Exact test-count seal: {0}/{0}" -f $Expected) -ForegroundColor Green
}

function Assert-LivePreimage {
    if (-not (Test-Path -LiteralPath $WorkspaceRoot -PathType Container)) {
        throw "WorkspaceV7 root does not exist: $WorkspaceRoot"
    }
    $LiveManifestPath = Join-Path $WorkspaceRoot "RELEASE_MANIFEST.json"
    if (-not (Test-Path -LiteralPath $LiveManifestPath -PathType Leaf)) {
        throw "Live RELEASE_MANIFEST.json is missing."
    }
    $LiveManifestFileSha = Get-Sha256 $LiveManifestPath
    if ($LiveManifestFileSha -ne [string]$Manifest.expected_release_manifest_file_sha256) {
        throw "Live RELEASE_MANIFEST.json file SHA-256 differs from the sealed preimage."
    }
    $LiveRelease = Get-Content -LiteralPath $LiveManifestPath -Raw | ConvertFrom-Json
    if ([string]$LiveRelease.release_id -ne [string]$Manifest.expected_release_id) {
        throw ("Unexpected live release ID: {0}" -f $LiveRelease.release_id)
    }
    if ([string]$LiveRelease.manifest_sha256 -ne [string]$Manifest.expected_release_manifest_seal) {
        throw "Live release manifest internal seal differs from the expected preimage."
    }
    foreach ($Item in $Manifest.files) {
        $Destination = Join-Relative $WorkspaceRoot ([string]$Item.path)
        if ([string]$Item.action -eq "replace") {
            if (-not (Test-Path -LiteralPath $Destination -PathType Leaf)) {
                throw ("Required preimage file is missing: {0}" -f $Item.path)
            }
            if ((Get-Sha256 $Destination) -ne [string]$Item.pre_sha256) {
                throw ("Required preimage hash differs: {0}" -f $Item.path)
            }
            if ((Get-Item -LiteralPath $Destination).Length -ne [int64]$Item.pre_size_bytes) {
                throw ("Required preimage size differs: {0}" -f $Item.path)
            }
        }
        elseif ([string]$Item.action -eq "create") {
            if (Test-Path -LiteralPath $Destination) {
                throw ("New update-owned file already exists; refusing to overwrite unknown state: {0}" -f $Item.path)
            }
        }
        else {
            throw ("Unsupported update action: {0}" -f $Item.action)
        }
    }
}

function Assert-ActionPrecondition($Item) {
    $Relative = [string]$Item.path
    $Destination = Join-Relative $WorkspaceRoot $Relative
    if ([string]$Item.action -eq "replace") {
        if (-not (Test-Path -LiteralPath $Destination -PathType Leaf)) {
            throw ("Install precondition failed; required file is missing: {0}" -f $Relative)
        }
        if ((Get-Sha256 $Destination) -ne [string]$Item.pre_sha256) {
            throw ("Install precondition failed; file changed since the sealed preimage: {0}" -f $Relative)
        }
        if ((Get-Item -LiteralPath $Destination).Length -ne [int64]$Item.pre_size_bytes) {
            throw ("Install precondition failed; file size changed since the sealed preimage: {0}" -f $Relative)
        }
        return
    }
    if ([string]$Item.action -eq "create") {
        if (Test-Path -LiteralPath $Destination) {
            throw ("Install precondition failed; update-owned new file now exists: {0}" -f $Relative)
        }
        return
    }
    throw ("Unsupported update action: {0}" -f $Item.action)
}

function Copy-SealedReleaseToStage {
    New-Item -ItemType Directory -Path $StageRoot -Force | Out-Null
    $LiveRelease = Get-Content -LiteralPath (Join-Path $WorkspaceRoot "RELEASE_MANIFEST.json") -Raw | ConvertFrom-Json
    $count = 0
    foreach ($Record in $LiveRelease.files) {
        $Relative = [string]$Record.path
        $Source = Join-Relative $WorkspaceRoot $Relative
        $Destination = Join-Relative $StageRoot $Relative
        $Parent = Split-Path -Parent $Destination
        if (-not (Test-Path -LiteralPath $Parent)) { New-Item -ItemType Directory -Path $Parent -Force | Out-Null }
        Copy-Item -LiteralPath $Source -Destination $Destination -Force
        $count++
    }
    Copy-Item -LiteralPath (Join-Path $WorkspaceRoot "RELEASE_MANIFEST.json") -Destination (Join-Path $StageRoot "RELEASE_MANIFEST.json") -Force
    Write-Host ("Copied exactly {0} sealed release files into isolated stage." -f $count)
}

function Overlay-Payload([string]$Root) {
    foreach ($Item in $Manifest.files) {
        $Relative = [string]$Item.path
        $Source = Join-Relative $PayloadRoot $Relative
        $Destination = Join-Relative $Root $Relative
        $Parent = Split-Path -Parent $Destination
        if (-not (Test-Path -LiteralPath $Parent)) { New-Item -ItemType Directory -Path $Parent -Force | Out-Null }
        Copy-Item -LiteralPath $Source -Destination $Destination -Force
        if ((Get-Sha256 $Destination) -ne [string]$Item.post_sha256) {
            throw ("Stage payload hash mismatch after copy: {0}" -f $Relative)
        }
    }
}

function Backup-ReplacedFiles {
    $Container = Split-Path -Parent $WorkspaceRoot
    $script:BackupRoot = Join-Path $Container ("update-backups\" + [string]$Manifest.update_id + "-" + $Timestamp)
    New-Item -ItemType Directory -Path $script:BackupRoot -Force | Out-Null
    foreach ($Item in $Manifest.files) {
        if ([string]$Item.action -ne "replace") { continue }
        $Relative = [string]$Item.path
        $Source = Join-Relative $WorkspaceRoot $Relative
        $Destination = Join-Relative $script:BackupRoot $Relative
        $Parent = Split-Path -Parent $Destination
        if (-not (Test-Path -LiteralPath $Parent)) { New-Item -ItemType Directory -Path $Parent -Force | Out-Null }
        Copy-Item -LiteralPath $Source -Destination $Destination -Force
        if ((Get-Sha256 $Destination) -ne [string]$Item.pre_sha256) {
            throw ("Backup hash mismatch: {0}" -f $Relative)
        }
    }
    Copy-Item -LiteralPath $ManifestPath -Destination (Join-Path $script:BackupRoot "UPDATE_MANIFEST.json") -Force
    Write-Host ("Backup sealed at: {0}" -f $script:BackupRoot) -ForegroundColor Green
}

function Install-Payload {
    $NonManifest = @($Manifest.files | Where-Object { [string]$_.path -ne "RELEASE_MANIFEST.json" })
    $ManifestFile = @($Manifest.files | Where-Object { [string]$_.path -eq "RELEASE_MANIFEST.json" })
    $Ordered = @($NonManifest) + @($ManifestFile)
    foreach ($Item in $Ordered) {
        $Relative = [string]$Item.path
        Assert-ActionPrecondition $Item
        $Source = Join-Relative $PayloadRoot $Relative
        $Destination = Join-Relative $WorkspaceRoot $Relative
        $Parent = Split-Path -Parent $Destination
        if (-not (Test-Path -LiteralPath $Parent)) { New-Item -ItemType Directory -Path $Parent -Force | Out-Null }
        $TempDestination = $Destination + ".native-vision-update-tmp"
        if (Test-Path -LiteralPath $TempDestination) { Remove-Item -LiteralPath $TempDestination -Force }
        Copy-Item -LiteralPath $Source -Destination $TempDestination -Force
        if ((Get-Sha256 $TempDestination) -ne [string]$Item.post_sha256) {
            throw ("Install temporary hash mismatch: {0}" -f $Relative)
        }
        # Re-check immediately before the live write so drift during staging cannot be overwritten.
        Assert-ActionPrecondition $Item
        if ([string]$Item.action -eq "replace") {
            Invoke-AtomicReplace $TempDestination $Destination
        }
        else {
            [IO.File]::Move($TempDestination, $Destination)
        }
        if ((Get-Sha256 $Destination) -ne [string]$Item.post_sha256) {
            throw ("Installed hash mismatch: {0}" -f $Relative)
        }
        Write-Host ("Installed: {0}" -f $Relative)
    }
}

function Rollback-Live {
    if (-not $BackupRoot) { throw "Rollback requested without a sealed backup root." }
    Write-Host "ROLLBACK: restoring exact preimage..." -ForegroundColor Yellow
    foreach ($Item in $Manifest.files) {
        $Relative = [string]$Item.path
        $Destination = Join-Relative $WorkspaceRoot $Relative
        if ([string]$Item.action -eq "create") {
            if (Test-Path -LiteralPath $Destination) { Remove-Item -LiteralPath $Destination -Force }
            continue
        }
        $Backup = Join-Relative $BackupRoot $Relative
        if (-not (Test-Path -LiteralPath $Backup -PathType Leaf)) {
            throw ("Rollback backup file missing: {0}" -f $Relative)
        }
        $Parent = Split-Path -Parent $Destination
        if (-not (Test-Path -LiteralPath $Parent)) { New-Item -ItemType Directory -Path $Parent -Force | Out-Null }
        $TempDestination = $Destination + ".rollback-tmp"
        Copy-Item -LiteralPath $Backup -Destination $TempDestination -Force
        if ((Get-Sha256 $TempDestination) -ne [string]$Item.pre_sha256) {
            throw ("Rollback temporary hash mismatch: {0}" -f $Relative)
        }
        if (Test-Path -LiteralPath $Destination -PathType Leaf) {
            Invoke-AtomicReplace $TempDestination $Destination
        }
        else {
            [IO.File]::Move($TempDestination, $Destination)
        }
        if ((Get-Sha256 $Destination) -ne [string]$Item.pre_sha256) {
            throw ("Rollback installed hash mismatch: {0}" -f $Relative)
        }
    }
    Assert-LivePreimage
    Invoke-Python $WorkspaceRoot @("main.py", "verify-release", "--root", ".") "rollback-release-verification.log"
    Write-Host "ROLLBACK_VERIFICATION=PASS" -ForegroundColor Green
}

function Run-PreinstallGates([string]$Root, [string]$Prefix) {
    Write-Host "PREINSTALL: complete offline + real local-model + real-device visual gates." -ForegroundColor DarkCyan
    Invoke-Python $Root @("main.py", "verify-release", "--root", ".") ($Prefix + "-release-verification.log")
    Invoke-Python $Root @("-m", "compileall", "-q", "workspace", "tests", "main.py") ($Prefix + "-compileall.log")
    Invoke-Python $Root @("main.py", "self-test", "--start-dir", "tests", "--module-timeout", "300") ($Prefix + "-offline-suite.log")
    Assert-TestCount ($Prefix + "-offline-suite.log") ([int]$Manifest.expected_test_count)
    Invoke-Python $Root @("main.py", "validate-local-models", "--config", "examples\config\workspace.local-ollama.json", "--output-dir", (Join-Path $EvidenceRoot ($Prefix + "-local-models"))) ($Prefix + "-local-models.log")
    Invoke-Python $Root @("main.py", "validate-native-vision", "--config", "examples\config\workspace.local-ollama.json", "--output-dir", (Join-Path $EvidenceRoot ($Prefix + "-randomized-vision"))) ($Prefix + "-randomized-vision.log")
    Write-Host "PHONE READ-ONLY VISION CAPTURE: the Workspace will silently read one screenshot, foreground window, and UI hierarchy. No tap or app launch is expected." -ForegroundColor Yellow
    Invoke-Python $Root @("main.py", "native-vision-device-probe", "--config", "examples\config\workspace.local-ollama.json", "--output-dir", (Join-Path $EvidenceRoot ($Prefix + "-device-vision"))) ($Prefix + "-device-vision.log")
    $DependencyCode = "from workspace.echo_device_verify import _require_visual_dependencies; _require_visual_dependencies(); print('GATE5 VISUAL DEPENDENCIES: PASS')"
    Invoke-Python $Root @("-c", $DependencyCode) ($Prefix + "-gate5-visual-dependencies.log")
    $Gate5Probe = Join-Path $PackageRoot "tools\run_gate5_visual_navigation_probe.py"
    Invoke-Python $PackageRoot @($Gate5Probe, "--workspace-root", $Root, "--output-dir", (Join-Path $EvidenceRoot ($Prefix + "-gate5-visual-navigation"))) ($Prefix + "-gate5-visual-navigation.log")
}

function Run-PostinstallGates([string]$Root, [string]$Prefix) {
    # The complete suite still runs against the installed live root so path/runtime-boundary
    # defects remain detectable. Expensive model acceptance is not blindly duplicated: exact
    # release hashes prove the installed bytes are the preinstall-validated bytes. We then
    # re-prove the affected installed visual route, Gate-5 planner, and real ADB device access.
    Write-Host "POSTINSTALL: exact live release + complete suite + affected installed protocol checks." -ForegroundColor DarkCyan
    Invoke-Python $Root @("main.py", "verify-release", "--root", ".") ($Prefix + "-release-verification.log")
    Invoke-Python $Root @("-m", "compileall", "-q", "workspace", "tests", "main.py") ($Prefix + "-compileall.log")
    Invoke-Python $Root @("main.py", "self-test", "--start-dir", "tests", "--module-timeout", "300") ($Prefix + "-offline-suite.log")
    Assert-TestCount ($Prefix + "-offline-suite.log") ([int]$Manifest.expected_test_count)
    Invoke-Python $Root @("main.py", "validate-native-vision", "--config", "examples\config\workspace.local-ollama.json", "--output-dir", (Join-Path $EvidenceRoot ($Prefix + "-randomized-vision"))) ($Prefix + "-randomized-vision.log")
    $ReadOnlyProbe = Join-Path $PackageRoot "tools\run_readonly_device_capture.py"
    Invoke-Python $PackageRoot @($ReadOnlyProbe, "--workspace-root", $Root, "--output-dir", (Join-Path $EvidenceRoot ($Prefix + "-readonly-device"))) ($Prefix + "-readonly-device.log")
    $DependencyCode = "from workspace.echo_device_verify import _require_visual_dependencies; _require_visual_dependencies(); print('GATE5 VISUAL DEPENDENCIES: PASS')"
    Invoke-Python $Root @("-c", $DependencyCode) ($Prefix + "-gate5-visual-dependencies.log")
    $Gate5Probe = Join-Path $PackageRoot "tools\run_gate5_visual_navigation_probe.py"
    Invoke-Python $PackageRoot @($Gate5Probe, "--workspace-root", $Root, "--output-dir", (Join-Path $EvidenceRoot ($Prefix + "-gate5-visual-navigation"))) ($Prefix + "-gate5-visual-navigation.log")
}

try {
    try {
        Start-Transcript -Path $TranscriptPath -Force | Out-Null
        $TranscriptStarted = $true
    }
    catch {
        Write-Host ("Warning: PowerShell transcript unavailable; per-gate evidence logs remain enabled: {0}" -f $_.Exception.Message) -ForegroundColor Yellow
    }

    Step "1/10 Verify update package"
    if (-not (Test-Path -LiteralPath $ManifestPath -PathType Leaf)) { throw "UPDATE_MANIFEST.json is missing." }
    $PythonCommand = Get-Command python -ErrorAction Stop
    $Python = $PythonCommand.Source
    $BootstrapManifest = Get-Content -LiteralPath $ManifestPath -Raw | ConvertFrom-Json
    $RunnerRecord = @($BootstrapManifest.control_files | Where-Object { [string]$_.path -eq "RUN_PYTHON_GATE.py" })
    if ($RunnerRecord.Count -ne 1) { throw "Package manifest must seal exactly one RUN_PYTHON_GATE.py control file." }
    if (-not (Test-Path -LiteralPath $PythonRunner -PathType Leaf)) { throw "RUN_PYTHON_GATE.py is missing." }
    if ((Get-Sha256 $PythonRunner) -ne [string]$RunnerRecord[0].sha256) { throw "RUN_PYTHON_GATE.py hash differs from the package manifest." }
    if ((Get-Item -LiteralPath $PythonRunner).Length -ne [int64]$RunnerRecord[0].size_bytes) { throw "RUN_PYTHON_GATE.py size differs from the package manifest." }
    Invoke-Python $PackageRoot @((Join-Path $PackageRoot "VERIFY_UPDATE_PACKAGE.py"), "--root", $PackageRoot) "package-verification.log"
    $Manifest = Get-Content -LiteralPath $ManifestPath -Raw | ConvertFrom-Json
    if ([bool]$Manifest.echo_music_mutation_allowed) { throw "Package manifest illegally allows Echo Music mutation." }

    Step "1b/10 Production-shaped atomic replace primitive probe"
    Test-AtomicReplacePrimitive

    Step "2/10 Recover verified failed-update residue and verify exact live WorkspaceV7 preimage"
    Recover-KnownFailedUpdateResidue
    Assert-LivePreimage
    Invoke-Python $WorkspaceRoot @("main.py", "verify-release", "--root", ".") "preimage-release-verification.log"

    Step "3/10 Create isolated candidate from sealed release"
    Copy-SealedReleaseToStage
    Overlay-Payload $StageRoot
    Invoke-Python $StageRoot @("main.py", "verify-release", "--root", ".") "stage-initial-release-verification.log"

    Step "4/10 Quick authorized-device precheck"
    $DeviceCode = "from workspace.device_verify import find_adb,device_inventory,select_device; p=find_adb(); s=select_device(device_inventory(p)); print(s.reason); print('serial='+str(s.serial)); raise SystemExit(0 if s.ready else 11)"
    Invoke-Python $StageRoot @("-c", $DeviceCode) "device-precheck.log"

    Step "5/10 Run complete isolated pre-install gates (full acceptance)"
    Run-PreinstallGates $StageRoot "preinstall"

    Step "6/10 Re-verify live preimage after long gates"
    Assert-LivePreimage
    Invoke-Python $WorkspaceRoot @("main.py", "verify-release", "--root", ".") "preinstall-live-recheck.log"

    Step "7/10 Back up only replaced files"
    Backup-ReplacedFiles

    Step "8/10 Transactionally install sealed payload"
    $InstallStarted = $true
    Install-Payload

    Step "9/10 Run installed live-path and affected protocol gates"
    Run-PostinstallGates $WorkspaceRoot "postinstall"

    Step "10/10 Seal receipt"
    $Receipt = [ordered]@{
        schema = "workspace-v7-gate5-native-vision-update-receipt-1"
        update_id = [string]$Manifest.update_id
        completed_local = (Get-Date).ToString("o")
        workspace_root = $WorkspaceRoot
        target_release_id = [string]$Manifest.target_release_id
        target_release_manifest_seal = [string]$Manifest.target_release_manifest_seal
        exact_test_count = [int]$Manifest.expected_test_count
        backup_root = $BackupRoot
        evidence_root = $EvidenceRoot
        echo_music_modified = $false
        automatic_task_resume = $false
        automatic_task_resume_reason = [string]$Manifest.automatic_task_resume_reason
        goal_achieved = $true
    }
    $ReceiptJson = $Receipt | ConvertTo-Json -Depth 8
    $ReceiptPath = Join-Path $EvidenceRoot "SUCCESS_RECEIPT.json"
    [IO.File]::WriteAllText($ReceiptPath, $ReceiptJson + [Environment]::NewLine, [Text.UTF8Encoding]::new($false))
    $InstalledReceiptDir = Join-Path $WorkspaceRoot ("acceptance-logs\updates\" + [string]$Manifest.update_id + "-" + $Timestamp)
    New-Item -ItemType Directory -Path $InstalledReceiptDir -Force | Out-Null
    Copy-Item -LiteralPath $ReceiptPath -Destination (Join-Path $InstalledReceiptDir "SUCCESS_RECEIPT.json") -Force

    Write-Host "" 
    Write-Host "GOAL_ACHIEVED=YES" -ForegroundColor Green
    Write-Host ("TARGET_RELEASE={0}" -f $Manifest.target_release_id) -ForegroundColor Green
    Write-Host ("EVIDENCE={0}" -f $EvidenceRoot)
    Write-Host "TASK_RESUME=NOT_APPLICABLE_NO_EXACT_BLOCKED_TASK_SEALED"
    $ExitCode = 0
}
catch {
    Write-Host "" 
    Write-Host ("UPDATE_BLOCKED: {0}" -f $_.Exception.Message) -ForegroundColor Red
    if ($InstallStarted) {
        try {
            Rollback-Live
        }
        catch {
            Write-Host ("ROLLBACK_VERIFICATION=FAILED: {0}" -f $_.Exception.Message) -ForegroundColor Red
            Write-Host "LIVE_WORKSPACE_STATE=UNKNOWN_REQUIRES_EVIDENCE_REVIEW" -ForegroundColor Red
        }
    }
    else {
        Write-Host "LIVE_WORKSPACE_MODIFIED=NO" -ForegroundColor Yellow
    }
    Write-Host "GOAL_ACHIEVED=NO" -ForegroundColor Red
    Write-Host ("EVIDENCE={0}" -f $EvidenceRoot)
    $ExitCode = 1
}
finally {
    if (Test-Path -LiteralPath $StageParent) {
        try { Remove-Item -LiteralPath $StageParent -Recurse -Force } catch { Write-Host "Warning: isolated stage cleanup failed." -ForegroundColor Yellow }
    }
    if ($TranscriptStarted) {
        try { Stop-Transcript | Out-Null } catch { Write-Host "Warning: transcript shutdown failed." -ForegroundColor Yellow }
    }
}

exit $ExitCode
