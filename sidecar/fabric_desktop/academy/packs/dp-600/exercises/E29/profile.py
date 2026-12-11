# E29: read the three sources and profile them. Write out/profile.json:
# {"customers": {"rows", "columns", "missing_email", "distinct_ids"},
#  "orders": {"rows", "columns", "without_customer", "amount"},
#  "stores": {"rows", "columns"}}
# without_customer counts orders whose customer_id is empty or not in customers.csv.
import json
import os
import polars as pl
