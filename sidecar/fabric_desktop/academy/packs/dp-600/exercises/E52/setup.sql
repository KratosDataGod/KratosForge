CREATE TABLE opening (product_id INTEGER, on_hand INTEGER);   -- at the end of 30 April
INSERT INTO opening VALUES (1, 10), (2, 0);

CREATE TABLE movements (movement_date DATE, product_id INTEGER, qty_change INTEGER);
INSERT INTO movements VALUES
    (DATE '2026-05-01', 1, -3), (DATE '2026-05-03', 1, 5), (DATE '2026-05-02', 2, 4), (DATE '2026-05-02', 2, -1),
    (DATE '2026-05-05', 1, -2);
