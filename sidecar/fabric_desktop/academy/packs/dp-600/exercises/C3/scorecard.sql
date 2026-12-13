-- C3 Kestrel Valve Works: your star schema and the scorecard. This file is yours to keep.
-- Build these tables from the src_ extracts (never change them), then end with the scorecard query.
--   dim_plant                plant_key, plant_code, plant_name, region
--   dim_product              product_key, product_code, product_name, family   (with a -1 Unknown member)
--   dim_supplier             supplier_key, supplier_code, supplier_name, country   (one row per supplier)
--   dim_date                 date_key (yyyymmdd), date, year, month, year_month   (2026-01-01 to 2026-04-30)
--   bridge_product_supplier  product_key, supplier_key
--   fact_production          run_id, date_key, plant_key, product_key, units_good, units_scrap, machine_minutes
--   fact_quality             inspection_id, date_key, plant_key, product_key, inspected_units, defects
--   fact_inventory           date_key, plant_key, product_key, on_hand_units
--   fact_shipment            shipment_id, ship_date_key, promised_date_key, delivered_date_key, plant_key,
--                            product_key, units
--   fact_receipt             receipt_id, due_date_key, received_date_key, supplier_key, product_key, units
--
-- Below is the plant team's current scorecard query. It reads the extracts directly, one correlated
-- subquery per number, and finance doesn't trust its totals. Replace it with one that reads your star.

SELECT p.plant_name,
       (SELECT sum(r.units_good) FROM src_production_runs r WHERE r.plant_code = p.plant_code) AS units_good,
       (SELECT sum(i.on_hand_units) FROM src_inventory_snapshots i
         WHERE i.plant_code = p.plant_code AND month(i.snapshot_date) = 3) AS closing_inventory_mar,
       (SELECT count(*) FROM src_shipments s
         WHERE s.plant_code = p.plant_code AND s.delivered_date <= s.promised_date) AS shipped_on_time
FROM src_plants p;
