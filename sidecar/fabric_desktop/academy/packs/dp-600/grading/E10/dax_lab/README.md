# E10: files for the Power BI Desktop lab (dax_lab, WR-890)

Not used yet: today E10 is a knowledge-only quiz (`../quiz.json`). These are the files dax_lab will grade
once it is built (docs/academy/dp-600/dax-bridge-design.md).

- `model/` is the lab's Power BI project: `Lab.pbip`, a TMDL semantic model whose tables are seeded
  `DATATABLE` calculated tables (no data source, no refresh) and a minimal PBIR report (Power BI Desktop
  rejects a hand-written `report.json`). dax_lab copies it, with `starter.dax`, into the learner's workspace.
- `starter.dax` is where the learner starts. `solution.dax` is the reference answer and must match
  `expected.json`. Each `wrong-*.dax` is a planted wrong answer that must not match.
- `expected.json` holds the result columns and rows. They were worked out by hand from the seeded rows,
  not recorded from Power BI Desktop: dax_lab's first run must confirm them against the engine (and that
  the project opens cleanly in Desktop) before the lab goes live. Numbers compare within `tolerance`.

This lab runs each case with the role and effective user named in `expected.json`. Running a query as a role and user over ADOMD to Desktop's engine isn't in the WR-890 design yet: dax_lab needs it before this lab can go live.
