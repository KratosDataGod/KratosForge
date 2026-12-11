    -- Create invoice_totals(invoice_id, total DECIMAL) with exact totals of invoice_lines.


    SELECT t.invoice_id, t.total, t.total = i.header_total AS matches
FROM invoice_totals AS t JOIN invoices AS i ON i.invoice_id = t.invoice_id ORDER BY t.invoice_id;
