# Cloud connection, on-premises gateway or VNet gateway?

Rowan Builders is moving its reporting into Fabric. One database sits in the company's data centre, another is an Azure SQL Database behind a private endpoint, an analyst already runs a personal gateway, and a three-hour nightly copy keeps failing. The data lead asks which connection path each one needs.

## What you'll do

Choose between an on-premises data gateway, its personal mode and a virtual network data gateway for a data source, and know what each needs and supports.

## Notes

- The on-premises data gateway is a locally installed Windows application that acts as a bridge between on-premises data sources and Microsoft cloud services, including Fabric and Power BI. Standard mode lets multiple users connect to multiple on-premises sources with all supported services. Personal mode allows one user, can't be shared and can be used only with Power BI ([on-premises data gateway](https://learn.microsoft.com/en-us/data-integration/gateway/service-gateway-onprem)).
- In Fabric, an on-premises connection is created in Manage connections and gateways and used by Dataflow Gen2, pipelines and Copy job ([access on-premises data](https://learn.microsoft.com/en-us/fabric/data-factory/how-to-access-on-premises-data)).
- A virtual network (VNet) data gateway connects Microsoft cloud services to Azure data services in a virtual network without an on-premises gateway. It's Microsoft-managed, so nothing is installed, and it can be used with private endpoints. It runs Dataflow Gen2, pipelines, Copy job, Mirroring, Power BI semantic models and paginated reports, but not Power BI dataflows or datamarts, and it needs a P or F SKU, or A4 or higher ([VNet data gateway](https://learn.microsoft.com/en-us/data-integration/vnet/overview)).
- A cloud connection's authentication method is Basic, OAuth2 or Service Principal; with OAuth2, long-running queries might fail if they exceed the token's expiration ([data source management](https://learn.microsoft.com/en-us/fabric/data-factory/data-source-management)).

## Common mistakes

- Using a personal mode gateway for shared Fabric items: it serves one user and only Power BI.
- Reopening a public endpoint to avoid a gateway, when a VNet data gateway works with private endpoints.
- Assuming a VNet data gateway runs every item or capacity: Power BI dataflows and datamarts aren't supported, and A1 to A3 aren't either.
- Keeping OAuth2 on a load that runs for hours.

## What this run proves

- You can pick the gateway or connection each scenario needs, and what it requires and supports, with the reason and source page shown afterwards.

## What it doesn't prove

- That you can set up a connection or gateway: nothing is installed, connected or run here. This is knowledge only.
- Network, firewall and Azure subscription set-up for a VNet data gateway.

## Sources

- [What is an on-premises data gateway?](https://learn.microsoft.com/en-us/data-integration/gateway/service-gateway-onprem)
- [What is a virtual network (VNet) data gateway?](https://learn.microsoft.com/en-us/data-integration/vnet/overview)
- [Data source management (Fabric)](https://learn.microsoft.com/en-us/fabric/data-factory/data-source-management)
- [Access on-premises data in Fabric](https://learn.microsoft.com/en-us/fabric/data-factory/how-to-access-on-premises-data)
