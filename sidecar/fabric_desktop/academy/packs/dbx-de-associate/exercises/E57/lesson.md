# Broken: a cluster won't start and a library clashes

The geo_enrichment job hasn't run for three nights: its job compute terminates while starting. The workspace had kept DBFS init scripts and DBFS-root libraries working for legacy jobs, and that exception ended three nights ago. Before that, the last runs that did start failed with an ImportError, after someone pinned a library to fix a warning and a new release of another one came out. Use the event log and the driver log to fix the compute so it starts and the job's libraries load, without changing anything that wasn't broken.

## What you'll do

Diagnose cluster startup failures, library conflicts, and out-of-memory issues.

## The recorded logs

These lines are made up for this lab.

Compute event log, last start attempt:

```text
2026-12-21 02:00:04  CREATING            Compute created by geo-etl-sp
2026-12-21 02:03:41  INIT_SCRIPTS_STARTED
2026-12-21 02:03:42  TERMINATING         Reason: INIT_SCRIPT_FAILURE
                     Cluster scoped init script dbfs:/databricks/init/install_gdal.sh failed:
                     Init scripts on DBFS are no longer supported.
```

Driver log from the last run that got past start-up:

```text
ImportError: pyarrow 8.0.0 is installed, but this module needs pyarrow 14.0.1 or later
WARNING: geo-helpers 4.0.0 installed (was 3.2.0): breaking change, geo_helpers.enrich() removed
```

## Why compute fails to start

- Look at the compute's event log first. The termination reason says which step failed.
- `INIT_SCRIPT_FAILURE`: a cluster-scoped init script couldn't be loaded from its location, or exited with a non-zero status. If any node's script fails, the launch fails. Read the init script logs for the cause.
- Init scripts on DBFS have reached end of life. Store them in Unity Catalog volumes, as workspace files, or in cloud object storage.

## Library clashes

When you `import` a library, the copy with the highest precedence wins: notebook-scoped libraries (`%pip`), then compute-scoped libraries, then the libraries included in Databricks Runtime. Installing a compute library that the runtime already has replaces the runtime's version for every notebook on that compute.

- Pin versions for jobs: `geo-helpers==3.2.0`. Without a version, each start installs the latest release.
- Libraries in the DBFS root are deprecated and disabled by default from Databricks Runtime 15.1. Use workspace files, Unity Catalog volumes or a package repository.
- Two notebooks that need different versions: use notebook-scoped `%pip install` in each.

## The settings document

`compute.json` follows the Clusters API: an init script is `{"volumes": {"destination": "/Volumes/..."}}` (or `workspace`, `dbfs`), a library is `{"pypi": {"package": "name==version"}}` or `{"whl": "path"}`. The platform team has already copied the script to `/Volumes/ops/platform/init/install_gdal.sh` and the wheel to `/Volumes/ops/platform/wheels/orders_utils-2.4.1-py3-none-any.whl`.

## What this run proves

- Your compute settings load the init script from a Unity Catalog volume, remove the pin that replaced a runtime library, pin the library that changed overnight, install the wheel from a volume instead of the DBFS root, and change nothing else, as the Databricks docs on init scripts and libraries describe, checked against a model on this PC.

## What it doesn't prove

- That the compute starts or that the libraries install: nothing starts here, and the event log and driver log are recordings.
- Network, cloud quota or permission problems, which also stop compute from starting.
