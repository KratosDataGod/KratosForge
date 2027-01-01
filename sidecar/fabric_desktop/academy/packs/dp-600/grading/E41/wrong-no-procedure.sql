-- file: dbo/Views/vw_CustomerChanges.sql
CREATE VIEW [dbo].[vw_CustomerChanges]
AS
SELECT s.[CustomerID], s.[Name], s.[City],
       CASE WHEN d.[CustomerID] IS NULL THEN 'insert' ELSE 'update' END AS [ChangeType]
FROM [dbo].[StgCustomer] AS s
LEFT JOIN [dbo].[DimCustomer] AS d ON d.[CustomerID] = s.[CustomerID]
WHERE d.[CustomerID] IS NULL
   OR ISNULL(d.[Name], '') <> ISNULL(s.[Name], '')
   OR ISNULL(d.[City], '') <> ISNULL(s.[City], '');
