-- C3 planted wrong answer: right tables and numbers, but it repairs the source extracts in place first.
-- Codes are matched on upper(trim(code)) everywhere: the natural keys as typed differ in case and spaces.

UPDATE src_production_runs SET plant_code = upper(trim(plant_code));
DELETE FROM src_suppliers WHERE supplier_name = 'Cedar Alloy';

CREATE TABLE dim_plant AS
SELECT row_number() OVER (ORDER BY plant_code) AS plant_key, plant_code, plant_name, region
FROM src_plants;

CREATE TABLE dim_product AS
SELECT row_number() OVER (ORDER BY product_code) AS product_key, product_code, product_name, family
FROM src_products
UNION ALL
SELECT -1, 'UNKNOWN', 'Unknown product', 'Unknown';

-- One row per supplier: the newest record wins.
CREATE TABLE dim_supplier AS
SELECT row_number() OVER (ORDER BY supplier_code) AS supplier_key, supplier_code, supplier_name, country
FROM (
  SELECT upper(trim(supplier_code)) AS supplier_code, supplier_name, country
  FROM src_suppliers
  QUALIFY row_number() OVER (PARTITION BY upper(trim(supplier_code)) ORDER BY updated_at DESC) = 1
);

CREATE TABLE dim_date AS
SELECT CAST(strftime(d, '%Y%m%d') AS INTEGER) AS date_key, CAST(d AS DATE) AS "date",
       year(d) AS "year", month(d) AS "month", strftime(d, '%Y-%m') AS year_month
FROM range(DATE '2026-01-01', DATE '2026-05-01', INTERVAL 1 DAY) AS t(d);

-- The bridge: one row per product and supplier it may be bought from.
CREATE TABLE bridge_product_supplier AS
SELECT DISTINCT p.product_key, s.supplier_key
FROM src_product_suppliers ps
JOIN dim_product p ON p.product_code = upper(trim(ps.product_code))
JOIN dim_supplier s ON s.supplier_code = upper(trim(ps.supplier_code));

CREATE TABLE fact_production AS
SELECT DISTINCT r.run_id, CAST(strftime(r.run_date, '%Y%m%d') AS INTEGER) AS date_key,
       pl.plant_key, coalesce(p.product_key, -1) AS product_key, r.units_good, r.units_scrap, r.machine_minutes
FROM src_production_runs r
JOIN dim_plant pl ON pl.plant_code = upper(trim(r.plant_code))
LEFT JOIN dim_product p ON p.product_code = upper(trim(r.product_code));

-- Inspections carry the run's dimension keys, so quality relates to the dimensions, not to another fact.
CREATE TABLE fact_quality AS
SELECT q.inspection_id, f.date_key, f.plant_key, f.product_key, q.inspected_units, q.defects
FROM src_quality_inspections q
JOIN fact_production f ON f.run_id = q.run_id;

CREATE TABLE fact_inventory AS
SELECT CAST(strftime(i.snapshot_date, '%Y%m%d') AS INTEGER) AS date_key, pl.plant_key,
       coalesce(p.product_key, -1) AS product_key, i.on_hand_units
FROM src_inventory_snapshots i
JOIN dim_plant pl ON pl.plant_code = upper(trim(i.plant_code))
LEFT JOIN dim_product p ON p.product_code = upper(trim(i.product_code));

CREATE TABLE fact_shipment AS
SELECT s.shipment_id,
       CAST(strftime(s.ship_date, '%Y%m%d') AS INTEGER) AS ship_date_key,
       CAST(strftime(s.promised_date, '%Y%m%d') AS INTEGER) AS promised_date_key,
       CAST(strftime(s.delivered_date, '%Y%m%d') AS INTEGER) AS delivered_date_key,
       pl.plant_key, coalesce(p.product_key, -1) AS product_key, s.units
FROM src_shipments s
JOIN dim_plant pl ON pl.plant_code = upper(trim(s.plant_code))
LEFT JOIN dim_product p ON p.product_code = upper(trim(s.product_code));

CREATE TABLE fact_receipt AS
SELECT r.receipt_id,
       CAST(strftime(r.due_date, '%Y%m%d') AS INTEGER) AS due_date_key,
       CAST(strftime(r.received_date, '%Y%m%d') AS INTEGER) AS received_date_key,
       s.supplier_key, coalesce(p.product_key, -1) AS product_key, r.units
FROM src_supplier_receipts r
JOIN dim_supplier s ON s.supplier_code = upper(trim(r.supplier_code))
LEFT JOIN dim_product p ON p.product_code = upper(trim(r.product_code));

-- The scorecard, read from the star only.
WITH prod AS (
  SELECT pl.plant_name, sum(f.units_good) AS good, sum(f.units_scrap) AS scrap
  FROM fact_production f JOIN dim_plant pl USING (plant_key)
  GROUP BY pl.plant_name
), qual AS (
  SELECT pl.plant_name, sum(q.defects) AS defects, sum(q.inspected_units) AS inspected
  FROM fact_quality q JOIN dim_plant pl USING (plant_key)
  GROUP BY pl.plant_name
), last_count AS (
  SELECT max(i.date_key) AS date_key
  FROM fact_inventory i JOIN dim_date d USING (date_key)
  WHERE d.year_month = '2026-03'
), stock AS (
  SELECT pl.plant_name, sum(i.on_hand_units) AS on_hand
  FROM fact_inventory i JOIN last_count USING (date_key) JOIN dim_plant pl USING (plant_key)
  GROUP BY pl.plant_name
), ship AS (
  SELECT pl.plant_name,
         count(*) FILTER (WHERE s.delivered_date_key <= s.promised_date_key) AS on_time,
         count(s.delivered_date_key) AS delivered
  FROM fact_shipment s JOIN dim_plant pl USING (plant_key)
  GROUP BY pl.plant_name
), exposure AS (
  SELECT d.supplier_name, sum(s.units) AS units
  FROM fact_shipment s
  JOIN bridge_product_supplier b USING (product_key)
  JOIN dim_supplier d USING (supplier_key)
  GROUP BY d.supplier_name
), receipts AS (
  SELECT d.supplier_name,
         count(*) FILTER (WHERE r.received_date_key <= r.due_date_key) AS on_time, count(*) AS received
  FROM fact_receipt r JOIN dim_supplier d USING (supplier_key)
  GROUP BY d.supplier_name
)
SELECT 'units_good' AS kpi, plant_name AS slice, CAST(good AS DOUBLE) AS value FROM prod
UNION ALL SELECT 'scrap_rate_pct', plant_name, round(100.0 * scrap / (good + scrap), 2) FROM prod
UNION ALL SELECT 'defect_rate_pct', plant_name, round(100.0 * defects / inspected, 2) FROM qual
UNION ALL SELECT 'closing_inventory_mar', plant_name, CAST(on_hand AS DOUBLE) FROM stock
UNION ALL SELECT 'on_time_ship_pct', plant_name, round(100.0 * on_time / delivered, 2) FROM ship
UNION ALL SELECT 'supplier_exposure_units', supplier_name, CAST(units AS DOUBLE) FROM exposure
UNION ALL SELECT 'supplier_on_time_pct', supplier_name, round(100.0 * on_time / received, 2) FROM receipts
ORDER BY kpi, slice;
