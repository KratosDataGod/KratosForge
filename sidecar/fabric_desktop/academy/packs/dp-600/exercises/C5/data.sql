-- C5 data: the tables behind Larkspur Home Goods' sales model, as the model loads them today.
-- DuckDB SQL. Every value comes from fixed lists or from arithmetic on a row number, so the data is the
-- same on every run and every PC. Nothing here is real; the e-mail addresses are on example.com.
-- Load it with duckdb: con.execute(open("data.sql").read()). Read these tables; don't change this file.

CREATE TABLE Region AS SELECT * FROM (VALUES
  ('North', 'north.manager@example.com'),
  ('South', 'south.manager@example.com'),
  ('East', 'east.manager@example.com'),
  ('West', 'west.manager@example.com')
) AS t(Region, ManagerEmail);

CREATE TABLE Store AS SELECT * FROM (VALUES
  (1, 'Larkspur Harbourside', 'North'), (2, 'Larkspur Fellgate', 'North'),
  (3, 'Larkspur Southbank', 'South'), (4, 'Larkspur Marsh Lane', 'South'),
  (5, 'Larkspur Eastcote', 'East'), (6, 'Larkspur Rookery', 'East'),
  (7, 'Larkspur Westmere', 'West'), (8, 'Larkspur Tidewell', 'West')
) AS t(StoreKey, StoreName, Region);

CREATE TABLE Product AS SELECT * FROM (VALUES
  (1, 'Linen throw', 'Textiles', 'Red', 34.00::DECIMAL(10,2)),
  (2, 'Wool blanket', 'Textiles', 'Blue', 79.00::DECIMAL(10,2)),
  (3, 'Cotton cushion', 'Textiles', 'Red', 18.50::DECIMAL(10,2)),
  (4, 'Stoneware mug', 'Kitchen', 'Black', 9.75::DECIMAL(10,2)),
  (5, 'Cast iron pan', 'Kitchen', 'Black', 54.00::DECIMAL(10,2)),
  (6, 'Oak board', 'Kitchen', 'Natural', 27.25::DECIMAL(10,2)),
  (7, 'Glass vase', 'Decor', 'Blue', 22.00::DECIMAL(10,2)),
  (8, 'Brass lamp', 'Decor', 'Gold', 96.50::DECIMAL(10,2)),
  (9, 'Wall mirror', 'Decor', 'Gold', 120.00::DECIMAL(10,2)),
  (10, 'Rattan basket', 'Storage', 'Natural', 31.00::DECIMAL(10,2)),
  (11, 'Linen box', 'Storage', 'Red', 15.80::DECIMAL(10,2)),
  (12, 'Shelf unit', 'Storage', 'White', 145.00::DECIMAL(10,2))
) AS t(ProductKey, ProductName, Category, Color, ListPrice);

CREATE TABLE Promotion AS SELECT * FROM (VALUES
  (1, 'Spring home refresh'), (2, 'Kitchen week'), (3, 'Cosy winter')
) AS t(PromotionKey, PromotionName);

-- Which products each promotion covers: a product can be in several promotions.
CREATE TABLE PromotionProduct AS SELECT * FROM (VALUES
  (1, 1), (1, 7), (1, 10), (2, 4), (2, 5), (2, 6), (3, 1), (3, 2), (3, 8)
) AS t(PromotionKey, ProductKey);

-- Customers come from the shop's CRM and from the ERP. Six customers are in both, and three of those
-- have moved region in the newer record.
CREATE TABLE Customer AS
SELECT i AS CustomerID, 'Customer ' || lpad(CAST(i AS VARCHAR), 3, '0') AS CustomerName,
       ['North', 'South', 'East', 'West'][(i % 4) + 1] AS Region, 'CRM' AS SourceSystem,
       TIMESTAMP '2025-01-01 00:00:00' AS UpdatedAt
FROM range(1, 41) AS t(i)
UNION ALL
SELECT i, 'Customer ' || lpad(CAST(i AS VARCHAR), 3, '0'),
       CASE WHEN i IN (5, 19, 33) THEN ['North', 'South', 'East', 'West'][((i + 1) % 4) + 1]
            ELSE ['North', 'South', 'East', 'West'][(i % 4) + 1] END,
       'ERP', TIMESTAMP '2025-09-01 00:00:00' + to_days(CAST(i AS INTEGER))
FROM range(1, 41) AS t(i) WHERE i IN (5, 12, 19, 26, 33, 38);

CREATE TABLE "Date" AS
SELECT CAST(strftime(d, '%Y%m%d') AS INTEGER) AS DateKey, CAST(d AS DATE) AS "Date",
       year(d) AS "Year", month(d) AS MonthNumber, strftime(d, '%Y-%m') AS YearMonth
FROM range(DATE '2025-01-01', DATE '2026-08-01', INTERVAL 1 DAY) AS t(d);

-- Sales lines, two per order, 1 January 2025 to 30 June 2026. OrderDateTime is to the second, RowGuid is a
-- unique text per line, and SalesOrderNumber is text with an SO prefix.
CREATE TABLE Sales AS
WITH lines AS (
  SELECT i, DATE '2025-01-01' + CAST((i * 7919) % 546 AS INTEGER) AS order_date
  FROM range(1, 1201) AS t(i)
)
SELECT 'SO' || CAST(100000 + (i + 1) // 2 AS VARCHAR) AS SalesOrderNumber,
       CAST(2 - i % 2 AS INTEGER) AS LineNumber,
       CAST(order_date AS TIMESTAMP) + to_seconds(CAST((i * 3571) % 86400 AS BIGINT)) AS OrderDateTime,
       CAST(strftime(order_date, '%Y%m%d') AS INTEGER) AS OrderDateKey,
       CAST(strftime(order_date + CAST(i % 5 AS INTEGER), '%Y%m%d') AS INTEGER) AS ShipDateKey,
       CAST(1 + (i * 29 + i // 7 + (i * i) % 11) % 40 AS INTEGER) AS CustomerID,
       CAST(1 + (i * 7) % 12 AS INTEGER) AS ProductKey,
       CAST(1 + (i * 5) % 8 AS INTEGER) AS StoreKey,
       CAST(1 + i % 4 AS INTEGER) AS Quantity,
       CAST((1 + i % 4) * p.ListPrice AS DECIMAL(12,2)) AS SalesAmount,
       CAST(round((1 + i % 4) * p.ListPrice * (0.48 + (i % 9) * 0.04), 2) AS DECIMAL(12,2)) AS CostAmount,
       md5('larkspur-' || CAST(i AS VARCHAR)) AS RowGuid
FROM lines JOIN Product p ON p.ProductKey = 1 + (i * 7) % 12;
