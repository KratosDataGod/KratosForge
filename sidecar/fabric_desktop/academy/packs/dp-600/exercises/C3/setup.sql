-- C3 practice data: Kestrel Valve Works, a made-up valve maker with three plants, January to March 2026.
-- DuckDB SQL. Every value comes from fixed lists or from arithmetic on a row number, so the data is the
-- same on every run and every PC. Nothing here is real. The src_ tables are the source extracts: read them,
-- never change them.

CREATE TABLE src_plants AS SELECT * FROM (VALUES
  ('NOR', 'Northfield Works', 'North'),
  ('MID', 'Midvale Works', 'Central'),
  ('STH', 'Southmere Works', 'South')
) AS t(plant_code, plant_name, region);

CREATE TABLE src_products AS SELECT * FROM (VALUES
  ('PRD-001', 'Gate valve 50mm', 'Valves', 41.00::DECIMAL(10,2)),
  ('PRD-002', 'Gate valve 80mm', 'Valves', 58.50::DECIMAL(10,2)),
  ('PRD-003', 'Ball valve 25mm', 'Valves', 17.25::DECIMAL(10,2)),
  ('PRD-004', 'Check valve 40mm', 'Valves', 29.80::DECIMAL(10,2)),
  ('PRD-005', 'Booster pump 1kW', 'Pumps', 212.00::DECIMAL(10,2)),
  ('PRD-006', 'Booster pump 2kW', 'Pumps', 318.40::DECIMAL(10,2)),
  ('PRD-007', 'Dosing pump', 'Pumps', 145.90::DECIMAL(10,2)),
  ('PRD-008', 'Flange kit 50mm', 'Fittings', 6.30::DECIMAL(10,2)),
  ('PRD-009', 'Flange kit 80mm', 'Fittings', 8.95::DECIMAL(10,2)),
  ('PRD-010', 'Union coupling', 'Fittings', 3.40::DECIMAL(10,2))
) AS t(product_code, product_name, family, unit_cost);

-- Suppliers come from two purchasing systems. SUP-03 is in both, renamed in the newer one.
CREATE TABLE src_suppliers AS SELECT * FROM (VALUES
  ('SUP-01', 'Alder Castings', 'UK', TIMESTAMP '2026-01-05 00:00:00'),
  ('SUP-02', 'Birchwood Seals', 'DE', TIMESTAMP '2026-01-05 00:00:00'),
  ('SUP-03', 'Cedar Alloy', 'UK', TIMESTAMP '2025-11-20 00:00:00'),
  ('SUP-04', 'Dunlin Polymers', 'NL', TIMESTAMP '2026-01-05 00:00:00'),
  ('SUP-05', 'Elm Fasteners', 'PL', TIMESTAMP '2026-01-05 00:00:00'),
  ('SUP-03', 'Cedar Alloys Ltd', 'UK', TIMESTAMP '2026-02-02 00:00:00')
) AS t(supplier_code, supplier_name, country, updated_at);

-- Which supplier can supply which product: many suppliers per product, many products per supplier.
-- The approved-supplier list was typed by hand, so codes come with stray case and spaces, and one pair twice.
CREATE TABLE src_product_suppliers AS SELECT * FROM (VALUES
  ('PRD-001', 'SUP-01'), ('PRD-001', 'SUP-03'),
  ('PRD-002', 'SUP-01'), ('PRD-002', 'sup-03 '),
  ('PRD-003', 'SUP-03'),
  ('PRD-004', 'SUP-03'), ('PRD-004', ' SUP-02'),
  ('PRD-005', 'SUP-02'), ('PRD-005', 'SUP-04'),
  ('PRD-006', 'SUP-04'), ('PRD-006', 'SUP-02'),
  ('PRD-007', 'SUP-04'),
  ('PRD-008', 'SUP-05'), ('PRD-008', 'SUP-01'),
  ('PRD-009', 'sup-05'),
  ('PRD-010', 'SUP-05'), ('PRD-010', 'SUP-05 ')
) AS t(product_code, supplier_code);

-- Production runs: one per plant per day for two products in turn, 1 January to 31 March 2026.
-- Plant codes from the Midvale line terminals arrive in lower case on some days, and three runs were
-- extracted twice.
CREATE TABLE src_production_runs AS
WITH runs AS (
  SELECT d.i AS day_no, p.n AS plant_no, s.k AS slot
  FROM range(90) AS d(i)
  JOIN range(3) AS p(n) ON true
  JOIN range(2) AS s(k) ON true
)
SELECT
  100000 + day_no * 6 + plant_no * 2 + slot AS run_id,
  CASE WHEN plant_no = 1 AND day_no % 9 = 4 THEN ' mid' ELSE ['NOR', 'MID', 'STH'][plant_no + 1] END AS plant_code,
  'PRD-' || lpad(CAST(1 + (day_no * 3 + plant_no * 4 + slot * 5) % 10 AS VARCHAR), 3, '0') AS product_code,
  DATE '2026-01-01' + CAST(day_no AS INTEGER) AS run_date,
  CAST(40 + (day_no * 7 + plant_no * 11 + slot * 13) % 61 AS INTEGER) AS units_good,
  CAST((day_no + plant_no * 2 + slot) % 5 + CASE WHEN plant_no = 2 THEN 2 ELSE 0 END AS INTEGER) AS units_scrap,
  CAST(180 + (day_no * 5 + slot * 17) % 120 AS INTEGER) AS machine_minutes
FROM runs;
INSERT INTO src_production_runs SELECT * FROM src_production_runs WHERE run_id IN (100013, 100241, 100478);

-- Quality inspections: one per run, and a second look at every eleventh run.
CREATE TABLE src_quality_inspections AS
SELECT 500000 + row_number() OVER (ORDER BY run_id, pass_no) AS inspection_id, run_id, inspected_units, defects
FROM (
  SELECT DISTINCT run_id, 1 AS pass_no,
         CAST(10 + run_id % 11 AS INTEGER) AS inspected_units,
         CAST((run_id * 7) % 4 AS INTEGER) AS defects
  FROM src_production_runs
  UNION ALL
  SELECT DISTINCT run_id, 2, CAST(8 + run_id % 5 AS INTEGER), CAST((run_id * 3) % 3 AS INTEGER)
  FROM src_production_runs WHERE run_id % 11 = 0
);

-- Inventory on hand, counted every Friday for every plant and product: a snapshot, not a movement.
CREATE TABLE src_inventory_snapshots AS
SELECT DATE '2026-01-02' + CAST(w.i * 7 AS INTEGER) AS snapshot_date,
       ['NOR', 'MID', 'STH'][p.n + 1] AS plant_code,
       'PRD-' || lpad(CAST(q.k + 1 AS VARCHAR), 3, '0') AS product_code,
       CAST(120 + (w.i * 37 + p.n * 53 + q.k * 29) % 260 AS INTEGER) AS on_hand_units
FROM range(13) AS w(i)
JOIN range(3) AS p(n) ON true
JOIN range(10) AS q(k) ON true;

-- Shipments to customers. Four are for PRD-099, a part the product master doesn't have yet;
-- some are still in transit (no delivered_date).
CREATE TABLE src_shipments AS
SELECT 700000 + i AS shipment_id,
       ['NOR', 'MID', 'STH'][(i % 3) + 1] AS plant_code,
       CASE WHEN i IN (17, 101, 222, 287) THEN 'PRD-099'
            ELSE 'PRD-' || lpad(CAST(1 + (i * 7) % 10 AS VARCHAR), 3, '0') END AS product_code,
       DATE '2026-01-01' + CAST((i * 13) % 88 AS INTEGER) AS ship_date,
       DATE '2026-01-01' + CAST((i * 13) % 88 + 2 + (i // 3) % 4 AS INTEGER) AS promised_date,
       CASE WHEN i % 23 = 5 THEN NULL
            ELSE DATE '2026-01-01' + CAST((i * 13) % 88 + 1 + (i * 7 + i // 5) % 6 AS INTEGER) END AS delivered_date,
       CAST(5 + (i * 11) % 46 AS INTEGER) AS units
FROM range(300) AS r(i);

-- Goods received from suppliers, with the date each delivery was due. Codes are as typed at the dock.
CREATE TABLE src_supplier_receipts AS
SELECT 900000 + i AS receipt_id,
       CASE WHEN i % 10 = 3 THEN lower(['SUP-01', 'SUP-02', 'SUP-03', 'SUP-04', 'SUP-05'][(i % 5) + 1]) || ' '
            ELSE ['SUP-01', 'SUP-02', 'SUP-03', 'SUP-04', 'SUP-05'][(i % 5) + 1] END AS supplier_code,
       'PRD-' || lpad(CAST(1 + (i * 3) % 10 AS VARCHAR), 3, '0') AS product_code,
       DATE '2026-01-03' + CAST((i * 17) % 85 AS INTEGER) AS due_date,
       DATE '2026-01-03' + CAST((i * 17) % 85 + (i * 5 + i // 7) % 8 - 4 AS INTEGER) AS received_date,
       CAST(50 + (i * 19) % 151 AS INTEGER) AS units
FROM range(120) AS r(i);
