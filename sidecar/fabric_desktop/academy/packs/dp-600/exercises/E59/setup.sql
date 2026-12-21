CREATE TABLE east_sales (order_no VARCHAR, sold_on DATE, total DECIMAL(10,2));
INSERT INTO east_sales VALUES ('E-1', DATE '2026-03-02', 25.00), ('E-2', DATE '2026-03-15', 40.50);

CREATE TABLE west_sales (id INTEGER, date_text VARCHAR, amount_cents INTEGER);
INSERT INTO west_sales VALUES (7, '03/04/2026', 1999), (8, '03/15/2026', 500);
