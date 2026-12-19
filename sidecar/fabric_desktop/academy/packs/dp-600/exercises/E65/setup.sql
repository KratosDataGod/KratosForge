CREATE TABLE invoice_lines (invoice_id INTEGER, amount DOUBLE);
INSERT INTO invoice_lines SELECT 1, 0.1 FROM range(10);
INSERT INTO invoice_lines VALUES (2, 0.7), (2, 0.1), (2, 0.2), (3, 19.99), (3, 5.02);

CREATE TABLE invoices (invoice_id INTEGER, header_total DECIMAL(12,2));
INSERT INTO invoices VALUES (1, 1.00), (2, 1.00), (3, 25.01);
