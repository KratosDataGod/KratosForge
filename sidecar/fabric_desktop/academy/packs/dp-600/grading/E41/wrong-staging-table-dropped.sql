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

-- file: dbo/StoredProcedures/usp_UpsertDimCustomer.sql
CREATE PROCEDURE [dbo].[usp_UpsertDimCustomer]
AS
BEGIN
    UPDATE d
    SET d.[Name] = c.[Name], d.[City] = c.[City], d.[UpdatedAt] = SYSUTCDATETIME()
    FROM [dbo].[DimCustomer] AS d
    JOIN [dbo].[vw_CustomerChanges] AS c ON c.[CustomerID] = d.[CustomerID]
    WHERE c.[ChangeType] = 'update';

    INSERT INTO [dbo].[DimCustomer] ([CustomerID], [Name], [City], [UpdatedAt])
    SELECT c.[CustomerID], c.[Name], c.[City], SYSUTCDATETIME()
    FROM [dbo].[vw_CustomerChanges] AS c
    WHERE c.[ChangeType] = 'insert';
END

-- delete: dbo/Tables/StgCustomer.sql
