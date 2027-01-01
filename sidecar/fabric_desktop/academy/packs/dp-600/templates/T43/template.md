# T43 Measure test plan

Objective 3.1.4. Native local: a test plan you fill in while you run the T43 DAX queries in Power BI Desktop.

Model: ________ Tested by: ________ Date: ________ Model version or commit: ________

## Tests

Write the expected value before you run the test. Work it out from the source rows, not from the measure.

| Measure | Scenario | Filter | Expected | Actual | Pass |
| --- | --- | --- | --- | --- | --- |
| Sales Amount | Model total | None | 680.00 | | |
| Margin % | Model total | None | 37.5% | | |
| Order Count | Model total | None | 3 | | |
| Margin % | No sales | 'Date'[Year] = 2026 | blank | | |
| Sales Amount | One product | 'Product'[Product] = "Trail Shoe" | 240.00 | | |
| Sales Amount | Sum of parts | SUMX over 'Product'[Product] | 680.00 | | |
| Order Count | Sum of parts (non-additive) | SUMX over 'Product'[Product] | 4 | | |
| | | | | | |
| | | | | | |
| | | | | | |

## Failures to follow up

| Test | What went wrong | Fix | Retested on |
| --- | --- | --- | --- |
| | | | |

## Sign-off

- [ ] Every test passes, or each failure has a fix and an owner.
- [ ] Expected values were computed from the source, not copied from the measure.
- [ ] The .dax test files are saved with the project.
