CREATE VIEW [dbo].[vw_SalesLegacy]
AS
SELECT o.[CustomerKey], o.[Amount] * 1.0 AS [SalesInOldCurrency]
FROM [dbo].[Orders] AS o;
