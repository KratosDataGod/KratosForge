# Security and privacy assessment

Scope: the new components in the [target architecture](architecture.md). Existing sandbox and grading
protections are described in [grading sandbox](../grading-sandbox.md) and already had Security reads.

## Threats and controls

| Area | Threat | Control | Review |
| --- | --- | --- | --- |
| Training packages | A downloaded package runs code on install, overwrites files outside its folder, or swaps content after signing | Nothing runs on install; zip read without extraction first; path, symlink and size rules; per-file SHA-256; signature over the manifest; atomic swap | Security read before the installer merges |
| Package content | A lab's starter or setup code reads the learner's real projects or tokens | Lab code runs only in the existing sandbox (scrubbed environment, workspace-only writes, no network, AppContainer on Windows) | Existing; re-check per new adapter |
| Grading material | A learner reads answer keys from the workspace | Grading folders never copied; sandbox refuses reads outside the workspace | Existing |
| Power BI Desktop bridge | Grading reads or changes a learner's real model | Read-only DAX queries; only the lab's own file; refuse otherwise | Security read on the design |
| Learner profiles | One learner sees another's evidence; a crafted import file writes elsewhere | Per-learner folders; import validated by schema and hash and written only into a new learner folder | Security read |
| Portfolio export | Export leaks answer keys, credentials or other people's data | Export allowlist (learner's own files and evidence summary only); secret scan before writing | Security read |
| Optional sync | Personal learning records leave the PC without consent | Off by default; per-learner opt-in naming exactly what is sent and where; summaries, not raw work; revocable | Consent design, Chris's approval, Security read |
| Cloud validation | A lab consumes capacity or touches production | Learner-started only; preflight; tags every created item; deletes only what it created; Prod names refused; in this project only `kf_tenant_test` with Chris's run approval | Existing ACD-014 design |
| Datasets | Synthetic data looks like real people | Names and identifiers from fixed synthetic lists; sensitive fields marked synthetic; no real addresses or numbers | Test |

## Privacy

- All learning data stays on the PC by default, under the KratosForge data folder on `C:`, outside
  OneDrive.
- No telemetry unless the learner turns it on (KratosForge default: off).
- Self-reported exam outcomes are optional and stay local.
- Enterprise reporting, when built, shows only what each learner chose to share.

## Open items for Security QC

1. Signature scheme for packages (key custody, rotation) before ACP-20.
2. Whether the Power BI Desktop external tools interface needs any process-level restriction beyond
   read-only queries.
3. Import file format for learner profiles.
