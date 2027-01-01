    -- E106: the returns report stopped running. Fix it so it runs and keeps every return:
    -- return_id, order_ref, region, returned_on (a date, empty when the text isn't one), refund_per_unit (empty when qty is 0).

SELECT order_ref, region, CAST(returned_on AS DATE) AS returned_on, refund / qty AS refund_per_unit
FROM sales.returns_raw AS r
JOIN sales.orders AS o ON o.order_ref = r.order_ref;
