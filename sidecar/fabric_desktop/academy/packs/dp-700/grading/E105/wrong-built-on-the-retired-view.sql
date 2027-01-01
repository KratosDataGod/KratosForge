-- file: dbo/Views/vw_SalesByCustomer.sql
CREATE VIEW [dbo].[vw_SalesByCustomer]
AS
SELECT c.[Name], SUM(o.[SalesInOldCurrency]) AS [Sales]
FROM [dbo].[vw_SalesLegacy] AS o
JOIN [dbo].[Customer] AS c ON c.[CustomerKey] = o.[CustomerKey]
GROUP BY c.[Name];
-- delete: dbo/Views/vw_SalesLegacy.sql
