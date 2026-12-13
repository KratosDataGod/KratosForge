# C5 Larkspur Sales: rescue the model. This script is yours to keep.
# It loads the model's tables into DuckDB from data.sql, so you can diagnose with SQL. Write your repairs to:
#   out/model.json            the repaired model description (start from model.json)
#   out/dim_customer.parquet  CustomerID, CustomerName, Region: one row per customer
#   out/fact_sales.parquet    the Sales table as the repaired model loads it
#   out/diagnosis.json        what Performance analyzer and the measures told you
#   out/measure_results.json  what the repaired measures return, computed with SQL
#   out/findings.md           your write-up
# The lesson lists what each must hold.
import json
from pathlib import Path

import duckdb

con = duckdb.connect()
con.execute(Path("data.sql").read_text(encoding="utf-8"))
out = Path("out")
out.mkdir(exist_ok=True)

model = json.loads(Path("model.json").read_text(encoding="utf-8"))

# A first look: sales by the customer's region, the way the model relates them today.
print(con.sql("""
    SELECT c.Region, sum(s.SalesAmount) AS sales
    FROM Sales s JOIN Customer c ON c.CustomerID = s.CustomerID
    GROUP BY c.Region ORDER BY c.Region
"""))
print(con.sql("SELECT sum(SalesAmount) AS total_sales FROM Sales"))

(out / "model.json").write_text(json.dumps(model, indent=2), encoding="utf-8")
