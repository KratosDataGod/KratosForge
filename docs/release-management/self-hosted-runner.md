# Self-hosted Windows runner

The Windows engine tests (the two halves `sidecar (windows-latest 1/2)` and `sidecar (windows-latest 2/2)` in `.github/workflows/ci.yml`) are the longest CI jobs. To keep them out of GitHub's hosted-runner queue, they can run on a self-hosted runner on the maintainer's PC. Every other job stays on hosted runners.

## Which runs use it

Both halves go to the self-hosted runner (labels `self-hosted`, `Windows`, `kf-pc`) only when all of these hold:

- the repository variable `KF_SELF_HOSTED` is `true` (**Settings > Secrets and variables > Actions > Variables**);
- the run is a push to `main`, or a pull request whose branch is in this repository (`head.repo.full_name == github.repository`);
- the pull request was not opened by Dependabot (`github.event.pull_request.user.login`), whose updates bring in third-party package code.

`check_workflows.py` holds every workflow to this: a job that can reach a self-hosted runner must have the same-repository check as a top-level `&&` term of its runner condition, with no `||` outside brackets (`&&` binds tighter, so such an `||` could step around the check), can't be in a `pull_request_target` workflow, and can't use `secrets.*` or an `environment`. Release, promote, signing and any other job with secrets stay on hosted runners.

This guard covers this repository's own workflow. **Anyone who can push a branch to this repository, Claude included, can run any code on the PC:** a same-repository pull request can edit `ci.yml` itself. Give push access with that in mind.

A pull request from a fork always runs on the hosted image, and fork workflows also need a maintainer's approval first (**Settings > Actions > General > Approval for running fork pull request workflows from contributors: all outside collaborators**). The repository is public, so this rule is what keeps untrusted code off the PC: don't widen it.

To send everything back to hosted runners, for example while the PC is off, set `KF_SELF_HOSTED` to `false`. A job already waiting for the PC has to be cancelled and re-run after that.

## The PC

The runners run as a Windows service under a dedicated local account that is not an administrator, in a folder outside any synced folder, with no access to the maintainer's profile or sign-in caches. Each job starts from cleaned temp folders. The runners never get secrets or a deployment environment. The repository belongs to a user account, so a runner registered on it serves this repository only.

How the PC is set up, checked and taken down is kept in the maintainer's private runbook, not in this public repository.
