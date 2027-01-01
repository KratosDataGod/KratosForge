# Estimate the cost of a nightly job on three compute choices

The nightly orders job runs by hand on an all-purpose cluster, and finance wants to know what moving it would save. You have the job's runtime, made-up rates for each choice and one representative serverless run from the billing table. Estimate the nightly and monthly cost of each choice and say which is cheapest.

## What you'll do

Understand Databricks compute services, their characteristics, limits and cost models, and select the most suitable option for each workload. You work out what one nightly job costs on all-purpose compute, classic jobs compute and serverless, from rates you're given, and see where the money goes.

## Notes

- Classic compute costs include Databricks Units (DBUs) plus virtual machine, disk and network costs.
- Job compute terminates when the job is complete. Non-interactive workloads cost significantly less on job compute than on all-purpose compute.
- Idle compute keeps accumulating DBU and cloud instance charges during the inactivity period before auto-termination.
- Serverless compute runs in the serverless compute plane, which Databricks manages; you don't provision compute in your cloud account.
- To compare costs for real, run a representative workload and read its DBU usage in the billing system table, system.billing.usage.
- The rates in this exercise are made up. Real prices depend on cloud, region, plan and SKU.

## What this run proves

- Your billed hours, nightly and monthly costs and cheapest choice match the given rates, with idle time until auto-termination counted for all-purpose compute, VM cost counted for classic compute, and serverless priced from its DBUs per run, checked against a model on this PC.

## What it doesn't prove

- Real prices: the rates are made up for the exercise. Real prices depend on cloud, region, plan and SKU; see the Databricks pricing page and your billing system tables.
- Start-up time, autoscaling, spot instances, storage or network costs.
- That a real run takes the same time or the same DBUs on each choice: measure a representative run before you decide.
