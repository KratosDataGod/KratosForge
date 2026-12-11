# E21: which items does dropping lh.sales.discount affect?
# Write out/impact.json: {"impacted": [...], "safe": [...]}, both sorted alphabetically.
# impacted: items that read the column, and everything downstream of them. safe: every other item except lh.sales.
import json
import os

lineage = json.load(open('lineage.json'))
