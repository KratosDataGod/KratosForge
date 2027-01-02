CREATE VIEW [dbo].[vw_CustomerOrders]
AS
SELECT c.[Name], COUNT(*) AS [Orders]
FROM [dbo].[Orders] AS o
JOIN [dbo].[Customer] AS c ON c.[CustomerKey] = o.[CustomerKey]
GROUP BY c.[Name];
