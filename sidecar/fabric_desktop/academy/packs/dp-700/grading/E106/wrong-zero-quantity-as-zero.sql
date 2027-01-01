SELECT r.return_id, r.order_ref, o.region, TRY_CAST(r.returned_on AS DATE) AS returned_on, COALESCE(r.refund / NULLIF(r.qty, 0), 0) AS refund_per_unit
FROM sales.returns_raw AS r
JOIN sales.orders AS o ON o.order_ref = r.order_ref
;
