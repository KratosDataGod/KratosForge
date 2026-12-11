-- Create dim_date for fiscal year 2026 (1 July 2025 to 30 June 2026), one row per day, with:
--   date_key (INTEGER yyyymmdd), date, year, month, month_name, fiscal_year, fiscal_month (July = 1), is_weekend


SELECT fiscal_year, fiscal_month, month_name, count(*) AS days, sum(CAST(is_weekend AS INTEGER)) AS weekend_days,
       min(date_key) AS first_key
FROM dim_date GROUP BY ALL ORDER BY fiscal_year, fiscal_month;
