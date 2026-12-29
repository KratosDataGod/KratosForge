# Self-hosted Windows runner

The Windows engine tests (the two halves `sidecar (windows-latest 1/2)` and `sidecar (windows-latest 2/2)` in `.github/workflows/ci.yml`) are the longest CI jobs. To keep them out of GitHub's hosted-runner queue, they can run on a self-hosted runner on the maintainer's PC. Every other job stays on hosted runners.

## Which runs use it

Both halves go to the self-hosted runner (labels `self-hosted`, `Windows`, `kf-pc`) only when all of these hold:

- the repository variable `KF_SELF_HOSTED` is `true` (**Settings > Secrets and variables > Actions > Variables**);
- the run is a push to `main`, or a pull request whose branch is in this repository (`head.repo.full_name == github.repository`);
- the pull request was not opened by Dependabot, whose updates bring in third-party package code.

`check_workflows.py` holds every workflow to this: a job that can reach a self-hosted runner must have the same-repository check as a top-level `&&` term of its runner condition, can't be in a `pull_request_target` workflow, and can't use `secrets.*` or an `environment`. Release, promote, signing and any other job with secrets stay on hosted runners.

**Anyone who can push a branch to this repository, Claude included, can run any code on the PC:** a same-repository pull request can edit `ci.yml` itself. Give push access with that in mind.

A pull request from a fork always runs on the hosted image, and fork workflows also need a maintainer's approval first (**Settings > Actions > General > Approval for running fork pull request workflows from contributors: all outside collaborators**). The repository is public, so this rule is what keeps untrusted code off the PC: don't widen it.

To send everything back to hosted runners, for example while the PC is off, set `KF_SELF_HOSTED` to `false`. A job already waiting for the PC has to be cancelled and re-run after that.

Two runners share the PC, `kf-pc` (in `C:\actions-runner`) and `kf-pc-2` (in `C:\actions-runner2`), with the same labels and the same `kf-runner` account. Each takes one job at a time, so the two halves of one run can go side by side, and when several trusted pull requests are pushed together their Windows jobs wait for a free runner in turn. Each runner has its own work folder, its own Python in its tool cache (the machine-wide-grants tests change the grants on that Python, so the two jobs don't touch each other's) and its own temp folder: `kf-pc-2`'s `.env` sets `TEMP` and `TMP` to `C:\actions-runner2\_usertemp`, because `kf-pc`'s cleanup empties `kf-runner`'s profile temp folder.

## How the PC is set up

- Runner in `C:\actions-runner`, work folder `C:\actions-runner\_work` (outside OneDrive).
- Windows service `actions.runner.KratosDataGod-KratosForge.kf-pc`, running as the local account `kf-runner`, a member of Users only, not Administrators. Its password was random and is kept only by the service.
- `C:\actions-runner` and `C:\actions-runner2` grant rights to SYSTEM, Administrators, the maintainer and `kf-runner` only.
- Python 3.12 is installed once into the runner's tool cache (`_work\_tool\Python\3.12.10`), because `setup-python`'s Windows installer needs administrator rights that `kf-runner` doesn't have. To move to a newer 3.12, run the `setup.ps1` from the matching [python-versions](https://github.com/actions/python-versions/releases) package as an administrator with `RUNNER_TOOL_CACHE` set to that folder, then grant `kf-runner` full control of it.
- Before every job, `C:\actions-runner\hooks\pre-job.ps1` (set as `ACTIONS_RUNNER_HOOK_JOB_STARTED` in `C:\actions-runner\.env`) empties the runner's temp folder and `kf-runner`'s own temp folder, so nothing one job leaves there carries over (it keeps the runner's own `_runner_file_commands` folder). It then adds Git Bash (`C:\Program Files\Git\bin`) to the job's `PATH`, because the Windows runner doesn't read a `.path` file and the machine `PATH` has no `bash`. `kf-runner`'s own PowerShell execution policy is `RemoteSigned` so the hook can run; the machine policy is unchanged.
- What `kf-runner` can't touch: it has no rights on `C:\Users\<maintainer>` (sign-in caches such as `AppData\Local\FabricDesktop`, `.azure`, `.ssh`, Git Credential Manager), and a deny entry stops it writing `C:\kf-test` and the other top-level folders that Windows leaves writable by every signed-in user (`C:\Claude`, `C:\localhost`, `C:\OneDriveTemp`, `C:\NiceHash`, `C:\AMD`, `C:\MSI`, `C:\Intel`, `C:\CUE5`, `C:\ESD`, `C:\TMRescueDisk`, `C:\.cache`). The folders on the machine `PATH` are read-only to it. A probe run as `kf-runner` (`C:\actions-runner\_dl\probe.ps1`, results in `probe.txt` beside it) checks this; run it again after installing anything into a new folder under `C:\`. Last result (2026-12-29, run as `kratosdt\kf-runner`): every read under the maintainer's profile was denied (the profile folder itself refuses access, so the sign-in caches beneath it can't be reached), and every write was denied: `C:\kf-test` and its `current` and `target` folders, the eleven other top-level folders above, `C:\Python314` and its `Scripts`, `C:\Program Files\Git\cmd`, `C:\ProgramData\chocolatey\bin` and `C:\Windows\System32`.
- The workspace is reused between jobs, so a job could leave something behind for `kf-runner` to start later. Now and then, check for scheduled tasks and Run keys that belong to `kf-runner` (`Get-ScheduledTask | Where-Object { $_.Principal.UserId -match 'kf-runner' }`, and `HKEY_USERS\<kf-runner SID>\Software\Microsoft\Windows\CurrentVersion\Run`). Re-registering the runner with `--ephemeral` (one job, then a fresh registration) would remove this risk; it isn't done yet.
- The runner reads `.env` only when the service starts, so restart the service (as an administrator) after changing it. The hook script itself is read fresh for every job.

The repository belongs to a user account, so it has no runner groups: a runner registered on the repository already serves this repository only.

To remove the runner, run `config.cmd remove --token <removal token>` in `C:\actions-runner` as an administrator (the token comes from `gh api -X POST repos/KratosDataGod/KratosForge/actions/runners/remove-token`), then delete the folder and the `kf-runner` account.
