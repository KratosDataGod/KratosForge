# Package a job and a pipeline in a bundle and promote it

The orders bundle deploys the nightly job, but the pipeline it refreshes was built by hand in the dev workspace and the job names that pipeline by its ID. Deployed to prod, the job would try to refresh a pipeline that doesn't exist there. Package the pipeline in the bundle beside the job, point the job at it, and make prod write to its own catalog.

## What you'll do

Deploy bundles that package, configure and promote Lakeflow Jobs and Lakeflow Declarative Pipelines across dev, test and prod. You package a job and its pipeline in one bundle and promote both from dev to prod.

## Notes

- resources.jobs and resources.pipelines hold the jobs and pipelines a bundle deploys. Each target deploys its own copy.
- A pipeline has name, catalog, schema and libraries; serverless true runs it on serverless compute.
- libraries lists the pipeline's source: each entry is a notebook, a file or a glob. A glob can't be used together with notebook or file.
- `${resources.<type>.<name>.<field>}` reads a field of a resource in the bundle, such as `${resources.pipelines.orders_silver.id}`.
- A job's pipeline_task.pipeline_id names the pipeline to refresh.
- `${var.<name>}` reads a custom variable. A target's own variables mapping overrides it for that target.
- One and only one target can be default: true. mode is development or production.

## What this run proves

- Your bundle packages the pipeline beside the job, has the job refresh the pipeline deployed with the same target through a ${resources...id} reference, and promotes both from dev to prod with a variable and target overrides, as the bundle docs describe, checked against a model on this PC.

## What it doesn't prove

- That the bundle validates or deploys: the Databricks CLI doesn't run here, and the file is JSON, not YAML.
- That src/orders_silver.sql exists or is a valid pipeline source, or the pipeline's other settings.
