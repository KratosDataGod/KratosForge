CREATE TABLE [dbo].[Orders]
(
    [OrderKey] INT NOT NULL,
    [CustomerKey] INT NOT NULL,
    [Quantity] INT NULL,
    [Amount] DECIMAL(10, 2) NULL
);
