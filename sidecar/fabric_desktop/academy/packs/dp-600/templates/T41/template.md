# T41 Model best-practice assessment

Objectives 3.2.1 (performance improvements in queries and report visuals) and 3.2.2 (DAX performance). Native local: an assessment form. In KratosForge, the model best-practice rules can read a PBIP model folder on this PC and fill in the findings section. Nothing runs against Fabric.

Model: ________ Assessed by: ________ Date: ________

## 1. Model shape

| Check | Finding | Severity (high / medium / low) | Fix |
| --- | --- | --- | --- |
| Every table is a dimension, fact or bridge (no mixed tables) | | | |
| Each fact table loads at one consistent grain | | | |
| Snowflaked dimensions that could be one table (one table allows a single hierarchy) | | | |
| Many-to-many dimension links use a bridging table | | | |
| Both-directions relationships, each with a reason | | | |
| Columns used only for relationships are hidden | | | |

## 2. Size and cardinality

| Check | Finding | Severity | Fix |
| --- | --- | --- | --- |
| High-cardinality columns nobody filters or groups by | | | |
| Date-time columns that only need the date | | | |
| Unused columns and tables | | | |

## 3. Measures and DAX

| Check | Finding | Severity | Fix |
| --- | --- | --- | --- |
| Repeated sub-expressions that a variable would evaluate once | | | |
| Explicit measures for columns that shouldn't be summed (rates, prices) | | | |
| Measures without a format string or description | | | |

## 4. Report visuals (from Performance Analyzer)

Record the slowest visuals. Performance Analyzer splits each visual's time into DAX query, visual display and other; on a Direct Lake model, a Direct query duration means that query fell back to DirectQuery.

| Page | Visual | DAX query (ms) | Visual display (ms) | Other (ms) | Direct query (ms) | Action |
| --- | --- | --- | --- | --- | --- | --- |
| | | | | | | |

## 5. Summary

| Severity | Count | Top items |
| --- | --- | --- |
| High | | |
| Medium | | |
| Low | | |

## Sources

- [Understand star schema and the importance for Power BI](https://learn.microsoft.com/en-us/power-bi/guidance/star-schema)
- [Use variables to improve your DAX formulas](https://learn.microsoft.com/en-us/dax/best-practices/dax-variables)
- [Use Performance Analyzer to examine report element performance](https://learn.microsoft.com/en-us/power-bi/create-reports/performance-analyzer)
- [Analyze query processing for Direct Lake semantic models](https://learn.microsoft.com/en-us/fabric/fundamentals/direct-lake-analyze-query-processing)
