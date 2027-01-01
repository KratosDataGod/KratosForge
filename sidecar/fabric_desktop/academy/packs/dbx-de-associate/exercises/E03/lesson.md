# Choose compute for five workloads: serverless, SQL warehouse, job, all-purpose

The data platform team is moving five workloads onto Databricks. Last quarter everything ran on one big all-purpose cluster that nobody turned off, and the bill doubled. Pick the compute for each workload from what it needs, and set the cost controls that go with your choice.

## What you'll do

Understand Databricks compute services, their characteristics, limits and cost models, and select the most suitable option for each workload. You match five workloads to the compute the docs recommend for them, and set the cost controls that go with each choice.

## Notes

- Serverless compute for jobs is recommended for most automated workloads. Databricks provisions and scales it.
- Classic jobs compute is for non-SQL jobs that need custom cluster settings serverless doesn't offer. The compute terminates when the job completes.
- Classic all-purpose compute: generally avoid it for automated work. On job compute, non-interactive workloads cost significantly less.
- New serverless jobs default to performance-optimized mode. For scheduled batch jobs, try standard mode for lower cost if representative runs meet your timing.
- For notebooks, serverless compute is generally recommended. Workloads that need R or RDD APIs need classic all-purpose compute.
- Idle classic compute keeps accumulating DBU and cloud instance charges until it terminates. Set auto-termination on all interactive compute; the inactivity period is 10 to 43,200 minutes.
- Serverless SQL warehouses are recommended for BI, ETL and exploratory SQL. Pro warehouses are for when serverless isn't available or you need custom networking.

## What this run proves

- Your choices put each workload on the compute the Databricks docs recommend for its needs, with standard mode for a batch job that has time to spare and auto-termination on interactive classic compute, checked against a model on this PC.

## What it doesn't prove

- That the compute starts, runs the workload or costs what you expect: no Databricks workspace is used, and nothing is created.
- Sizing: node types, worker counts, autoscaling ranges, warehouse sizes, Photon or spot instances.
- Serverless limits beyond the ones these teams gave you; check the serverless compute limitations page for a real workload.
