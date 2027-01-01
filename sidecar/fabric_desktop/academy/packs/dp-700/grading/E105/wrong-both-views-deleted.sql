-- file: dbo/Views/vw_SalesByCustomer.sql
CREATE VIEW [dbo].[vw_SalesByCustomer]
AS
SELECT c.[Name], SUM(o.[Amount]) AS [Sales]
FROM [dbo].[Orders] AS o
JOIN [dbo].[Customer] AS c ON c.[CustomerKey] = o.[CustomerKey]
GROUP BY c.[Name];
-- delete: dbo/Views/vw_SalesLegacy.sql
-- delete: dbo/Views/vw_CustomerOrders.sql
