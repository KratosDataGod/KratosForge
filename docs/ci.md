# Project checks in your CI pipeline (Preview)

`fabric-desktop ci check` runs a project's checks on a pull request, in your own GitHub Actions or Azure DevOps pipeline, so a team can make them a merge gate. The checks are the same ones KratosForge runs before a promote. It prints one report and exits with a code your pipeline gates on. It is a command for your pipeline, with no screen in the app.

It reads files on the runner only. It signs in to nothing and calls no platform, Fabric or OneLake. KratosForge stores no secret, and the example pipelines give their jobs none.

## What it checks

The checks come in two parts, so a team can run each as its own required job:

- **The policy part** (`--part policy`) is governance and the deploy plan. It reads the project's files but imports none of its Python, so nothing in the pull request can change its result.
- **The code part** (`--part code`) is the save gate and the tests. Both import the pull request's own Python, because the save gate checks that every hook and custom step imports. They run in a separate process, after the policy part, with a one-hour limit.

Without `--part`, one run does both, the policy part first.

| Check | Part | Runs when | What fails it |
| --- | --- | --- | --- |
| **Save gate** | code | `--project` | Anything Save refuses in the metadata project: a broken entity file, a read that breaks the layer rules, an unknown column, and the rest of the [save gate](metadata-guide.md#6-quality-checks-quarantine-and-the-four-gates). |
| **Governance** | policy | `--package`, `--require-pin` or a pinned hash in `KRATOSFORGE_POLICY_PACKAGE_SHA256` | An Error finding (from a high or critical policy) that no exception covers. It is the same check as `fabric-desktop governance check` ([offline policy packages](governance-guide.md#when-the-platform-cant-be-reached)). |
| **Deploy plan** | policy | `--deploy-env` | An error in the Fabric Git or fabric-cicd folder once its `parameter.yml` is applied for that environment: a file that isn't valid JSON, a notebook with no cells, an item that points at a lakehouse or notebook in another workspace. These are the offline checks KratosForge's deployment preview runs. |
| **Tests** | code | `--project` | A failed or broken test in the project's `tests/test_*.py`, or a test that custom code names but doesn't exist. They run the way the promote gate runs them (plain `assert` functions, with `tmp_path` as the only fixture), in the code part's separate process. If that process stops, runs past an hour or leaves no result, the report has one refused `code` check instead of the save gate and tests. |

The deploy plan lists the items that would deploy, the order they would go in, what each needs, and how many parameter replacements were made. It is a plan made from the files alone. It doesn't compare them with what the workspace holds now, and it writes nothing.

- **Ids it can't check.** If an item needs an id that is in neither the source nor the plan, the plan shows a note, not an error, because checking it means reading the workspace.
- **Other workspaces.** Pass `--workspace-id` with the target workspace's id and an item that points at a different workspace fails the plan. Without the id, that check is a note too.

## Exit codes and the report

| Exit | Status | Meaning |
| --- | --- | --- |
| 0 | `passed` | Every check that ran passed. |
| 1 | `failed` | At least one check found a problem. |
| 2 | `refused` | A check couldn't run, or there was nothing to check. Examples: a missing or wrong pin, a package for another project, a folder that isn't there, a `--workspace-id` that isn't an id. A refused check makes the whole run refused, even when another check failed, so a broken setup never shows green. |

`--json` prints the report instead of lines, and `--report FILE` also writes it to a file the pipeline keeps. The report has `report_version`, `status`, `exit_code`, and one entry per check with its `status`, `summary` and `findings`. The tests check also lists each test. Each check keeps up to 500 findings and says how many there were. `signed_in` and `wrote_to_fabric` are always `false`.

```
fabric-desktop ci check --part policy --project project --package policies.json --require-pin --max-age 30 \
  --deploy-env TEST --repo . --deploy-folder fabric --workspace-id <test workspace id> --report kratosforge-policy.json
fabric-desktop ci check --part code --project project --report kratosforge-code.json
```

## Set it up

1. **Lay out the repository.** The metadata project goes in one folder (the one with `layers.toml`). Give its `project.toml` a `[project] name`, because the checkout's folder may not be named after the project and the policy package is for that name. The Fabric Git or fabric-cicd items go in another folder, with `parameter.yml` at its root.
2. **Take a policy package** where the platform can be reached, and commit it: `fabric-desktop governance package --out policies.json`. It prints the SHA-256 to pin. Put the hash in a variable a pull request can't change: a repository variable in GitHub, or a variable group in Azure DevOps. Put `policies.json` under `CODEOWNERS`.
3. **Copy an example pipeline:** [GitHub Actions](https://github.com/KratosDataGod/KratosForge/blob/main/examples/ci/github-actions.yml) or [Azure DevOps](https://github.com/KratosDataGod/KratosForge/blob/main/examples/ci/azure-pipelines.yml). Set `KRATOSFORGE_REF` to the KratosForge commit you have reviewed, never a branch, and set the paths to your layout. Both examples have two jobs, `policy` and `code`. They run on a Windows runner with Python 3.12 and install the engine with pip from that commit.
4. **Make it a merge gate.** In GitHub, add both jobs as required status checks in the branch protection rule. In Azure DevOps, add the pipeline as a build validation policy on the target branch.

## Keep the job safe

- **It runs the pull request's code.** The code part runs Python from the pull request, so neither job gets secrets, a service connection or more than read access to the repository, as the examples set them up. Don't add a sign-in step. Keep the two parts in separate jobs. Code running on a runner can end the process that reports on it, so only a separate job keeps the policy result out of its reach. The code part can still misreport its own save gate and test results, the same as editing a test in the pull request would.
- **Pin what the pull request can't change.** The policy package's hash comes from a protected variable, and `--require-pin` refuses the check when that variable is missing. Editing `policies.json` and recomputing its hashes doesn't get past it.
- **Run the `fabric-desktop` command, not `python -m`.** `python -m` puts the current folder first on Python's path before KratosForge starts, so a module in the checkout named like a standard one would run in its place. The examples call the `fabric-desktop` command. If you must use `python`, use `python -P -m fabric_desktop.cli`, which leaves the current folder off the path.
- **Protect the pipeline file.** A pull request runs its own copy of the workflow file, so it could drop `--require-pin`, or the whole step, and still report the check green. Put `.github/workflows/kratosforge.yml` or `azure-pipelines.yml` under `CODEOWNERS` with `policies.json`, and require a code owner's review on the target branch.
- **Use hosted runners.** The examples run on GitHub-hosted and Microsoft-hosted Windows runners, which start clean for each job. A self-hosted runner would run a fork's test code on your own machine.
- **Pin the engine.** Install KratosForge from a reviewed commit, so an update reaches your pipeline only when you change the commit.
- **What it doesn't do.** It doesn't run the project's transforms, read data, check data quality or compare with the workspace. Those need the platform, Fabric or OneLake, and this command uses none of them. `fabric-desktop parity-check` checks KratosForge's own translations, not your project, so it isn't part of this check.

## Run a notebook in your pipeline (Preview)

`fabric-desktop nb run` runs a notebook file from top to bottom, with no screen and no sign-in, so a pipeline can check that it still runs. It uses the same kernel as the app's local runs, so `spark`, `display` and `notebookutils` work as they do on a PC.

```
fabric-desktop nb run "notebooks/Daily sales.ipynb" --param region=eu --param days=7 --keep-outputs out.ipynb --report nb-run.json
```

- **Parameters.** Each `--param name=value` is set in a cell added after the cell tagged `parameters`, as Fabric does. A value that reads as JSON is used as JSON (`7`, `true`, `[1, 2]`, `"eu"`), and anything else is text. With no `parameters` cell, they're set before the first cell and the report says so.
- **What runs.** Every code cell, in order. Markdown and empty cells, frozen cells and the step marked to run in Fabric are skipped. The run stops at the first cell that fails. `sys.exit()` or `raise SystemExit` in a cell counts as a failed cell, even with 0, because only `notebookutils.notebook.exit()` ends a Fabric notebook early. `notebookutils.notebook.exit()` ends it the way it does in Fabric, as a pass.
- **Where it runs.** In a separate process, from the folder the command is run in, so relative paths read from there. It can import modules from the notebook's folder, which load after the engine's own. `--timeout` (default 3600 seconds) stops the process, and anything it started, when it runs too long. Anything a cell leaves running is ended when the run ends. The pipeline's credential variables (GitHub's token and OpenID Connect request variables, Azure DevOps' `SYSTEM_ACCESSTOKEN` and any `AZURE_*`, `ARM_*` or `IDENTITY_*` variable) are hidden from the notebook, and a user name and password in a proxy address are taken out.
- **Outputs.** `--keep-outputs FILE` writes a copy of the notebook with each cell's outputs. The notebook itself is never changed.

| Exit | Status | Meaning |
| --- | --- | --- |
| 0 | `passed` | Every code cell ran, or the notebook exited with `notebookutils.notebook.exit()`. |
| 1 | `failed` | A cell failed. The report names the cell and has its error and traceback. |
| 2 | `refused` | It couldn't run because the file isn't a notebook, a `--param` isn't `name=value`, the run went past `--timeout`, or the process ended without a result. |

`--json` prints the report and `--report FILE` writes it. `signed_in` and `wrote_to_fabric` are always `false`. The kernel has no token, so a cell that reads OneLake, calls Fabric or asks `notebookutils.credentials` for a token fails. Use local files or the [lakehouse module](notebooks.md#the-lakehouse-module) with data in the repository.

It runs the pull request's code, so run it in the code job, never in a job with secrets or a sign-in. As with tests, a notebook could falsely report that it passed.

## What comes next

This is stage 1 of PB-145. Each later stage builds on the one before, and none starts without its own review.

| Stage | What it adds | Rules it keeps |
| --- | --- | --- |
| **1. Checks and a plan from files** (this page) | `ci check` with the save gate, tests, governance and a deploy plan from the files, in a policy part and a code part, with a JSON report, exit codes, and two-job example pipelines tested against fakes on a Windows runner. | Nothing signs in, nothing is stored, nothing is written. |
| **2. Plan against the workspace** | `ci plan --workspace-id`: the deployment preview's compare (New, Changed, Same, only in the workspace), read with the pipeline's own identity. That is a GitHub OpenID Connect federated credential or an Azure DevOps workload identity service connection, set up by the team, never by KratosForge. It runs in a separate job, only for branches and pull requests the team trusts. | Read-only Fabric calls. KratosForge registers no app, keeps no token on disk and never sees a client secret. Untested on a live tenant until a test-workspace run, so it stays Preview. |
| **3. Apply** | `ci plan --apply`, which deploys the plan only when the pipeline passes `--apply`, the plan has no errors, the fingerprint matches the plan the pull request showed, and the target environment's policy allows a CI deploy. A Prod target also needs its name typed in the pipeline (`--confirm-name`), as a Prod write does in the app. | Without `--apply` it stays a plan. An item that is only in the workspace is never removed. A live run on the test workspace comes first and needs the product owner's approval. |
