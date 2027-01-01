        CREATE TABLE invoice_totals AS
        SELECT invoice_id, CAST(sum(CAST(amount AS INTEGER)) AS DECIMAL(12,2)) AS total FROM invoice_lines GROUP BY invoice_id;
        SELECT t.invoice_id, t.total, t.total = i.header_total AS matches
FROM invoice_totals AS t JOIN invoices AS i ON i.invoice_id = t.invoice_id ORDER BY t.invoice_id;
