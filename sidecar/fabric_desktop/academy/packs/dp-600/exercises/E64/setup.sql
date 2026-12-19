CREATE TABLE stg_payments (id INTEGER, paid_on VARCHAR, amount VARCHAR);
INSERT INTO stg_payments VALUES
    (1, '2026-03-01', '10.50'), (2, '2026-03-02', 'abc'), (3, '2026-02-30', '5.00'),
    (4, '2026-03-04', '1,200.00'), (5, '2026-03-05', '7'), (6, NULL, '3.00');
