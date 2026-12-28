# Self-hosted Windows runner

The Windows engine tests (the two halves `sidecar (windows-latest 1/2)` and `sidecar (windows-latest 2/2)` in `.github/workflows/ci.yml`) are the longest CI jobs. To keep them out of GitHub's hosted-runner queue, they can run on a self-hosted runner on the maintainer's PC. Every other job stays on hosted runners.

## Which runs use it

Both halves go to the self-hosted runner (labels `self-hosted`, `Windows`, `kf-pc`) only when all of these hold:

- the repository variable `KF_SELF_HOSTED` is `true` (**Settings > Secrets and variables > Actions > Variables**);
- the run is a push to `main`, or a pull request whose branch is in this repository (`head.repo.full_name == github.repository`);
- the pull request was not opened by Dependabot, whose updates bring in third-party package code.

A pull request from a fork always runs on the hosted image, and fork workflows also need a maintainer's approval first (**Settings > Actions > General > Approval for running fork pull request workflows from contributors: all outside collaborators**). The repository is public, so this rule is what keeps untrusted code off the PC: don't widen it.

To send everything back to hosted runners, for example while the PC is off, set `KF_SELF_HOSTED` to `false`. A job already waiting for the PC has to be cancelled and re-run after that.

The runner takes one job at a time, so the two halves of one run go one after the other, and when several trusted pull requests are pushed together their Windows jobs wait for the PC in turn.

## How the PC is set up

- Runner in `C:\actions-runner`, work folder `C:\actions-runner\_work` (outside OneDrive).
- Windows service `actions.runner.KratosDataGod-KratosForge.kf-pc`, running as the local account `kf-runner`, a member of Users only, not Administrators. Its password was random and is kept only by the service.
- `C:\actions-runner` grants rights to SYSTEM, Administrators, the maintainer and `kf-runner` only.
- Python 3.12 is installed once into the runner's tool cache (`_work\_tool\Python\3.12.10`), because `setup-python`'s Windows installer needs administrator rights that `kf-runner` doesn't have. To move to a newer 3.12, run the `setup.ps1` from the matching [python-versions](https://github.com/actions/python-versions/releases) package as an administrator with `RUNNER_TOOL_CACHE` set to that folder, then grant `kf-runner` full control of it.
- `C:\actions-runner\.path` puts Git Bash (`C:\Program Files\Git\bin`) ahead of the machine `PATH`, so `shell: bash` steps don't pick up WSL's `bash.exe`.

The repository belongs to a user account, so it has no runner groups: a runner registered on the repository already serves this repository only.

To remove the runner, run `config.cmd remove --token <removal token>` in `C:\actions-runner` as an administrator (the token comes from `gh api -X POST repos/KratosDataGod/KratosForge/actions/runners/remove-token`), then delete the folder and the `kf-runner` account.
