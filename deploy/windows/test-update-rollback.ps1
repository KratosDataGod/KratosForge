<#
.SYNOPSIS
  Checks on a Windows PC that an update whose engine never answers puts the previous build back
  (EA-024). Run it with -DryRun first: that prints every step and changes nothing.

.DESCRIPTION
  Run as yourself (not elevated), with KratosForge closed, on a PC or Windows account that follows
  the Preview channel. See docs/release-management/update-rollback-check.md.

  What the app does (app/src-tauri/src/main.rs, update_app, check_components, watch_start): an update
  keeps the running exe as kratosforge.exe.old, puts the new build in its place and starts it with
  --updated-to <commit>. Once the new build's window is up it writes <data>\update-started and gives
  its engine 20 minutes to answer. If the engine hasn't answered by then, the new build moves itself
  to kratosforge.exe.failed, moves kratosforge.exe.old back to kratosforge.exe, adds its commit to
  "failed" in <data>\update-state.json, starts the previous build and closes.

  What this script does, in that order:
    1. Checks, changing nothing: Windows, not elevated, KratosForge closed, the Preview channel (it
       refuses Stable, and a PC whose policy turns updates off), no Prod workspace on record, no
       sign-in to a tenant other than -TestTenant, nothing under OneDrive, no update left half done.
    2. Backs up kratosforge.exe, update-state.json and update-started to its work folder
       (default %TEMP%\kf-rollback-check, which must be on C: and outside OneDrive).
    3. Puts a stand-in engine in place for the test build only: <data>\engine\<commit>\python.exe
       becomes a tiny program, built here from four lines of C#, that waits and never answers. The
       app has no setting that makes its engine stay silent, so this is how the test build gets an
       engine that never answers. The real python.exe, if there is one, is backed up first.
    4. Does what the updater does: kratosforge.exe becomes kratosforge.exe.old, the test build
       becomes kratosforge.exe, and it is started with --updated-to <commit>.
    5. Waits up to -TimeoutMinutes (default 30) and reports PASS or FAIL, naming every file it
       looked at.
    6. Ends the stand-in engine and puts the engine folder back as it was.
  The rest (the exe, update-state.json, update-started) stays as the check left it, so you can look
  at it. -Undo puts it back from the work folder. It never touches OneDrive, Fabric or policy files,
  and it prints no setting values, sign-ins or tokens.

  Exit codes: 0 PASS (or a dry run or undo that went through), 1 FAIL, 2 refused.

.PARAMETER TestBuild
  The test build: a kratosforge.exe, or a KratosForge MSI (its exe is unpacked into the work folder
  with an administrative install, msiexec /a, which installs nothing).

.PARAMETER TestCommit
  The test build's commit (40 hex digits). The build must have been built with it
  (FABRIC_RELEASE_COMMIT), as CI builds are: a local build without one never rolls back.

.PARAMETER AppPath
  The installed exe the check replaces. Default: the MSI's, %LOCALAPPDATA%\Programs\KratosForge\kratosforge.exe.

.PARAMETER TestTenant
  The test tenant (id or domain) this Windows account signs in to, if it is signed in at all. It must
  match sign_in_tenant in the app's settings; it is compared, never printed.

.PARAMETER DryRun
  Runs the checks and prints every step it would take. Changes nothing.

.PARAMETER Undo
  Puts back what an earlier run changed, from the work folder's run.json and backups.

.EXAMPLE
  .\test-update-rollback.ps1 -TestBuild C:\kf-test\kratosforge.exe -TestCommit 0123456789abcdef0123456789abcdef01234567 -DryRun

.EXAMPLE
  .\test-update-rollback.ps1 -TestBuild C:\kf-test\kratosforge.exe -TestCommit 0123456789abcdef0123456789abcdef01234567

.EXAMPLE
  .\test-update-rollback.ps1 -Undo
#>
[CmdletBinding(DefaultParameterSetName = "Run")]
param(
    [Parameter(Mandatory, ParameterSetName = "Run")] [string] $TestBuild,
    [Parameter(Mandatory, ParameterSetName = "Run")] [string] $TestCommit,
    [Parameter(ParameterSetName = "Run")] [string] $AppPath = (Join-Path "$env:LOCALAPPDATA" "Programs\KratosForge\kratosforge.exe"),
    [Parameter(ParameterSetName = "Run")] [string] $TestTenant = "",
    [Parameter(ParameterSetName = "Run")] [ValidateRange(21, 180)] [int] $TimeoutMinutes = 30,
    [Parameter(ParameterSetName = "Run")] [switch] $Yes,
    [Parameter(Mandatory, ParameterSetName = "Undo")] [switch] $Undo,
    [string] $WorkDir = (Join-Path ([IO.Path]::GetTempPath()) "kf-rollback-check"),
    [switch] $DryRun
)
$ErrorActionPreference = "Stop"
Set-StrictMode -Version Latest

$DataDir = Join-Path "$env:LOCALAPPDATA" "FabricDesktop"
$RunFile = Join-Path $WorkDir "run.json"
$BackupDir = Join-Path $WorkDir "backup"
$Looked = New-Object System.Collections.Generic.List[string]

function Stop-Refused([string] $Why, [string] $Left = "") {
    Write-Host "REFUSED: $Why"
    if ($Left) { Write-Host "Nothing in the app was changed. $Left" } else { Write-Host "Nothing was changed." }
    exit 2
}

# Every change goes through here: a dry run prints it and does nothing.
function Step([string] $What, [scriptblock] $Do) {
    if ($DryRun) { Write-Host "[dry run] would $What"; return }
    Write-Host "-> $What"
    & $Do
}

function Write-Utf8([string] $Path, [string] $Text) {
    # No byte-order mark: the app reads these files with serde_json.
    [IO.File]::WriteAllText($Path, $Text, (New-Object System.Text.UTF8Encoding $false))
}

function Read-Json([string] $Path) {
    $Looked.Add($Path)
    if (-not (Test-Path -LiteralPath $Path -PathType Leaf)) { return $null }
    try { return ((Get-Content -LiteralPath $Path -Raw) -replace "^\uFEFF", "") | ConvertFrom-Json } catch { return $null }
}

function Get-Field($Object, [string] $Name) {
    if ($null -eq $Object -or $Object -isnot [psobject]) { return $null }
    $prop = $Object.PSObject.Properties[$Name]
    if ($prop) { return $prop.Value }
    return $null
}

function Get-Hash([string] $Path) {
    if (-not (Test-Path -LiteralPath $Path -PathType Leaf)) { return $null }
    try { return (Get-FileHash -LiteralPath $Path -Algorithm SHA256).Hash.ToLowerInvariant() } catch { return $null }
}

# An exe's bytes as text, to find which commit it was built from: the shell keeps its commit as text
# (env!("FABRIC_BUILD_COMMIT")).
function Get-ExeText([string] $Exe) { [Text.Encoding]::ASCII.GetString([IO.File]::ReadAllBytes($Exe)) }
function Test-Names([string] $Text, [string] $Commit) { $Text.IndexOf($Commit, [StringComparison]::OrdinalIgnoreCase) -ge 0 }

function Read-Text([string] $Path) {
    try { if (Test-Path -LiteralPath $Path -PathType Leaf) { return (Get-Content -LiteralPath $Path -Raw).Trim() } } catch { }
    return ""
}

function Get-OneDriveRoots {
    $roots = @($env:OneDrive, $env:OneDriveCommercial, $env:OneDriveConsumer)
    $accounts = "HKCU:\Software\Microsoft\OneDrive\Accounts"
    if (Test-Path $accounts) {
        foreach ($key in @(Get-ChildItem $accounts -ErrorAction SilentlyContinue)) {
            $folder = (Get-ItemProperty -LiteralPath $key.PSPath -ErrorAction SilentlyContinue)
            if ($folder -and $folder.PSObject.Properties["UserFolder"]) { $roots += $folder.UserFolder }
        }
    }
    return @($roots | Where-Object { $_ } | ForEach-Object { $_.TrimEnd("\") })
}

function Test-InOneDrive([string] $Path) {
    $full = [IO.Path]::GetFullPath($Path)
    foreach ($root in (Get-OneDriveRoots)) {
        if ($full.Equals($root, [StringComparison]::OrdinalIgnoreCase) -or
            $full.StartsWith("$root\", [StringComparison]::OrdinalIgnoreCase)) { return $true }
    }
    return $false
}

function Get-AppProcesses([string] $Exe) {
    @(Get-Process -Name kratosforge, fabric-desktop -ErrorAction SilentlyContinue |
        Where-Object { $_.Path -and $_.Path.Equals($Exe, [StringComparison]::OrdinalIgnoreCase) })
}

function Get-ProcessesFrom([string] $Exe) {
    $leaf = [IO.Path]::GetFileNameWithoutExtension($Exe)
    @(Get-Process -Name $leaf -ErrorAction SilentlyContinue |
        Where-Object { $_.Path -and $_.Path.Equals($Exe, [StringComparison]::OrdinalIgnoreCase) })
}

function Save-Run($Run) {
    if (-not $DryRun) { Write-Utf8 $RunFile ($Run | ConvertTo-Json -Depth 5) }
}

# ---- The checks shared by a run and an undo.

if ($env:OS -ne "Windows_NT") { Stop-Refused "this check runs on Windows only." }
$principal = New-Object Security.Principal.WindowsPrincipal ([Security.Principal.WindowsIdentity]::GetCurrent())
if ($principal.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) {
    Stop-Refused "run it as yourself, not as administrator: the app updates itself as the person who runs it."
}
$WorkDir = [IO.Path]::GetFullPath($WorkDir)
if (-not $WorkDir.StartsWith("C:\", [StringComparison]::OrdinalIgnoreCase)) {
    Stop-Refused "the work folder must be on C: ($WorkDir)."
}
if ((Split-Path -Leaf $WorkDir) -ne "kf-rollback-check") {
    Stop-Refused "the work folder must be a folder of its own named kf-rollback-check ($WorkDir)."
}
if (Test-InOneDrive $WorkDir) { Stop-Refused "the work folder is under OneDrive ($WorkDir)." }
if (Test-InOneDrive $DataDir) { Stop-Refused "the app's data folder is under OneDrive ($DataDir)." }

# ---- Undo.

function Restore-File([string] $Backup, [string] $Target, [bool] $Existed, [string] $What) {
    if ($Existed) {
        if ((Get-Hash $Target) -ne (Get-Hash $Backup)) {
            Step "put $What back from $Backup" { Copy-Item -LiteralPath $Backup -Destination $Target -Force }
        }
    } elseif (Test-Path -LiteralPath $Target) {
        Step "remove $Target, which wasn't there before the check" { Remove-Item -LiteralPath $Target -Force }
    }
}

function Restore-Engine($Run) {
    $python = Join-Path $Run.engineDir "python.exe"
    foreach ($p in (Get-ProcessesFrom $python)) {
        if ((Get-Hash $python) -eq $Run.standInHash) {
            Step "end the stand-in engine (process $($p.Id))" { Stop-Process -Id $p.Id -Force }
        }
    }
    if ((Get-Hash $python) -eq $Run.standInHash) {
        if ($Run.pythonExisted) {
            Step "put the engine's python.exe back from $BackupDir\python.exe" {
                Start-Sleep -Seconds 1
                Copy-Item -LiteralPath (Join-Path $BackupDir "python.exe") -Destination $python -Force
            }
        } else {
            Step "remove the stand-in engine $python" { Start-Sleep -Seconds 1; Remove-Item -LiteralPath $python -Force }
        }
    }
    if ($Run.engineDirCreated -and (Test-Path -LiteralPath $Run.engineDir)) {
        Step "remove the engine folder the check made, $($Run.engineDir), if nothing else is in it" {
            if (@(Get-ChildItem -LiteralPath $Run.engineDir -Force).Count -eq 0) { Remove-Item -LiteralPath $Run.engineDir -Force }
        }
    }
}

if ($Undo) {
    $run = Read-Json $RunFile
    if (-not $run) { Stop-Refused "there is no run to undo ($RunFile not found)." }
    $exe = $run.appPath
    $old = $exe -replace "\.exe$", ".exe.old"
    $failed = $exe -replace "\.exe$", ".exe.failed"
    foreach ($p in @(Get-AppProcesses $exe)) {
        Step "close KratosForge (process $($p.Id), $exe)" { Stop-Process -Id $p.Id -Force; Start-Sleep -Seconds 2 }
    }
    Restore-Engine $run
    # The exe: the previous build back at its name, and only the copies this check made removed.
    $movedBack = $false
    if ((Get-Hash $exe) -ne $run.previousHash) {
        if ((Get-Hash $old) -eq $run.previousHash) {
            $movedBack = $true
            Step "remove the test build at $exe" { if (Test-Path -LiteralPath $exe) { Remove-Item -LiteralPath $exe -Force } }
            Step "move $old back to $exe" { Move-Item -LiteralPath $old -Destination $exe }
        } else {
            Step "put the previous build back from $BackupDir\kratosforge.exe" {
                Copy-Item -LiteralPath (Join-Path $BackupDir "kratosforge.exe") -Destination $exe -Force
            }
        }
    }
    foreach ($left in @($old, $failed)) {
        if ($movedBack -and $left -eq $old) { continue }
        $hash = Get-Hash $left
        if ($hash -and ($hash -eq $run.testHash -or $hash -eq $run.previousHash)) {
            Step "remove $left (a copy of the previous or the test build)" { Remove-Item -LiteralPath $left -Force }
        }
    }
    # update-state.json: only the test commit comes off the "failed" list; what the app wrote since is kept.
    $statePath = Join-Path $DataDir "update-state.json"
    $state = Read-Json $statePath
    $list = @(Get-Field $state "failed")
    if ($list -contains $run.testCommit) {
        Step "take build $($run.testCommit.Substring(0, 7)) off the failed list in $statePath" {
            $state.failed = @($list | Where-Object { $_ -ne $run.testCommit })
            Write-Utf8 $statePath ($state | ConvertTo-Json -Depth 20)
        }
    }
    Restore-File (Join-Path $BackupDir "update-started") (Join-Path $DataDir "update-started") ([bool] $run.markerExisted) "update-started"
    Step "mark the run as undone in $RunFile" { Move-Item -LiteralPath $RunFile -Destination (Join-Path $WorkDir "run.undone.json") -Force }
    if ($DryRun) { Write-Host "Dry run done: nothing was changed. Run it again without -DryRun to undo." }
    else { Write-Host "Undo done. Backups are kept in $BackupDir; delete $WorkDir when you no longer need them." }
    exit 0
}

# ---- A run: checks first, changing nothing.

if (Test-Path -LiteralPath $RunFile) {
    Stop-Refused "an earlier run hasn't been undone ($RunFile). Run this script with -Undo first."
}
if ($TestCommit -notmatch "^[0-9a-fA-F]{40}$") { Stop-Refused "-TestCommit must be a 40-digit commit." }
$TestCommit = $TestCommit.ToLowerInvariant()
$AppPath = [IO.Path]::GetFullPath($AppPath)
if (@("kratosforge.exe", "fabric-desktop.exe") -notcontains (Split-Path -Leaf $AppPath)) {
    Stop-Refused "-AppPath must be the installed kratosforge.exe ($AppPath)."
}
if (-not (Test-Path -LiteralPath $AppPath -PathType Leaf)) { Stop-Refused "there is no installed build at $AppPath." }
if (Test-InOneDrive $AppPath) { Stop-Refused "the installed build is under OneDrive ($AppPath)." }
if ($AppPath.StartsWith("$env:ProgramFiles\", [StringComparison]::OrdinalIgnoreCase) -or
    (${env:ProgramFiles(x86)} -and $AppPath.StartsWith("${env:ProgramFiles(x86)}\", [StringComparison]::OrdinalIgnoreCase))) {
    Stop-Refused "the installed build is in Program Files, where IT deploys it; it doesn't update itself there."
}
$TestBuild = [IO.Path]::GetFullPath($TestBuild)
if (-not (Test-Path -LiteralPath $TestBuild -PathType Leaf)) { Stop-Refused "there is no test build at $TestBuild." }
if (Test-InOneDrive $TestBuild) { Stop-Refused "the test build is under OneDrive; copy it to a folder on C: first ($TestBuild)." }
if ($TestBuild -notmatch "\.(exe|msi)$") { Stop-Refused "-TestBuild must be an .exe or .msi." }
if ($env:FABRIC_DESKTOP_PYTHON) {
    Stop-Refused "FABRIC_DESKTOP_PYTHON is set, so the app wouldn't use its own engine. Remove it and open a new PowerShell."
}
if (@(Get-Process -Name kratosforge, fabric-desktop -ErrorAction SilentlyContinue).Count) {
    Stop-Refused "close KratosForge first."
}

# The channel, as the shell decides it (main.rs channel, policy_registry.rs): Group Policy, then the
# policy file (or its last good copy), then the person's setting; anything but "preview" is Stable.
$gpKey = "HKLM:\Software\Policies\KratosBI\KratosForge"
$Looked.Add($gpKey)
$gp = Get-ItemProperty -LiteralPath $gpKey -ErrorAction SilentlyContinue
$policyPath = Join-Path "$env:ProgramData" "FabricDesktop\policy.json"
$policy = Read-Json $policyPath
if ($null -eq $policy -and (Test-Path -LiteralPath $policyPath)) { $policy = Read-Json (Join-Path $DataDir "policy-last-good.json") }
$settings = Read-Json (Join-Path $DataDir "app-settings.json")
$policyChannel = Get-Field $gp "channel"
if (-not $policyChannel) { $policyChannel = Get-Field $policy "channel" }
if ($policyChannel) {
    if ($policyChannel -ne "preview") { Stop-Refused "this PC's policy puts it on the Stable channel. Use a PC or account on Preview." }
} elseif ((Get-Field $settings "channel") -ne "preview") {
    Stop-Refused "this account follows the Stable channel. Choose Preview in Settings first, or use a test account on Preview."
}
if ((Get-Field $gp "auto_update") -eq 0 -or (Get-Field $policy "auto_update") -eq $false) {
    Stop-Refused "this PC's policy turns app updates off: IT rolls out its builds, so it isn't a test PC."
}
# Prod: a Prod platform workspace in policy, or a Prod workspace the app has worked with on this account.
$platform = Get-Field $policy "platform"
if ($platform -and (Get-Field $platform "prod")) {
    Stop-Refused "this PC's policy names a Prod platform workspace. Use a test PC or account."
}
# prod_workspaces.json is {"prod": [workspace ids]} (prod_writes_service.py); one that can't be read counts as listing some.
$prodPath = Join-Path $DataDir "prod_workspaces.json"
$prodFile = Read-Json $prodPath
if (($null -eq $prodFile -and (Test-Path -LiteralPath $prodPath)) -or @(Get-Field $prodFile "prod" | Where-Object { $_ }).Count) {
    Stop-Refused "this account has worked with a Prod workspace ($DataDir\prod_workspaces.json). Use a Windows account that only knows the test workspace."
}
# The tenant: a signed-in account must be the test tenant's. Values are compared, never printed.
$signedIn = Test-Path -LiteralPath (Join-Path $DataDir "msal_cache.bin")
$Looked.Add((Join-Path $DataDir "msal_cache.bin"))
$tenant = [string] (Get-Field $settings "sign_in_tenant")
if ($tenant -and $tenant -ne $TestTenant) { Stop-Refused "the app's sign-in tenant isn't the one given as -TestTenant." }
if ($signedIn -and -not ($tenant -and $tenant -eq $TestTenant)) {
    Stop-Refused "this account is signed in, and its tenant can't be confirmed as the test tenant. Sign out, or set the test tenant in Settings and pass it as -TestTenant."
}

$exe = $AppPath
$old = $AppPath -replace "\.exe$", ".exe.old"
$failed = $AppPath -replace "\.exe$", ".exe.failed"
$new = $AppPath -replace "\.exe$", ".exe.new"
foreach ($left in @($old, $new)) {
    if (Test-Path -LiteralPath $left) { Stop-Refused "$left is there: an update is under way or was left half done. Start KratosForge once and close it." }
}
$statePath = Join-Path $DataDir "update-state.json"
$state = Read-Json $statePath
if (@(Get-Field $state "failed") -contains $TestCommit) {
    Stop-Refused "build $($TestCommit.Substring(0, 7)) is already on this PC's failed list, so it wouldn't roll back again. Use another build."
}
$previousHash = Get-Hash $exe
$engineRoot = Join-Path $DataDir "engine"
$previousCommit = $null
$exeText = Get-ExeText $exe
if (Test-Path -LiteralPath $engineRoot) {
    foreach ($dir in @(Get-ChildItem -LiteralPath $engineRoot -Directory -Force | Where-Object { $_.Name -match "^[0-9a-f]{40}$" })) {
        if ($dir.Name -ne $TestCommit -and (Test-Names $exeText $dir.Name)) { $previousCommit = $dir.Name; break }
    }
}
if (-not $previousCommit -and (Test-Names $exeText $TestCommit)) {
    Stop-Refused "the installed build is the test build ($TestCommit). Install the current Preview build first."
}

# The test build's exe: the file given, or unpacked from the MSI.
$testExe = $TestBuild
$unpacked = $null
if ($TestBuild -match "\.msi$") {
    $unpacked = Join-Path $WorkDir "msi"
    Step "unpack the MSI into $unpacked (msiexec /a, an administrative install: nothing is installed)" {
        New-Item -ItemType Directory -Force -Path $unpacked | Out-Null
        $p = Start-Process msiexec.exe -ArgumentList "/a", "`"$TestBuild`"", "/qn", "TARGETDIR=`"$unpacked`"" -Wait -PassThru
        if ($p.ExitCode -ne 0) { throw "msiexec /a ended with $($p.ExitCode)" }
    }
    $testExe = $null
    if (-not $DryRun) {
        $testExe = @(Get-ChildItem -LiteralPath $unpacked -Recurse -Filter "kratosforge.exe" -File | Select-Object -First 1 | ForEach-Object { $_.FullName })[0]
        if (-not $testExe) { Stop-Refused "the MSI holds no kratosforge.exe." "The unpacked MSI is in $unpacked; delete that folder when you're done." }
    }
}
$testHash = $null
if ($testExe) {
    $left = if ($unpacked -and (Test-Path -LiteralPath $unpacked)) { "The unpacked MSI is in $unpacked; delete that folder when you're done." } else { "" }
    if (-not (Test-Names (Get-ExeText $testExe) $TestCommit)) {
        Stop-Refused "the test build wasn't built from $TestCommit (the commit isn't in the exe). Check -TestCommit." $left
    }
    $testHash = Get-Hash $testExe
    if ($testHash -eq $previousHash) { Stop-Refused "the test build is the build already installed." $left }
}

$engineDir = Join-Path $engineRoot $TestCommit
$python = Join-Path $engineDir "python.exe"
$csc = @("$env:WINDIR\Microsoft.NET\Framework64\v4.0.30319\csc.exe", "$env:WINDIR\Microsoft.NET\Framework\v4.0.30319\csc.exe") |
    Where-Object { Test-Path -LiteralPath $_ } | Select-Object -First 1
if (-not $csc) { Stop-Refused "the .NET Framework C# compiler (csc.exe) that builds the stand-in engine isn't on this PC." }

Write-Host "KratosForge update rollback check (EA-024)"
Write-Host "  installed build : $exe"
Write-Host "                    SHA-256 $previousHash$(if ($previousCommit) { ", build $($previousCommit.Substring(0, 7))" } else { ', build not found among the engine folders' })"
Write-Host "  test build      : $TestBuild, build $($TestCommit.Substring(0, 7))$(if ($testHash) { ", SHA-256 $testHash" })"
Write-Host "  channel         : Preview"
Write-Host "  data folder     : $DataDir"
Write-Host "  work folder     : $WorkDir"
Write-Host "  wait up to      : $TimeoutMinutes minutes (the app allows 20 after the window opens)"
if (-not $previousCommit) {
    Write-Host "  note            : the installed build's engine wasn't found, so once put back it may download its engine."
}
if (-not $DryRun -and -not $Yes) {
    if ((Read-Host "Type RUN to swap in the test build and start it") -ne "RUN") { Stop-Refused "not confirmed." }
}

# ---- The changes. Each is recorded in run.json before the next, so -Undo can put back a run cut short.

$run = [ordered]@{
    testCommit = $TestCommit; appPath = $exe; previousHash = $previousHash; testHash = $testHash
    engineDir = $engineDir; engineDirCreated = $false; pythonExisted = (Test-Path -LiteralPath $python); standInHash = $null
    markerExisted = (Test-Path -LiteralPath (Join-Path $DataDir "update-started")); startedPid = $null; startedAt = $null
}
Step "create the work folder $BackupDir" { New-Item -ItemType Directory -Force -Path $BackupDir | Out-Null }
Save-Run $run
Step "back up $exe to $BackupDir\kratosforge.exe" { Copy-Item -LiteralPath $exe -Destination (Join-Path $BackupDir "kratosforge.exe") -Force }
foreach ($name in @("update-state.json", "update-started")) {
    $file = Join-Path $DataDir $name
    if (Test-Path -LiteralPath $file) {
        Step "back up $file to $BackupDir\$name" { Copy-Item -LiteralPath $file -Destination (Join-Path $BackupDir $name) -Force }
    }
}
if ($run.pythonExisted) {
    Step "back up $python to $BackupDir\python.exe" { Copy-Item -LiteralPath $python -Destination (Join-Path $BackupDir "python.exe") -Force }
}

$standIn = Join-Path $WorkDir "stand-in\python.exe"
Step "build the stand-in engine $standIn with $csc (it waits and never answers)" {
    New-Item -ItemType Directory -Force -Path (Split-Path $standIn) | Out-Null
    $source = Join-Path (Split-Path $standIn) "stand-in.cs"
    Write-Utf8 $source @"
// Stand-in engine for deploy/windows/test-update-rollback.ps1: it never answers.
static class StandIn {
    static void Main() { System.Threading.Thread.Sleep(System.Threading.Timeout.Infinite); }
}
"@
    & $csc /nologo /target:exe "/out:$standIn" $source | Out-Host
    if ($LASTEXITCODE -ne 0 -or -not (Test-Path -LiteralPath $standIn)) { throw "csc.exe couldn't build the stand-in engine." }
}
$run.standInHash = Get-Hash $standIn
$marker = Join-Path $DataDir "update-started"
$testPid = $null
$verdict = 1
try {
    if (-not (Test-Path -LiteralPath $engineDir)) {
        $run.engineDirCreated = $true
        Save-Run $run
        Step "create the test build's engine folder $engineDir" { New-Item -ItemType Directory -Force -Path $engineDir | Out-Null }
    }
    Save-Run $run
    Step "put the stand-in engine at $python" { Copy-Item -LiteralPath $standIn -Destination $python -Force }
    if (Test-Path -LiteralPath $marker) { Step "remove $marker (backed up), so the test build's start shows" { Remove-Item -LiteralPath $marker -Force } }

    # As update_app does: the running exe is kept as exe.old, the new build takes its name.
    Step "copy the test build to $new" { Copy-Item -LiteralPath $testExe -Destination $new -Force }
    Step "rename $exe to $old (the previous build, as the updater keeps it)" { Move-Item -LiteralPath $exe -Destination $old }
    Step "rename $new to $exe" { Move-Item -LiteralPath $new -Destination $exe }
    Step "start $exe --updated-to $TestCommit" {
        $p = Start-Process -FilePath $exe -ArgumentList "--updated-to", $TestCommit -PassThru
        $script:testPid = $p.Id
        $run.startedPid = $p.Id
        $run.startedAt = (Get-Date).ToString("o")
        Save-Run $run
    }
    if ($DryRun) {
        Write-Host "[dry run] would wait up to $TimeoutMinutes minutes, checking every 10 seconds:"
        Write-Host "[dry run]   $marker names build $($TestCommit.Substring(0, 7)) (the test build's window came up)"
        Write-Host "[dry run]   $exe is the previous build again (SHA-256 $previousHash) and $old is gone"
        Write-Host "[dry run]   $failed is the test build, and $statePath lists it under failed"
        Write-Host "[dry run]   the test build's process has exited and the previous build is running"
        Write-Host "[dry run] then end the stand-in engine and put $python back as it was"
        Write-Host "Dry run done: nothing was changed. Run it again without -DryRun to do the check."
        $verdict = 0
    } else {
        $started = Get-Date
        $deadline = $started.AddMinutes($TimeoutMinutes)
        $windowAt = $null; $rolledBackAt = $null; $lastNote = $started
        while ((Get-Date) -lt $deadline) {
            Start-Sleep -Seconds 10
            if (-not $windowAt -and (Read-Text $marker) -eq $TestCommit) {
                $windowAt = Get-Date
                Write-Host ("  minute {0:N0}: the test build's window is up (update-started names it); the app now gives its engine 20 minutes" -f ($windowAt - $started).TotalMinutes)
            }
            if ((Get-Hash $exe) -eq $previousHash -and -not (Test-Path -LiteralPath $old)) { $rolledBackAt = Get-Date; break }
            if (-not (Get-Process -Id $testPid -ErrorAction SilentlyContinue)) {
                Start-Sleep -Seconds 5
                if ((Get-Hash $exe) -eq $previousHash -and -not (Test-Path -LiteralPath $old)) { $rolledBackAt = Get-Date }
                break
            }
            if (((Get-Date) - $lastNote).TotalMinutes -ge 1) {
                $lastNote = Get-Date
                Write-Host ("  minute {0:N0}: waiting: the test build is running and hasn't put the previous build back yet" -f ($lastNote - $started).TotalMinutes)
            }
        }
        Start-Sleep -Seconds 15   # for the previous build to start
        $Looked.Add($exe); $Looked.Add($old); $Looked.Add($failed); $Looked.Add($marker); $Looked.Add($statePath)
        $state = Read-Json $statePath
        $markerText = Read-Text $marker
        $others = @(Get-AppProcesses $exe | Where-Object { $_.Id -ne $testPid })
        $checks = [ordered]@{
            "the test build's window came up (update-started names build $($TestCommit.Substring(0, 7)))" = ($markerText -eq $TestCommit)
            "$exe is the previous build again (SHA-256 matches the backup)" = ((Get-Hash $exe) -eq $previousHash)
            "$old is gone" = (-not (Test-Path -LiteralPath $old))
            "$failed is the test build" = ((Get-Hash $failed) -eq $testHash)
            "update-state.json lists build $($TestCommit.Substring(0, 7)) under failed" = (@(Get-Field $state "failed") -contains $TestCommit)
            "the test build's process ($testPid) has exited" = (-not (Get-Process -Id $testPid -ErrorAction SilentlyContinue))
            "the previous build is running again from $exe" = ($others.Count -gt 0)
        }
        Write-Host ""
        foreach ($c in $checks.GetEnumerator()) { Write-Host ("{0} {1}" -f $(if ($c.Value) { "ok  " } else { "FAIL" }), $c.Key) }
        if ($windowAt -and $rolledBackAt) {
            Write-Host ("Put back {0:N1} minutes after the test build's window came up." -f ($rolledBackAt - $windowAt).TotalMinutes)
        }
        $crash = Join-Path $DataDir "app-crash.log"
        $Looked.Add($crash)
        if ((Test-Path -LiteralPath $crash) -and (Get-Item -LiteralPath $crash).LastWriteTime -gt $started) {
            Write-Host "Note: $crash was written during the check; send it with the result."
        }
        Write-Host "Looked at: $(($Looked | Select-Object -Unique) -join '; ')"
        Write-Host ""
        if (@($checks.Values | Where-Object { -not $_ }).Count -eq 0) {
            Write-Host "PASS: the test build's engine never answered, and the app put the previous build back."
            $verdict = 0
        } else {
            Write-Host "FAIL: the app didn't put the previous build back as expected (see the FAIL lines above)."
        }
    }
} finally {
    if (-not $DryRun) {
        if ($testPid -and (Get-Process -Id $testPid -ErrorAction SilentlyContinue)) {
            Write-Host "-> close the test build (process $testPid)"
            Stop-Process -Id $testPid -Force -ErrorAction SilentlyContinue
        }
        Restore-Engine ([pscustomobject] $run)
        Write-Host "The engine folder is back as it was. Run this script with -Undo to put the rest back (it closes KratosForge)."
    }
}
exit $verdict
