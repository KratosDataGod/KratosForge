# Antivirus, EDR and SmartScreen

This page is for IT and security teams. It covers what to allow so that antivirus, EDR and Windows reputation checks let KratosForge run. AppLocker and App Control for Business (WDAC) are covered in [Enterprise install: Application control](enterprise-install.md#application-control).

> **What has been tested:** only one setup so far. On one PC with Trend Micro Maximum Security (a consumer product), a folder exception alone didn't stop new builds being blocked, because Behavior Monitoring refused them for low prevalence ([below](#trend-micro)). Nothing on this page has been tried with Microsoft Defender for Endpoint, CrowdStrike, SentinelOne or Trend Micro Apex One / Vision One yet. Pilot first, in audit or detect-only mode where your product has one.

## Why security tools stop it

Until code signing is in place, `kratosforge.exe` and the MSI are **unsigned**. The engine's Python packages (pyarrow, Polars, DuckDB and others) are mostly unsigned too. Each build is a new file that no other PC has seen yet. Reputation-based checks treat a file like that as unknown, whatever is in it:

- **SmartScreen** says "Windows protected your PC" the first time a downloaded copy starts.
- **Defender's attack surface reduction (ASR)** rule *Block executable files from running unless they meet a prevalence, age, or trusted list criterion* (`01443614-cd74-433a-b99e-2ecdc07bfc25`) blocks it.
- **Machine-learning and behavior engines** in other products may block it, or quarantine it.

The app also does a few things those engines watch for:

| What the app does | Why a tool may notice |
| --- | --- |
| Downloads a new `kratosforge.exe` as `kratosforge.exe.new` next to itself, swaps it in, and restarts (self-updating model only) | A program writing an unsigned exe and starting it looks like a dropper |
| Downloads `fabric-desktop-engine.zip` with Windows' own `curl.exe` and unpacks it with `tar.exe` into `%LOCALAPPDATA%\FabricDesktop\engine\<commit>` | Several hundred MB of new `.exe`, `.dll` and `.pyd` files appear in the user's profile |
| Starts `python.exe` and `pythonw.exe` from that folder, and more of them for notebooks, SQL workers and the local API | Script interpreters started from a user-writable folder |
| Runs `powershell`, `icacls` and `whoami`, and creates scheduled tasks for schedules | Living-off-the-land tools used by an unsigned parent |
| Listens on `127.0.0.1` only (the `kratosforge://` link listener and the local API) | A local listener, never on another interface |

None of this needs administrator rights. Every download is checked against a SHA-256 before it is used ([Security](security.md)).

## What to allow

### Allow by signer, once releases are signed

This is the lasting fix. CI signs `kratosforge.exe`, the MSI and the engine's `.exe`, `.dll` and `.pyd` files with Azure Trusted Signing once the account is set up ([Code signing](https://github.com/KratosDataGod/KratosForge/blob/main/CONTRIBUTING.md#code-signing)). **That isn't in place yet**, because the publisher's identity check is still in progress. Once a release is signed:

- Allow the publisher shown by `Get-AuthenticodeSignature .\kratosforge.exe` (its `SignerCertificate.Subject`). Check it on the first signed build rather than typing it from this page.
- The engine's `python.exe` and `pythonw.exe` are signed by the Python Software Foundation, not by KratosForge's publisher. A rule for that signer trusts any copy of Python it signed, including one someone copies into a folder they can write. In the default model the engine folder is in the person's own profile, so allow the engine there by the build's hashes from `version.json` instead. Allow the Python Software Foundation signer only for an engine [in a folder only administrators can write](enterprise-install.md#keep-the-engine-in-a-folder-only-administrators-can-write-preview).
- A release's `version.json` says `"signed": true` for a signed build.

A signer rule covers every new build. With it, the self-updating model works under tools that otherwise block each new file.

### Until then: allow by hash

Each build has its own hashes. The release lists them in `version.json`:

| File | Key in `version.json` |
| --- | --- |
| `kratosforge.exe` | `exe_sha256` |
| `kratosforge.msi` | `msi_sha256` |
| `fabric-desktop-engine.zip` | `engine_sha256` |
| `fabric-desktop-engine-update.zip` | `engine_update_sha256` |

Check the files you downloaded first ([Install: Check a download yourself](install.md#check-a-download-yourself)), then add the exe's SHA-256 to your product's allow list. The engine is many files, so collect their hashes on a reference PC after the app has installed the engine once: `Get-ChildItem "$env:LOCALAPPDATA\FabricDesktop\engine\<commit>" -Recurse -Include *.exe,*.dll,*.pyd | Get-FileHash`.

Hash rules break at every update, so use the **managed update model** (`"auto_update": false`, [Pick an update model](enterprise-install.md#pick-an-update-model)) and add the new hashes before you roll out each build.

### Paths

These are the folders to exclude, or to trust, where your product needs one:

| Path | What's there |
| --- | --- |
| The folder you deploy `kratosforge.exe` to (`%LOCALAPPDATA%\Programs\KratosForge` for the MSI) | The app. In the self-updating model, the app writes `kratosforge.exe.new` and `kratosforge.exe.old` here |
| `%LOCALAPPDATA%\FabricDesktop\engine\` | The engine: one folder per build, named by its commit. Or the folder you set with `engine_folder` ([Enterprise install](enterprise-install.md#keep-the-engine-in-a-folder-only-administrators-can-write-preview)) |
| `%LOCALAPPDATA%\FabricDesktop\environments\` | Packages installed into notebook environments |
| `%LOCALAPPDATA%\FabricDesktop\` (the rest) | Notebooks, local tables and the app's stores. A scan exclusion here only helps performance. Don't make it a trusted folder for running programs |

The person using the PC can write to every one of these folders. A path exception there lets them run anything they put in it. Prefer signer or hash rules, and use paths only for scan exclusions where your product keeps the two separate.

**A folder exception may not be enough.** Many products keep scan exclusions apart from their behavior, machine-learning and reputation engines. For those engines you need a separate approved-program entry, often for the exact file. Check each engine's own exception list in your product.

## Microsoft Defender

| What | What to do |
| --- | --- |
| SmartScreen | A downloaded copy carries the Mark of the Web, so the first start asks. A copy deployed by Intune or Configuration Manager doesn't. Signing builds SmartScreen reputation over time, but it doesn't remove the prompt at once |
| ASR prevalence rule (`01443614-cd74-433a-b99e-2ecdc07bfc25`) | Prefer an Allow indicator for the build's hashes in Defender for Endpoint. A folder exclusion for that rule lets anything in the folder run, so use one only for an exe and engine [in a folder only administrators can write](enterprise-install.md#keep-the-engine-in-a-folder-only-administrators-can-write-preview), and for that rule only. Defender for Endpoint documents the rule's [exclusions](https://learn.microsoft.com/en-us/defender-endpoint/attack-surface-reduction-rules-reference) |
| Antivirus scan exclusions | Optional, for speed: the engine folder and the local tables under `%LOCALAPPDATA%\FabricDesktop\`. Not needed for the app to start |
| Controlled folder access | Only if notebooks or local tables are in a protected folder such as Documents. Allow `kratosforge.exe` and the engine's `python.exe` and `pythonw.exe`. The app names Controlled folder access when it refuses a save ([Troubleshooting](troubleshooting.md)) |

Each block appears in **Event Viewer > Applications and Services Logs > Microsoft > Windows > Windows Defender > Operational** (ASR blocks are event 1121, audits 1122).

## Trend Micro

What we saw on one test PC with Trend Micro Maximum Security and a folder exception for its test folder:

| Date | Build | How the exe got there | Result |
| --- | --- | --- | --- |
| Dec 9 | `7fb0c26` | Built on the PC, copied into the test folder | Started |
| Dec 21 | `26f4a64` | Downloaded from the release (hash matched) | "Access is denied" at every start |
| Dec 21 | `97c5950` | Built on the PC | Started from its build folder. **The same file copied into the test folder was refused** |

**Cause, confirmed from Trend Micro's log:** Behavior Monitoring blocked each process start. The log has an `AEGIS` 101/102 `PEM_REPORT` entry for each block, giving low prevalence (`PEM_PREVALENCE` 0 or 1) for that path. The folder exception doesn't reach Behavior Monitoring. The copy that started from its build folder has no entry, with the same SHA-256. The files had no Mark of the Web, and Defender and Code Integrity logged nothing.

The exe was never judged on its content. Trend's behavior engine refuses a new unsigned program that almost no PC has run, at least when another program has just written it into a new folder. Each new build is such a program. Building the exe straight into the excepted folder, so no other program copies it there, has started cleanly since. That's a workaround for a build PC, not for people who download the app. For them, the fixes are an approved-program entry in Behavior Monitoring for each build, or a signer rule once releases are signed.

For Trend Micro business products (Apex One, Vision One endpoint, Worry-Free), Behavior Monitoring has its own Approved Program List, separate from the scan exclusions. Add `kratosforge.exe` there by full path, with the engine's `python.exe` and `pythonw.exe`. A wildcard path such as `%LOCALAPPDATA%\FabricDesktop\engine\*\python.exe` approves any `python.exe` the person puts there, so where you can, keep the engine [in a folder only administrators can write](enterprise-install.md#keep-the-engine-in-a-folder-only-administrators-can-write-preview) and approve the paths there instead. Add a Predictive Machine Learning exception too, where your policy has that engine on. Trend Micro documents [Behavior Monitoring exceptions](https://docs.trendmicro.com/en-us/documentation/article/worry-free-business-security-services-67-server-help-configuring-behavior_001).

## Find out what blocked it

"Access is denied" when you start the exe, with Smart App Control off and no App Control policy, almost always means a security product refused it. To find which one, and which feature:

1. Rule out Windows' own controls:
   - **Event Viewer > Microsoft > Windows > CodeIntegrity > Operational** (App Control, Smart App Control).
   - **AppLocker > EXE and DLL**.
   - Defender's **Operational** log (ASR, above).
2. Read the antivirus product's own log for the time of the block. In Trend Micro consumer products, open the main window and go to **Security Report** (or **Logs**), then check **Threats** and **Suspicious programs** or similar. The entry names the feature: real-time scan, behavior monitoring, machine learning, and so on. A Behavior Monitoring block of a new build reads as an `AEGIS` `PEM_REPORT` entry with low `PEM_PREVALENCE`. Add the exception to **that** feature.
3. Record the file's identity, so an exception can be checked against it. In PowerShell:

   ```powershell
   $exe = "C:\path\to\kratosforge.exe"
   Get-FileHash $exe -Algorithm SHA256        # compare with exe_sha256 in version.json
   Get-AuthenticodeSignature $exe | Format-List Status, SignerCertificate
   Get-Item $exe -Stream * | Select-Object Stream, Length   # a Zone.Identifier stream = Mark of the Web
   ```

4. If the exe starts from one folder and not another, compare the two folders' entries in each exception list. Also check whether the product keeps the file's origin, such as which program wrote it or whether it was downloaded. The same bytes can be treated differently depending on where they came from.

After an exception is added, start the exe once and check that the product's log shows no new block, before you roll it out.

## Not ready yet

- Code signing, and with it a signer rule that covers every build. Hash rules are the workaround until then.
- A tested exception set for any EDR product. If you build one, the [Report a problem](troubleshooting.md) path or a GitHub issue is a good place to share it.
