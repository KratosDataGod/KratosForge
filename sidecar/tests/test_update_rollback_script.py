"""deploy/windows/test-update-rollback.ps1, the manual Windows check of EA-024: it has a dry run and an undo,
refuses Stable, Prod and OneDrive, and its file names and limits match what the shell does."""

from __future__ import annotations

import re
import shutil
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "deploy" / "windows" / "test-update-rollback.ps1"
DOC = ROOT / "docs" / "release-management" / "update-rollback-check.md"
MAIN_RS = ROOT / "app" / "src-tauri" / "src" / "main.rs"


def _text() -> str:
    return SCRIPT.read_text(encoding="utf-8")


def _param_block(text: str) -> str:
    return text[text.index("param("):text.index('$ErrorActionPreference = "Stop"')]


def test_it_has_a_dry_run_and_an_undo_and_runs_strict():
    text = _text()
    params = _param_block(text)
    assert "[switch] $DryRun" in params
    assert "[switch] $Undo" in params
    assert "[Parameter(Mandatory, ParameterSetName = \"Run\")] [string] $TestBuild" in params
    assert "Set-StrictMode -Version Latest" in text
    assert text.lstrip().startswith("<#") and ".SYNOPSIS" in text and ".EXAMPLE" in text
    # Every change goes through Step, which only prints in a dry run.
    assert 'if ($DryRun) { Write-Host "[dry run] would $What"; return }' in text


def test_it_refuses_stable_prod_and_onedrive_and_keeps_its_files_on_c():
    text = _text()
    assert "this account follows the Stable channel" in text
    assert "this PC's policy puts it on the Stable channel" in text
    assert "this PC's policy turns app updates off" in text
    assert "names a Prod platform workspace" in text
    assert "this account has worked with a Prod workspace" in text
    assert 'prod_workspaces.json' in text and 'Get-Field $prodFile "prod"' in text
    assert "isn't the one given as -TestTenant" in text
    assert "under OneDrive" in text and "HKCU:\\Software\\Microsoft\\OneDrive\\Accounts" in text
    assert 'StartsWith("C:\\", [StringComparison]::OrdinalIgnoreCase)' in text
    assert '"kf-rollback-check"' in text
    assert "not as administrator" in text
    assert "exit 2" in text


def test_its_channel_rule_is_the_shells():
    text, main = _text(), MAIN_RS.read_text(encoding="utf-8")
    # The shell: Group Policy over the policy file over the person's app-settings.json; only "preview" is Preview.
    assert 'data_dir().join("app-settings.json")' in main
    assert 'join("FabricDesktop").join("policy.json")' in main
    assert 'if value == "preview" { "preview" } else { "stable" }' in main
    assert r'"Software\Policies\KratosBI\KratosForge"' in (MAIN_RS.parent / "policy_registry.rs").read_text(encoding="utf-8")
    assert 'HKLM:\\Software\\Policies\\KratosBI\\KratosForge' in text
    assert '"app-settings.json"' in text and 'FabricDesktop\\policy.json' in text and '"policy-last-good.json"' in text
    assert '-ne "preview"' in text


def test_what_it_checks_matches_what_the_shell_does():
    text, main = _text(), MAIN_RS.read_text(encoding="utf-8")
    assert "const CONFIRM_LIMIT: std::time::Duration = std::time::Duration::from_secs(20 * 60);" in main
    assert "[ValidateRange(21, 180)] [int] $TimeoutMinutes = 30" in text
    assert 'data_dir().join("update-started")' in main and 'data_dir().join("update-state.json")' in main
    assert 'with_extension("exe.old")' in main and 'with_extension("exe.failed")' in (MAIN_RS.parent / "update_guard.rs").read_text(encoding="utf-8")
    assert 'position(|a| a == "--updated-to")' in main
    assert 'root.join(own).join("python.exe")' in main
    assert '"--updated-to", $TestCommit' in text
    assert '".exe.old"' in text and '".exe.failed"' in text and '"update-started"' in text
    assert 'Join-Path $engineRoot $TestCommit' in text and 'Join-Path $engineDir "python.exe"' in text
    assert 'state["failed"]' in (MAIN_RS.parent / "update_guard.rs").read_text(encoding="utf-8")
    assert 'Get-Field $state "failed"' in text
    assert "PASS:" in text and "FAIL:" in text


def test_it_prints_no_tenant_or_sign_in():
    text = _text()
    # The tenant is compared, never printed, and the sign-in cache is only looked for.
    assert not re.search(r"Write-Host[^\n]*\$tenant", text)
    assert not re.search(r"Write-Host[^\n]*\$TestTenant", text)
    assert "msal_cache.bin" in text and "Get-Content -LiteralPath (Join-Path $DataDir \"msal_cache.bin\")" not in text


def test_the_doc_gives_the_commands_and_is_listed():
    doc = DOC.read_text(encoding="utf-8")
    for needle in ("-DryRun", "-Undo", "deploy\\windows\\test-update-rollback.ps1", "PASS:", "FAIL:", "REFUSED:",
                   "Preview", "Stable"):
        assert needle in doc, needle
    nav = (ROOT / "zensical.toml").read_text(encoding="utf-8")
    assert '"release-management/update-rollback-check.md"' in nav


_POWERSHELL = shutil.which("pwsh") or shutil.which("powershell.exe")

if _POWERSHELL:  # Windows CI, or a PC with PowerShell 7: the parser reports any syntax error
    def test_powershell_parses_it():
        command = ("$e = $null; [void][System.Management.Automation.Language.Parser]::ParseFile("
                   f"'{SCRIPT}', [ref]$null, [ref]$e); if ($e) {{ $e | ForEach-Object {{ $_.ToString() }}; exit 1 }}")
        out = subprocess.run([_POWERSHELL, "-NoProfile", "-NonInteractive", "-Command", command],
                             capture_output=True, text=True, timeout=120)
        assert out.returncode == 0, out.stdout + out.stderr


def test_once_the_msi_is_unpacked_every_refusal_says_where_it_is():
    text = _text()
    after = text[text.index("$unpacked = Join-Path $WorkDir"):text.index("$engineDir = Join-Path $engineRoot")]
    refusals = [line.strip() for line in after.splitlines() if "Stop-Refused " in line]
    assert len(refusals) >= 3, refusals
    for line in refusals:
        assert "$unpacked" in line or line.rstrip("}").rstrip().endswith("$left"), \
            f"a refusal after the MSI is unpacked doesn't say where it is: {line}"
