# Update rollback check on Windows

A manual check, run on a Windows PC, that an app update whose local engine never answers puts the previous build back (audit finding EA-024). The code is on `main` (#1596) and its rules are unit-tested on Linux; this check is the Windows part. Chris runs it on his own PC, signed in to a Windows account used for testing only: the script refuses an account that has worked with a Prod workspace or is signed in to another tenant, so an everyday account is likely to be refused.

The script is [`deploy/windows/test-update-rollback.ps1`](https://github.com/KratosDataGod/KratosForge/blob/main/deploy/windows/test-update-rollback.ps1).

## What the app does

When KratosForge updates itself (`update_app` in `app/src-tauri/src/main.rs`):

1. The running exe is renamed to `kratosforge.exe.old`, the new build takes the name `kratosforge.exe`, and it is started with `--updated-to <commit>`.
2. Once the new build's window is up and has asked for the startup check (`check_components`), it writes `%LOCALAPPDATA%\FabricDesktop\update-started` with its commit and starts watching its own start (`watch_start`).
3. When its engine answers its first call, the UI calls `confirm_started` and `kratosforge.exe.old` is removed.
4. If the engine hasn't answered within 20 minutes of the window coming up (time spent installing the engine doesn't count, for up to two hours), the new build moves itself to `kratosforge.exe.failed`, moves `kratosforge.exe.old` back to `kratosforge.exe`, adds its commit to `failed` in `update-state.json` (so this PC won't install it again), starts the previous build and closes. It does this once per build.

The check makes step 3 never happen and confirms step 4.

## How the script makes the engine never answer

The app has no setting that keeps its engine silent, so the script puts a stand-in in place of the test build's engine: `%LOCALAPPDATA%\FabricDesktop\engine\<test commit>\python.exe` becomes a tiny program, compiled on the PC from four lines of C# with the .NET Framework's `csc.exe`, that ignores its input and waits until it is ended. The test build runs its engine from that folder, so its startup check and engine never answer. Only the test build's engine folder is touched: the previous build's engine is left as it is. The real `python.exe`, if that folder had one, is backed up first and put back when the check ends.

## Before you start

- A Windows 10 or 11 PC, and a Windows account on it used for testing only. A fresh local account is best: the script refuses an account that has worked with a Prod workspace or is signed in to a tenant it can't confirm as the test tenant.
- KratosForge installed for that account (the MSI's `%LOCALAPPDATA%\Programs\KratosForge\kratosforge.exe`, or `-AppPath` to a copy you placed), on the **Preview** channel (Settings > Updates). The script refuses Stable, a policy that sets the channel to Stable, and a policy that turns app updates off.
- The installed build should be the current Preview build, so that once it is put back it doesn't update itself again.
- A test build: the `kratosforge.exe` or MSI from this repository's CI run for one commit, copied to a folder on C: outside OneDrive. You need its 40-digit commit. Take it only from that CI artifact: the script checks that the commit appears in the exe, which any build can contain, so compare the SHA-256 it prints for the test build with the artifact's digest on the CI run before you type RUN. An MSI is unpacked with `msiexec /a`, which can run the MSI's own administrative steps, so use only this repository's MSI. A local build without a commit never rolls back.
- The engine for the installed build already downloaded (start the app once). Otherwise, once put back, it downloads its engine as usual.
- KratosForge closed, and PowerShell opened as yourself, not as administrator. Windows PowerShell 5.1 and PowerShell 7 both work.
- About 25 minutes: the app waits 20 minutes before putting the previous build back.

The script keeps its files in `%TEMP%\kf-rollback-check` (it refuses a work folder that isn't on C: or is under OneDrive), and never changes OneDrive, Fabric, `%ProgramData%\FabricDesktop` or Group Policy. It prints paths, hashes and commits only: no setting values, sign-ins or tokens.

## Steps

From the repository folder, in PowerShell:

1. **Dry run.** It runs every check and prints each step it would take. It changes nothing.

    ```powershell
    powershell -NoProfile -ExecutionPolicy RemoteSigned -File .\deploy\windows\test-update-rollback.ps1 `
        -TestBuild C:\kf-test\kratosforge.exe -TestCommit <40-digit commit> -DryRun
    ```

    For an MSI, give its path as `-TestBuild`; the real run unpacks its exe with `msiexec /a` (an administrative install, which installs nothing). Add `-TestTenant <tenant id or domain>` if the test account is signed in to the test tenant. A `REFUSED:` line says why it stopped; fix that and run the dry run again.

2. **Real run.** The same command without `-DryRun`. It shows what it found and asks you to type `RUN`.

    ```powershell
    powershell -NoProfile -ExecutionPolicy RemoteSigned -File .\deploy\windows\test-update-rollback.ps1 `
        -TestBuild C:\kf-test\kratosforge.exe -TestCommit <40-digit commit>
    ```

    It backs up `kratosforge.exe`, `update-state.json` and `update-started`, puts the stand-in engine in place, swaps the test build in as the updater does and starts it with `--updated-to`. The test build opens and stays on **Checking components**. Leave it alone. The script reports progress each minute and waits up to `-TimeoutMinutes` (default 30). After the verdict it ends the stand-in engine and puts the engine folder back.

3. **Look, then undo.** The exe, `kratosforge.exe.failed` and `update-state.json` stay as the check left them so you can look at them. Then put everything back:

    ```powershell
    powershell -NoProfile -ExecutionPolicy RemoteSigned -File .\deploy\windows\test-update-rollback.ps1 -Undo
    ```

## Expected output

A pass, after about 20 minutes:

```text
-> start C:\Users\you\AppData\Local\Programs\KratosForge\kratosforge.exe --updated-to 0123456...
  minute 0: the test build's window is up (update-started names it); the app now gives its engine 20 minutes
  minute 1: waiting: the test build is running and hasn't put the previous build back yet
  ...

ok   the test build's window came up (update-started names build 0123456)
ok   ...\kratosforge.exe is the previous build again (SHA-256 matches the backup)
ok   ...\kratosforge.exe.old is gone
ok   ...\kratosforge.exe.failed is the test build
ok   update-state.json lists build 0123456 under failed
ok   the test build's process (1234) has exited
ok   the previous build is running again from ...\kratosforge.exe
Put back 20.2 minutes after the test build's window came up.
Looked at: ...

PASS: the test build's engine never answered, and the app put the previous build back.
```

The exit code is 0. A fail lists the same checks with `FAIL` on the ones that didn't hold, ends with `FAIL: the app didn't put the previous build back as expected`, and exits with 1. For example:

| `FAIL` line | What it means |
| --- | --- |
| the test build's window came up | The test build never opened its window or asked for the startup check, so the check didn't reach the case it is about. Check the test build starts at all |
| `kratosforge.exe` is the previous build again, `kratosforge.exe.old` is gone | The test build was still running at the time limit: it didn't put the previous build back |
| `kratosforge.exe.failed` is the test build, or `update-state.json` lists it | The previous build came back some other way |
| the previous build is running again | It was put back but didn't start; start it from the Start menu and note this in the result |

A refusal prints `REFUSED: <reason>` and `Nothing was changed.`, and exits with 2.

Send the full output, and `%LOCALAPPDATA%\FabricDesktop\app-crash.log` if the script says it was written during the check.

## Undo

`-Undo` reads `%TEMP%\kf-rollback-check\run.json` and its backups, and:

- closes KratosForge if it is running from the installed path;
- ends the stand-in engine and puts the test build's engine folder back as it was (the real run already does this; undo repeats it after a run that was cut short);
- puts the previous `kratosforge.exe` back if it isn't already, and removes `kratosforge.exe.old` and `kratosforge.exe.failed` only when they are copies of the previous or the test build;
- takes the test commit off `failed` in `update-state.json`, keeping everything else the app wrote there;
- puts `update-started` back as it was;
- renames `run.json` to `run.undone.json`. The backups stay in the work folder; delete `%TEMP%\kf-rollback-check` when you no longer need them.

Add `-DryRun` to `-Undo` to see what it would do. A real run refuses to start while an earlier run hasn't been undone.
