CREATE TABLE account_balance (account_id INTEGER, snapshot_date DATE, balance DECIMAL(12,2));
INSERT INTO account_balance VALUES
    (1, DATE '2026-01-30', 100.00), (1, DATE '2026-01-31', 120.00), (1, DATE '2026-02-27', 90.00),
    (2, DATE '2026-01-31', 50.00), (2, DATE '2026-02-15', 70.00), (2, DATE '2026-02-28', 60.00);
