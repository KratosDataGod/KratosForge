# Lakehouse, warehouse, eventhouse or semantic model for six workloads

Cobalt Kitchenware's analytics engineer is reviewing an architecture draft that put files in a warehouse, finance's transactional loads in a lakehouse and the sales reporting model in a warehouse. The review board wants each of six workloads placed where its work fits, and to know which store needs an extra switch before other engines can read it.

## What you'll do

Record a store for each of six workloads and list the workloads whose store needs OneLake availability turned on.

## How it runs here

This lab is a simulation of service behaviour, not Fabric. settings.json holds the scenario's facts and the answers you record. Check my work reads it as data against rules taken from the Learn pages below; Run lists every setting so you can see what the checks read. Nothing connects to a service.

## Notes

- Use cases from the data store decision guide: eventhouse for streaming event data and high-granularity interactive analytics; warehouse for enterprise data warehousing, SQL-based BI and full SQL transaction support; lakehouse for big data and machine learning over unstructured, semi-structured or structured data, and data engineering.
- Between a warehouse and a lakehouse the deciding points are the team's skills and the need for multi-table transactions. T-SQL users who only read, never writing INSERT, UPDATE or DELETE, can consume a lakehouse. Most existing SQL Server T-SQL code works in a warehouse.
- A semantic model represents a source of data ready for reporting and visualization; its design includes data preparation queries, relationships and calculations.
- All Fabric data stores are in OneLake in open table format by default, except a KQL database in an eventhouse, where OneLake availability is opt-in.

## Common mistakes

- Choosing by language alone: T-SQL readers don't need a warehouse, and the deciding point is who writes and whether loads need multi-table transactions.
- Putting streaming events in a lakehouse because they'll end up as files: interactive, fine-grained queries over recent events are the eventhouse's job.
- Treating a semantic model as just another warehouse: it represents data ready for reporting and visualization, with the model's relationships and calculations.
- Assuming every store needs OneLake availability turned on: only the eventhouse's KQL database is opt-in.

## What this run proves

- Your store for each workload matches the data store decision guide and the semantic model overview: eventhouse for streaming interactive analytics, warehouse for transactional T-SQL warehousing, lakehouse for Spark, files and read-only SQL consumers, semantic model for the report-ready layer, checked against a model on this PC.
- You know which store's data reaches OneLake only after you opt in.

## What it doesn't prove

- That any store is created, loaded or queried: nothing runs here.
- SQL database and Cosmos DB in Fabric, which this exercise leaves out.
- Storage modes for the semantic model, and costs or capacity sizes for any store.

## Sources

- [Choose a data store (decision guide)](https://learn.microsoft.com/en-us/fabric/fundamentals/decision-guide-data-store)
- [Semantic models in the Power BI service](https://learn.microsoft.com/en-us/power-bi/connect-data/service-datasets-understand)
- [Eventhouse OneLake availability](https://learn.microsoft.com/en-us/fabric/real-time-intelligence/event-house-onelake-availability)
