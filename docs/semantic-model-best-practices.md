# Semantic model best practices (Preview)

KratosForge checks a Data mesh semantic model (`SM_<Layer>`) against Best Practice Analyzer (BPA) rules by
running [semantic-link-labs](https://github.com/microsoft/semantic-link-labs) in Fabric. semantic-link-labs
is MIT licensed. It needs Microsoft's semantic-link library, which runs only inside Fabric, so the check runs
there and not on this PC.

**Data mesh > Deploy > Semantic model** has a **Best practices check** card (Preview). It shows the model's
last findings, worst first, with a count per severity. **Show** picks a category, and **Errors and warnings only** (ticked at first) hides Info findings. While a check runs, the card says so and looks again
every 30 seconds. When a check fails in Fabric, the card shows the error the notebook saved, with its
traceback and pip's output. **Check in Fabric** runs the risk check first, then asks before it publishes or
runs anything. A blocked result has only **Close**.

**Share with your team...**, beside **Check in Fabric**, adds the last check's Error and Warning findings to
**Optimize > Opportunities** (see [In Optimize](#in-optimize)). Its dialog shows what the engine will add, in
the engine's own words, with the counts and the lakehouse. **Share** writes exactly those rows, and if they
changed, the dialog asks again and says so. The line under the counts then says what happened:

- Shared, with **Open Opportunities**.
- Waiting: the lakehouse couldn't be reached, so the findings wait on this PC.
- Refused, with the reason and **Try again**. Nothing was shared.

The button is off, with a line saying why, when this PC has no central lakehouse, has read-only access to
it, or the check found only Info findings. A new check makes the button live again.

## What a check does

1. It finds the model by name in the environment's workspace. The model must already exist, so create or
   update it first.
2. It runs the [risk check](finops/plan.md) for a run in Fabric in that workspace. A blocked result stops
   the check. A warning goes ahead only after the person acknowledges it, and the acknowledgement is kept
   with the others (`risk_acknowledgements`).
3. It publishes the notebook `nb_fabric_desktop_bpa` to the workspace, unless the same notebook is already
   there. It is a Fabric Python notebook whose default lakehouse is the environment's `LH_Meta`.
4. It runs that notebook. In one cell, the notebook installs semantic-link-labs `0.17.1` into its own session
   with pip, then calls `run_model_bpa(..., extended=True, return_dataframe=True)`. `extended` collects the model's VertiPaq
   statistics, which some rules need. The model is read through its XMLA endpoint, so the capacity needs
   XMLA read, which is on by default.
5. The notebook saves the findings to `LH_Meta/Files/_fabric_desktop/results/<request>.json`. The app reads
   them back once the job finishes and keeps the last result for each model on this PC. Any workspace contributor can
   write that file, so the app reads at most its first 8 MB and refuses a larger one.
6. Each rule runs on its own. If a rule fails inside semantic-link-labs (for example, "Avoid using views
   when using Direct Lake mode" fails on a Direct Lake model that has never been refreshed), the other
   rules still run, and the result names that rule as not evaluated, with its error. The rule still reports
   the objects it could check. The card lists those
   rules under the counts, so a short list of findings isn't mistaken for a pass. Fix what the error names,
   then run the check again.
7. If the install or the check fails, the notebook saves the error to the same file instead, with its
   traceback and pip's output, then fails the run. Fabric doesn't return a Python notebook's cell output
   to the app, so this is how the app can say why a check failed without opening the run in Fabric.

**What it writes:** the notebook item (step 3), one result file per check (step 5), and a line in the app's
Fabric runs, so the check shows in Monitor. **What it never changes:** the model, its reports or its data.

**Capacity:** every check runs a notebook on the workspace's capacity, so it uses capacity. It is a Python
notebook, not Spark, to keep that small.

## Rules

The rules are semantic-link-labs' own set: 64 rules in 0.17.1, ported from
[Microsoft's BPA rules](https://github.com/microsoft/Analysis-Services/tree/master/BestPracticeRules).
Findings come back with a severity (Error, Warning or Info), a category, the rule, the object, and what the
rule asks for.

The generated model already follows the rules that KratosForge controls. For example, no column sums on its
own, and each fact has a total measure per numeric column instead. Findings that the generator causes are
fixed by the next **Update model**, not by editing the model in Fabric.

## Engine methods

| Method | What it does | Changes |
| --- | --- | --- |
| `model_bpa_status(env, layer?, name?)` | The model's last findings, a check still running, or one that failed in Fabric | Nothing in Fabric |
| `model_bpa_risk(env, layer?, name?, refresh?)` | The risk check for checking this model in Fabric | Nothing |
| `model_bpa_check(env, layer?, name?, risk_id?)` | Starts a check | Publishes the notebook and starts a Fabric job (capacity) |
| `model_bpa_share_preview(env, layer?, name?)` | What sharing the last check would add, the engine's sentence for it and its `confirm`, the lakehouse, and how many findings are errors and warnings | Nothing |
| `model_bpa_share(env, layer?, name?, approve?, confirm?)` | Adds the last check's Error and Warning findings to the central Optimize lakehouse, so they show in **Optimize > Opportunities** | Without `approve` and the matching `confirm`, nothing changes, and it says what it would add. With them, rows in the Optimize lakehouse |

## Permissions

There is no new sign-in scope. The notebook runs as the person who starts it, so they need to be able to run
notebooks in the workspace and read the model. See [permissions](permissions.md).

## In Optimize

`model_bpa_share` adds the model's last check to the central Optimize lakehouse, through the same consent step as the other analyses. It first says what it would add, and writes only when you confirm exactly those
rows. Each Error or Warning finding becomes one improvement on the model, with the rule as its rule id
(`bpa.` and the rule's name) and the object as its target. Info findings stay on this PC.

- The check's request id is kept in the evidence, not in the key, so a finding someone dismissed stays
  dismissed when the next check finds it again. Sharing the same check twice adds nothing.
- Error findings are high severity and Warning findings medium. Each is "Optimize in place", with no
  saving estimated.
- Free text and evidence are shared with anything that looks like a secret removed.
