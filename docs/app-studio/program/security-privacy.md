# Security and privacy

Security reads each of these designs before the code is built, and reviews each pull request that
touches them.

| Surface | Risk | Design |
| --- | --- | --- |
| Manifest and project import | Hostile YAML or JSON (deep nesting, alias bombs, huge files), secrets copied into the manifest, path escape | `yaml.safe_load` with size and alias limits; files read only inside the chosen folder, no symlinks out; secret-looking values never copied; the manifest refuses secret-shaped fields |
| Rayfin CLI driver | Command injection, a planted `rayfin` binary, destructive flags | Fixed argv, no shell; CLI from the project's `node_modules/.bin` or `trusted_cli`; GUIDs validated; `--force` only after a named confirmation; time limits and job objects |
| AI instructions | Prompt injection from datasets, schemas, descriptions or a cloned project's files | Instructions are built by code from manifest fields; free text is quoted as data with a note that it isn't instructions; no secrets, tokens or business data; sample rows only with the organization policy's consent |
| Embedded terminal | An agent or a typed command doing harm, tokens in scrollback | The person types every command; KratosForge never sends text to the shell from a description or a file; agent permission prompts are never skipped; scrollback and logs redacted; logs stay on this PC |
| Deploy | Making an app public by accident, schema loss, writing to Prod | Public or external exposure called out in the confirmation; typed name for Prod-like workspaces; dry run first; history for rollback; test workspace only for live checks |
| Tenant facts | Treating "couldn't read" as "on" | Unable to verify is its own result; nothing proceeds on it |
| Learning loop | Private code, customer data, conversations or logs leaking into shared places | Proposed rules stay on this PC; nothing is published to a shared repository without the person's review |
