# Configure a Lakeflow Connect managed ingestion into a governed schema

Sales operations wants Salesforce Accounts and Opportunities in main.sales_bronze, refreshed daily, with the full change history of Opportunities. A draft pipeline puts credentials in its definition, adds an ingestion gateway, and its author asked for ALL PRIVILEGES on the catalog. Finish the managed ingestion so it is governed by Unity Catalog and asks for no more than it needs.

## What you'll do

Configure Lakeflow Connect to reliably ingest data from diverse enterprise sources into Unity Catalog-governed tables. You finish a managed Salesforce ingestion: the connection it uses, where each object lands, which object keeps history, the schedule, and the least privileges the engineer needs.

## Notes

- Managed connectors in Lakeflow Connect ingest with pipelines governed by Unity Catalog, on serverless compute. Serverless compute must be enabled in the workspace.
- A connection is a Unity Catalog securable object that stores the source's authentication details, so pipelines don't need credentials in their configuration.
- SaaS and file connectors use a connection, an ingestion pipeline and destination tables. Database connectors add an ingestion gateway and staging storage.
- In a bundle, the pipeline's ingestion_definition names connection_name and lists objects; each table has source fields such as source_table, and destination_catalog and destination_schema.
- By default history tracking is off (SCD type 1). table_configuration with scd_type SCD_TYPE_2 turns it on. APPEND_ONLY is for query-based connectors only.
- Each schedule creates a job with the ingestion pipeline as a task.
- To use an existing connection you need USE CONNECTION or ALL PRIVILEGES on it; USE CATALOG on the target catalog; and USE SCHEMA and CREATE TABLE on an existing schema. Creating a connection needs CREATE CONNECTION on the metastore.

## What this run proves

- Your ingestion uses the existing Unity Catalog connection with no credentials in the pipeline, has no gateway for a SaaS source, lands both objects in main.sales_bronze with history tracking (SCD type 2) on Opportunity only, refreshes once a day, and asks for USE CONNECTION, USE CATALOG, USE SCHEMA and CREATE TABLE and nothing broader, as the Lakeflow Connect docs describe, checked against a model on this PC.

## What it doesn't prove

- That the pipeline is created or runs: no Databricks workspace or Salesforce org is used, and the definition is JSON, not a bundle's YAML.
- The Salesforce side: the integration user, its permissions and API limits.
- Database connectors, which add an ingestion gateway and staging storage; column selection; and the history columns a real run adds.
