# T42 Git repository structure for PBIP

Objectives 1.2.1 (version control for a workspace) and 1.2.2 (Power BI Desktop projects). Native local: a folder layout and a guide. Nothing connects to Fabric or a Git host.

## Layout

When Power BI Desktop saves a project (File > Save as > Power BI Project), it writes one folder per item and a .pbip file that points at the report folder:

```
repo/
├── Sales.Report/
│   └── definition.pbir
├── Sales.SemanticModel/
│   ├── definition.pbism
│   └── definition/          (TMDL files)
├── docs/
│   ├── model.md             (T37)
│   ├── security.md          (T38)
│   └── lineage.md           (T44)
├── .gitignore
└── Sales.pbip
```

`skeleton/` holds the .gitignore to copy into a new repository. Power BI Desktop writes the item folders itself the first time you save as a project, so don't create them by hand.

## Git settings

- `.gitignore` holds Power BI Desktop's default content, which keeps the local data cache and local settings out of Git:
  `**/.pbi/localSettings.json` and `**/.pbi/cache.abf`. Desktop writes this file only if none exists in the save folder or the parent repository, so keep these two lines if you write your own.
- Line endings: Power BI Desktop uses CRLF. Learn suggests turning on Git's autocrlf handling so diffs stay clean.

## Rules of thumb

- Keep the repository root short. Project paths are limited to 260 characters on Windows by default, and long table names add up.
- Don't save a PBIP straight into OneDrive or SharePoint, because a locally synced folder can cause failed saves.
- Save edited files as UTF-8 without BOM.
- report.json, mobileState.json, semanticModelDiagramLayout.json and diagramLayout.json have no documented schema, so don't edit them outside Desktop.
- Several reports can share one folder. Each opens from its own definition.pbir, so one .pbip per report isn't needed.
- When a Fabric workspace syncs with Git there's no .pbip file, so open definition.pbir instead.
- Sensitivity labels aren't supported with Power BI projects.

## Sources

- [Power BI Desktop projects](https://learn.microsoft.com/en-us/power-bi/developer/projects/projects-overview)
- [Introduction to Git integration](https://learn.microsoft.com/en-us/fabric/cicd/git-integration/intro-to-git-integration)
