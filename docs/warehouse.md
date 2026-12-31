# Warehouses (Preview)

KratosForge is building a full development experience for Fabric warehouses, then Snowflake: query, explore, template, save, build and deploy. This page covers what ships today and grows with each stage. The program's plan and order are in the [warehouse proposal](#the-plan).

## The Warehouse page

In **Workspaces**, open a workspace and click a **Warehouse** or **SQL analytics endpoint** by its name (a **Warehouse** in the OneLake catalog too). The Warehouse page opens: the SQL editor, the compatibility check and the managed results you know from lakehouse queries, with the warehouse as the target. **Open in Fabric** on the same row opens Fabric's own editor instead. To have a name open Fabric's editor, choose **Fabric portal** under **Open warehouses in** (Settings › Advanced › SQL queries); then the row has **SQL query** for this page, as before. With preview features hidden, a name opens Fabric.

From **Workspaces > Fabric portal**, **Open in KratosForge** opens the warehouse or SQL analytics endpoint Fabric is showing on this page.

- **It runs in Fabric and uses capacity.** Unlike a lakehouse query, which runs on this PC, a warehouse query runs on the warehouse. The first run on each warehouse after the app starts asks you to confirm.
- **It reads until you allow changes.** Until **Allow changes** is ticked, one statement that reads is sent; DDL, DML, `EXEC`, variables and anything that reaches outside the warehouse (`OPENROWSET`) are refused before Fabric is asked anything. With it ticked, a script may change the warehouse after it shows what it changes and you confirm: see [Changing the warehouse](#changing-the-warehouse).
- **It runs as you.** The app signs in to Azure SQL (`https://database.windows.net`) with your account, the first time you run a warehouse query, and Fabric's permissions on the warehouse apply as they do in Fabric. See [permissions](permissions.md).
- **Same run controls.** Stop, the time limit in Settings › Advanced › SQL queries, results a page at a time, Copy and Export to CSV, Parquet, Excel or JSON. The `sql_execution` audit line names the workspace and warehouse, never the SQL.
- **No risk check, by design.** The [risk check](finops/risk-check.md) looks at workloads (notebooks, pipelines, Data mesh runs) before a run. A warehouse query isn't a workload: a change shows what it changes before it runs, and the confirm, Stop and the time limit bound what it can use. Query insights on the History tab show what queries cost in time; capacity cost comes later, in Optimize.
- **Check before you run.** The editor checks T-SQL against Fabric Warehouse (or the SQL analytics endpoint) as you type, from Microsoft's [T-SQL surface area](https://learn.microsoft.com/en-us/fabric/data-warehouse/tsql-surface-area) page. See [SQL compatibility](sql-compatibility.md).

## Changing the warehouse

Tick **Allow changes** at the top of the Warehouse page to let **Run** change that warehouse: DDL, DML and `EXEC`. It's ticked per warehouse and only until the app closes, so each page starts by reading.

1. **Run** first asks the engine what the script does. Nothing is sent to Fabric for this. A script that only reads runs as before.
2. A script that changes the warehouse shows a confirm: the workspace, the warehouse, its environment, and each statement that changes something, such as *Statement 1: UPDATE dbo.DimCustomer changes the warehouse*.
3. In **Prod**, or in a workspace whose environment isn't known, you type the warehouse's name before **Run in Prod** (**Run the change** when the environment isn't known) is enabled. The engine checks that name against Fabric's, so a change never reaches a warehouse you didn't name. Dev and Test need only the confirm.

   Here a workspace's environment comes only from your metadata project (**Data mesh > Environments and promote**), never from its name: a workspace that isn't Dev, Test or Prod there is treated like Prod, even one named `Sales Test`, so it asks for the name and deploys only what's in Git.
4. The script runs in one transaction, in batches split at `GO` lines. If a statement fails, or you press **Stop**, nothing is kept. **Messages** and the **History** tab show how many rows changed and that it was committed, and the explorer lists the objects again.

A script you wrote as one transaction, `BEGIN TRAN` on its first line and `COMMIT` on its last, runs the same way: those two lines are what the run does anyway. If a batch fails, the error says which one, and nothing is kept. `SET XACT_ABORT ON` or `OFF` in the script doesn't change that. A divide by zero stops the batch at that statement in a warehouse (live run of 2026-12-07), and the run ends with that error, so nothing is kept.

Some things are never run, even when changes are allowed: any other `BEGIN TRAN`, `COMMIT` or `ROLLBACK` (the run is the transaction), dynamic SQL, `EXECUTE AS`, permissions (`GRANT`, `REVOKE`, `DENY`, roles and users, which are managed in Fabric), `USE` and other databases, `COPY INTO` and `BULK INSERT` (loads files and isn't run from the SQL page; see [Loading data with T-SQL](sql-compatibility.md#loading-data-with-t-sql)) and database DDL. A script with one of these says which statement and why, and nothing is sent. A procedure's body is checked when you create it here, but a procedure already in the warehouse runs as it was written. The full list is in [SQL execution](sql-execution.md#changes-on-a-warehouse-wh-10).

### When a run is cut off

A run the network or the warehouse ends part way says so by name, says what was kept, and says what to do next. A partial result or a partial change is never shown as a success:

| What happened | The error says | Next step it gives |
| --- | --- | --- |
| The connection dropped | *The connection to the warehouse dropped during batch 2 of 3 (UPDATE ...), so the whole change was rolled back and nothing was kept.* | Check this PC's network (and VPN), then run it again |
| Your sign-in expired during a long run | *Your sign-in to Fabric expired ...* | Sign in again, then run it again |
| The capacity is busy (throttling, errors such as 40501) | *The warehouse stopped the run ... because its capacity is busy (error 40501) ...* | Wait a few minutes; if it keeps happening, ask your Fabric capacity admin |
| The warehouse cancelled the run | *The warehouse cancelled the run ...* | Run it again; if it's cancelled again, check the warehouse's activity in Fabric |
| The time limit was reached | *Stopped after the time limit (10 minutes, Settings › SQL). The change was rolled back, so nothing was kept.* | Narrow the query or raise the limit |
| You pressed **Stop** | *Stopped. The change was rolled back, so nothing was kept.* | |

A read that is cut off keeps no rows, even ones it had already received. A change is one transaction, so it keeps nothing unless the commit went through. The one case that can't be known is a connection lost while the commit was on its way, or **Stop** pressed then: the error says the change *may or may not have been kept*, so check the tables it changes before running it again. The batch that was running is kept with the run: hover the run in **History** (*Failed at batch 2*), and the audit log records it with the kind of failure.

**Settings › Advanced › SQL queries › Warehouse changes** turns changes off for this PC, which leaves **Allow changes** greyed out; your organization can turn them off for everyone. The audit log records who changed which warehouse and how many rows, never the SQL or the data.

## Edit rows in the result grid (Preview)

With **Allow changes** checked, **Edit rows** in the results toolbar lets you change, add and delete rows of the table a query read, in the grid, as SSMS's Edit rows does. It works when the query reads one table of a Data warehouse and every column of the result is a column of that table: no joins, grouping, `DISTINCT`, subqueries or expressions, so each column you edit is the table's own column, whatever alias the query gave it. When it can't be used, the button says why: a SQL analytics endpoint is read-only, and a lakehouse table, or a Databricks or Snowflake warehouse, isn't changed from the SQL page.

1. The first time on a table, you say which columns pick out one row (**Key columns…** changes them later). Warehouse keys are `NOT ENFORCED`, so the app doesn't rely on them: they're kept for the table on this PC only.
2. Edit a cell with **Enter**, **F2** or a double click. **Enter** keeps it, **Esc** undoes it, **Ctrl+0** sets `NULL`. **Delete row** (or the **Delete** key) marks a row for deletion, and **Add row** adds one at the end. Key columns can't be edited. Up to 200 changed rows go in one save.
3. **Review changes** shows each change in words and the T-SQL that runs, written by the engine from the query and the values the warehouse returned, never from the text in the grid: values are typed literals and names are bracketed. Each `UPDATE` matches its row by the key columns and the old values of the columns it changes, and each `DELETE` by the key and every column the result read; a `NULL` matches with `IS NULL`. Float and binary values, and times read without every digit, can't be matched exactly, so they're left out of the match and the review says so. **Open in a new tab** puts the script in a tab instead.
4. **Save changes** goes through the same confirm as any change (above), with the warehouse's name typed in Prod. It runs in one transaction, and each statement must change exactly one row: if a row changed after your query read it, or the key matched none or several, the whole save is rolled back and nothing is kept. Your edits stay in the grid, and **Run again** reads the rows as they are now.

After a save the grid shows your values, not a fresh read: run the query again to see the table as it is now and to edit more. The save is kept in **History** like any change. Engine calls: `sql_grid_edit_check` and `sql_grid_edit` ([SQL execution](sql-execution.md)).

## The project in Git

A warehouse's schema can live in Git the way Fabric's own Git integration keeps it: a SQL database project in a `<warehouse>.Warehouse` folder, with `.platform`, `<warehouse>.sqlproj` and one `.sql` file per object. The **Project** tab beside **History** works with that folder in any repository you opened in Source control.

```
WH_Gold.Warehouse/
    .platform
    WH_Gold.sqlproj
    dbo/Tables/DimCustomer.sql
    dbo/Views/vw_SalesBySegment.sql
    dbo/StoredProcedures/usp_RefreshSegments.sql
    dbo/Functions/fn_FiscalYear.sql
    Security/staging.sql
```

- **Finding it.** The tab looks for a folder named after the warehouse, or whose `.platform` names it, up to four folders deep in each repository. With several, a list picks one. The header shows the folder, the repository and the branch, and each file new or changed since the last commit is marked **A** or **M**.
- **Import from the warehouse** scripts every table, view, procedure, function and schema from the warehouse's catalog (catalog queries in Fabric, so it uses a little capacity and asks first, as the explorer does) and shows what it would do: new files, files that differ from the warehouse, and files already the same. New files are written. A file that differs is kept unless you tick **Replace**. No file is ever removed, so an object that's only in the project stays. Schemas Fabric makes and keeps itself in every warehouse (`queryinsights`, `_rsc`) are left out of Import, Compare and Deploy; a file for one from an earlier import is listed as not read. With no project yet, Import makes `<warehouse>.Warehouse` in the repository you pick, with its `.platform` and `.sqlproj`.
- **Each object goes to the file that already defines it**, found by the file's first `CREATE`, so a project laid out another way (for example `Stored Procedures` with a space) is read and written the same way. New files go where the project already keeps that kind of object, or else in the layout above. Two objects whose names differ only in letter case, such as `dbo.Sales` and `dbo.sales`, are two objects in the warehouse but would share one file on Windows, so the second isn't written and Import says why: rename one of them.
- **A table is scripted from its columns**: names, T-SQL types, and NULL or NOT NULL. Views, procedures and functions come from `sys.sql_modules` as written.
- **Open a file** to edit it in its own tab, with the same checks and completion as a query. **Save file** (or Ctrl+S) writes it back. A file changed since you opened it, for example by a Git pull or VS Code, isn't overwritten.
- **New object** writes a short starting script for a table, view, procedure, function or schema where the layout puts it, and opens it.
- **Nothing is committed and nothing runs.** Files change on this PC. Review and commit them in Source control, and Fabric's Git integration reads them when the workspace syncs. To apply them to the warehouse, see [Deploy](#deploy-the-project-to-the-warehouse).
- A SQL analytics endpoint has no Project tab: it isn't kept in Git, its lakehouse is.

### Compare the project with the warehouse

**Compare with WH_Gold** on the Project tab reads the warehouse's catalog (catalog queries in Fabric, as Import does) and opens a **Compare** tab beside your queries. Nothing changes on either side.

- Each object is **Changed**, **Only in project**, **Only in warehouse** or **Same**, with a count for each; pick one to see only those. Changed objects come first.
- Two scripts are the **same** when they read the same as T-SQL: comments, `GO` lines, semicolons, spacing, the letter case of keywords, and brackets around plain names don't count. Names keep their case, including a column named like a type such as `Date`, since a warehouse's default `Latin1_General_100_BIN2_UTF8` collation makes `dbo.Sales` and `dbo.sales` two tables. Strings are compared as written, and a `GO` line inside a string or comment stays part of it.
- Pick an object to see the warehouse's script beside the project's file, line by line. For a table, the columns that differ are listed above it, such as *column Segment: varchar(20) NULL in the warehouse, varchar(40) NULL in the project*. A table in the project with constraints the warehouse's catalog script doesn't carry shows as *the table's options differ*.
- **Open file** opens the project's file in a tab. **Take the warehouse's version** writes the warehouse's script into the project (asking first when it replaces the object's file, and never writing over a file that holds another script); commit it in Source control.
- A file that doesn't create an object, or defines one already defined in another file, is listed as not compared.
- **Compare again** reads the catalog again. Closing the Compare tab forgets the comparison.

### Deploy the project to the warehouse

**Deploy to WH_Gold...** on the Compare tab makes the warehouse match the project, after a preview. It reads the catalog again, so the plan is from the warehouse as it is now.

- **The changes, in the order they run**: new schemas, then tables, functions, views and procedures, then drops. Each says what it does and whether its file is committed. Pick one to see the exact T-SQL that runs.
- **What a deploy can do**:
  - an object only in the project is created from its file;
  - a changed view, procedure or function is applied with `CREATE OR ALTER`;
  - a table that only gains NULL columns at its end gets `ALTER TABLE ... ADD`, and its rows keep their data;
  - an object only in the warehouse can be dropped, but a drop is **never ticked for you**.
- **What it won't do**: change a column's type or nullability, remove a column, or add one that's NOT NULL or not last. Those would rebuild the table, so the deploy says so and doesn't offer them: write that change as a script and run it yourself.
- **A file runs only its own object.** A change is offered only when its file is one batch that defines that object and nothing else: a table's file only `CREATE TABLE` with its columns, a schema's only `CREATE SCHEMA`. A file with another batch after `GO` (a `DROP` or `TRUNCATE`, say), another statement (also after a `;` in a view), or `CREATE TABLE ... AS SELECT` isn't offered, and says why. Keep one object per file, as Import writes them.
- **Each change is checked first** by the same engine check as any warehouse change (see [Changing the warehouse](#changing-the-warehouse)). A change it would refuse, such as a procedure that commits, isn't offered, and says why.
- **Test and Prod deploy only what's in Git**: every change's file tracked by Git and the same as the last commit (a file Git ignores counts as not committed), and the branch pushed. The engine holds back any other change when it plans the deploy, so the page can't offer it. The engine works out the environment itself from the open metadata project (the strictest one that names the warehouse's workspace, Keys workspaces included), so a workspace counts as Dev only when the project maps it to Dev; a workspace no environment names, or no metadata project at all, deploys like Prod. Dev deploys the files as they are on this PC, and says which aren't committed. In Prod, or a workspace with no environment, you type the warehouse's name.
- **Each change runs only against what the preview showed.** In the change's own transaction, before it runs, the engine reads that object again from the catalog: absent, or there with the same definition (a view, procedure or function) or the same column names (a table; a column whose type changed but kept its name still counts as the same). If someone changed, dropped or created it since the preview, nothing is sent and the deploy stops there: "WH_Gold's dbo.v_sales changed since the preview, so nothing was sent. Compare again." The check is best-effort against a change someone else commits at the same moment. These catalog reads run in Fabric with the change, so they use a little capacity.
- **Each change runs on its own**, as a confirmed warehouse change in its own transaction, in order. The deploy stops at the first that fails and lists what went in, what failed and why, and what didn't run. Each change is recorded in the audit log like any warehouse change: who, which warehouse and how many rows, never the SQL.
- Afterwards the explorer and the comparison are read again.
- **Warehouse changes** in Settings › Advanced › SQL queries turns deploys off too.

## Explorer

The left side lists the warehouse's schemas, and in each its **Tables**, **Views**, **Stored procedures** and **Functions**, read from the warehouse's own catalog views (`sys.objects`, `sys.columns`, `sys.types`). Listing runs two catalog queries in Fabric, so it uses a little capacity: it starts by itself once you have confirmed a run on that warehouse this session, otherwise **List objects** asks first.

- Click a table or view to run `SELECT TOP (100) *` on it (in the current tab when it's empty, else a new one).
- Open a table or view to see its columns with their T-SQL types, such as `decimal(18,2)` or `nvarchar(100)`. Click a column, procedure or function to type its quoted name in the editor.
- **Script as** (an object's **⋯** button, or right-click): **Select top 100 rows**, **Script as CREATE**, **Script as ALTER** (views, procedures and functions) and **Script as DROP**. The script opens in a new tab, headed *Opened, not run*: running it is up to you, and a script that changes the warehouse needs **Allow changes** and a confirm ([Changing the warehouse](#changing-the-warehouse)). Objects in Fabric's own schemas (`queryinsights`, `_rsc`, `sys`) have no ALTER or DROP. A table's CREATE is built from the columns already listed, so it asks Fabric nothing. A view, procedure or function's definition is read from `sys.sql_modules` (one catalog query in Fabric), and ALTER turns its leading `CREATE` or `CREATE OR ALTER` into `ALTER`. A table's CREATE carries column names, types and NULL or NOT NULL only, not constraints.
- **Compare data** (Preview), under the tree, or **Compare with…** on a table or view's **⋯** menu, compares the rows of two tables, views or queries. Each runs in Fabric as a read after a confirm, and the rows are compared on this PC ([Compare data](sql-execution.md#compare-data-preview)).
- **Filter objects** narrows the tree by name or schema. **Refresh** lists them again.
- **With the keyboard:** Tab reaches the tree, the up and down arrows move, right opens a row (or goes into it), left closes it (or goes to its parent), Home and End jump to the first and last row, and Enter does what a click does. Shift+F10 or the menu key opens **Script as** on an object.
- The editor completes table, view and column names from the same list, without asking Fabric again.

### Table detail (Preview)

**Table detail** on a table's **⋯** menu shows its columns, and three ways to look after it:

- **Profile** counts, for each column, how many values are empty (NULL), how many distinct values there are (Fabric's estimate, `APPROX_COUNT_DISTINCT`) and the smallest and largest value. It's one query that reads, over every row, in Fabric, so it uses capacity; up to 50 columns are profiled. Binary and `(max)` columns show only how many are empty.
- **See it as it was** opens a query tab that reads the table at a past time you pick, in your time zone, sent to Fabric as UTC with `OPTION (FOR TIMESTAMP AS OF '...')`. Fabric keeps past versions for its retention period. It reads only: a query with that hint is checked like any read.
- **Clone** writes `CREATE TABLE ... AS CLONE OF ...` (optionally `AT` a past time) into a new tab. A clone shares the table's files, so it takes seconds and no extra storage until either table changes. The script runs only through **Allow changes**, after the usual preview and confirm, and in Prod after you type the warehouse's name.

A SQL analytics endpoint is found through its lakehouse, which Fabric gives the same name in the same workspace. If the lakehouse isn't in the list, the row has no **SQL query** button; use **Open in Fabric**.

## SQL from a template

**SQL from a template**, under the arrow beside **New SQL query** on the Warehouse page, opens a gallery of T-SQL for Fabric Warehouse, in the groups Fabric's own *New SQL query from template* uses plus accelerators:

| Group | Templates |
| --- | --- |
| Tables | Create a table, Table from a query (CTAS), Add a column, Primary key (not enforced) |
| Load data | Load files with COPY INTO, Append from a lakehouse table, Truncate and reload |
| Views and functions | Create or alter a view, Inline table-valued function |
| Stored procedures | Stored procedure with parameters |
| Time travel and clone | Query a table as it was, Clone a table |
| Security | Grant read on a schema, Column-level security, Row-level security, Dynamic data masking |
| Statistics | Create and update statistics |
| Accelerators | SCD type 2 merge procedure, Incremental load with a watermark, Dimension with surrogate keys, Data quality checks |

Pick a template, fill in its fields (schema, table, columns and the like) and watch the script change beside them. **Open in a new tab** puts the script in a new query tab. Opening a template runs nothing.

- **Fields are checked for what they hold.** A name can't contain `]` or a line break and is written inside `[ ]`; a column list becomes `[a], [b]`; text is written inside quotes with `'` doubled; numbers, types (`varchar(50)`, `decimal(18,2)`) and dates (`yyyy-mm-ddThh:mm:ss`) must look like one. Until every field is fine, **Open in a new tab** stays off, so a half-filled script never reaches the editor.
- **Search** finds a template by its title, description or group.
- **On a SQL analytics endpoint**, which only reads, the gallery offers only the templates that work there: views, functions, procedures, security and data quality checks.
- **A template that changes the warehouse runs only through Allow changes.** Most templates create or change objects or data. Run refuses them until you tick **Allow changes**, then shows what the script changes and asks you to confirm (typing the warehouse's name in Prod). See [Changing the warehouse](#changing-the-warehouse).
- Every template is checked against the Fabric Warehouse rules of the [compatibility check](sql-compatibility.md) by the app's tests. Two say *Review* (Truncate and reload, Dynamic data masking) and two *Not verified* (time travel's `OPTION (FOR TIMESTAMP AS OF ...)` and `CREATE SECURITY POLICY`, which the checker can't read).
- A lakehouse's SQL page has a gallery of its own, with Spark SQL and DuckDB templates only. It never offers these T-SQL templates. See [SQL from a template on a lakehouse](sql-execution.md#sql-from-a-template-on-a-lakehouse).

### Your own templates

**New template** in the gallery writes a template of your own: a title, an optional group and description, the SQL with fields marked as `<name, kind, default>` (for example `[<table_name, sysname, FactSales>]`; the kinds are `sysname`, `columns`, `string`, `int`, `datatype` and `datetime`), and whether to offer it on SQL analytics endpoints too. It starts from the current tab's SQL. As you type, the page lists the fields it found, says which kind it doesn't know, and runs the compatibility check on the template filled with its defaults. **Make a copy** on any built-in template starts one of yours from it.

Your templates show in the gallery beside the built-in ones, in their group (or **My templates**), with the same fields, checks and preview. **Edit**, **Export** and **Delete** (which asks first) are on each of them.

Each template is a `.sql` file you can read and edit anywhere: a few header lines, a blank line, then the SQL. The blank line ends the header, so comments at the top of your SQL stay part of it.

<!-- example: illustrative -->
```sql
-- template: Top rows
-- group: Team checks
-- description: The first rows of a table
-- endpoint: yes

SELECT TOP (<n, int, 10>) * FROM [<schema_name, sysname, dbo>].[<table_name, sysname, FactSales>];
```

- **Save to My templates** keeps it on this PC, in the `sql-templates` folder of the app's data folder.
- **Save to a Git repository** you opened in Source control writes it to that repository's `sql-templates` folder. Commit and push it in Source control, and everyone who opens the repository gets it in their gallery. The app writes the file only; it doesn't commit.
- **Export** writes a copy to your Downloads folder (never replacing a file), to send to someone. **Import** adds a `.sql` file you pick to My templates. A file without header lines is imported with its file name as the title.
- A file the gallery can't use (too large, not UTF-8 text, or a field with an unknown kind) is still listed, with why, so you can fix it.

## Saved and shared queries

**Save query** on the Warehouse page keeps the current tab as a `.sql` file. Give it a name, an optional description, and where to keep it:

- **My queries**, on this PC: the `sql-queries` folder in the app's data folder.
- **A Git repository** you opened in Source control: its `sql-queries` folder. Commit and push it in Source control, and everyone who opens the repository sees it. The app writes the file only; it doesn't commit.

The explorer's **Queries** tab lists them, My queries first, then each repository's shared ones, with a filter. Click one to open it in a new tab (or in the tab that already holds it). A query saved from another warehouse says which; it opens here all the same. A tab opened from a file remembers it, so **Save query** writes back to that file without asking (keeping the warehouse it was saved from), and **Save as new** keeps a copy under another name. **×** on a query deletes its file after asking; tabs that hold it keep their SQL. Saving or deleting runs nothing in Fabric.

A saved query is plain T-SQL with a few header lines, so any `.sql` file put in one of those folders shows up too, named after its file. A blank line ends the header:

<!-- example: illustrative -->
```sql
-- query: Revenue by region
-- warehouse: WH_Gold
-- description: Monthly review

SELECT Region, SUM(Amount) AS Revenue FROM dbo.FactSales GROUP BY Region;
```

If the file changed after you opened it (a Git pull, or another editor), **Save query** leaves it alone and says so: open it again to see the change, or use **Save as new** to keep yours. The same rules as your own templates keep these files in their place: a folder or file that is a link to somewhere else is skipped, and each place lists up to 200 queries by name, saying so when there are more.

A query saved on a lakehouse's SQL page (see [Saved queries on a lakehouse](sql-execution.md#saved-queries-on-a-lakehouse)) has `-- lakehouse:` and `-- lakehouse_id:` lines in place of `-- warehouse:`. The Warehouse page doesn't list it, and the SQL best practices check leaves it out, since it isn't T-SQL.

## History and query insights

The explorer's **History** tab has two parts.

**This PC's runs** lists every query you ran on this warehouse from the app, newest first: its first line of SQL (skipping comments), when it ran, how it ended (Succeeded, Failed, Stopped, Timed out), how long it took and how many rows it returned. Hover a failed run to see why: the first line of its error, with quoted text and numbers taken out, since an error can echo values from your data, and the batch that failed when it was a script of several. Click one to open its SQL in a new tab; it doesn't run again until you press **Run**. **Filter by text or table** narrows the list. The SQL is kept in the app's storage on this PC only (up to 200 runs per warehouse, 20,000 characters of SQL each, and about 1 MB across all warehouses: past that, or when the app's storage is full, the oldest runs go first, so open tabs always keep their room), never in the engine's logs or the audit trail. **Clear history** removes them after asking; saved queries and open tabs stay. A lakehouse's SQL page has the same list as its **Query history** tab, without query insights (see [Query history on a lakehouse](sql-execution.md#query-history-on-a-lakehouse)).

**Query insights from Fabric** reads Fabric's own record of everyone's queries on the warehouse, from its [queryinsights views](https://learn.microsoft.com/en-us/fabric/data-warehouse/query-insights):

| Button | What it runs |
| --- | --- |
| **Long running** | `SELECT TOP (50) * FROM queryinsights.long_running_queries ORDER BY median_total_elapsed_time_ms DESC` |
| **Frequently run** | `SELECT TOP (50) * FROM queryinsights.frequently_run_queries ORDER BY number_of_runs DESC` |
| **Recent requests** | `SELECT TOP (100) * FROM queryinsights.exec_requests_history ORDER BY start_time DESC` |

Each opens in a new tab and runs there, so it asks first like any other run and **uses capacity**. The result is an ordinary result: page through it, chart it, export it. Fabric keeps 30 days of history and fills these views a few minutes after a query ends. What you see depends on your permissions on the warehouse.

## Monitoring (Preview)

**Monitoring** in the page's toolbar opens a tab for Fabric's [workspace monitoring](https://learn.microsoft.com/fabric/data-warehouse/warehouse-workspace-monitoring) of this warehouse (or SQL analytics endpoint). Once a workspace admin turns monitoring on (Workspace settings > Monitoring), Fabric records every completed, user-initiated query in the `WarehouseExecutions` table of a read-only KQL database in the workspace, and keeps 30 days.

How the views' alert level and lists compare with Microsoft's guidance is in [Health thresholds](health-thresholds.md#warehouse-monitoring).

The tab finds that database among the workspace's KQL databases (one small KQL query each, names ending in `_Database` first) and shows, for a window from the last hour to the last 30 days:

| View | What it shows |
| --- | --- |
| Tiles | Queries, P50 and P95 time, failure rate and CPU time (for comparison, not billing) |
| **Slowest queries** | The 50 longest, with status, result code, who ran it and its operation id. **Query insights** on a row opens a query tab that reads that request from `queryinsights.exec_requests_history`, with its SQL text (it can take 15 minutes to show there) |
| **Activity** | Queries, average time and CPU per hour |
| **Duration percentiles** | P50 and P95 time per day |
| **Failures** | Failed queries by result code, with the failure rate |
| **Who runs what** | Queries, failures, CPU and P95 time per person |
| **Failure alert check** | A row only when the last 15 minutes had at least 10 queries and 20% or more failed |

Each view is a fixed KQL query with the warehouse's id in it; nothing you type reaches it, and Kusto is asked for a read-only run. The token goes only to an address of the form `https://<name>.kusto.fabric.microsoft.com`, read from Fabric for the database; any other character in it, such as `\`, `%`, `@` or a port, and nothing is sent. It reads as you, with a token for Kusto, and needs at least the Contributor role in the workspace (or the database shared with you). It uses capacity at Eventhouse rates. When the database is busy (throttled), answers with a server error, or the connection drops, the view is asked for again, up to three tries, waiting as long as Kusto asks; after that it says to try again in a minute. A refusal (no access) isn't tried again.

**Build views** puts the same views in Fabric, where everyone in the workspace can open them, pin them to a Real-Time Dashboard or set an alert from them: a KQL queryset named `<warehouse>_monitoring` in the warehouse's workspace, with one tab per view on the monitoring database. The monitoring database is read-only, so the views can't be functions inside it. The confirm lists the workspace's warehouses and endpoints, ticks those without views, and says what it creates; nothing is created before you confirm. **Update views** rewrites only the app's own tabs (the same tab ids every time), so tabs you added to the queryset stay.

**Build them for new warehouses in this workspace without asking again** (off until you tick it on the confirm) is how the views come automatically: from then on, when the page opens a warehouse in that workspace and its queryset is missing, the app builds it and says so. **Settings > Advanced > Monitoring views without asking** lists those workspaces, and **Remove** makes the app ask again there (the `wh_monitoring_auto` setting). IT can turn building off for everyone with `wh_monitoring_views: false` in the policy file, and the tab still reads monitoring.

A queryset counts as the app's only when its description is the one the app writes. If someone already has a queryset with the same name, the build leaves it alone and says so: rename or delete it, then build again.

**Who runs what** is people data: it lists each person's sign-in name with how many queries they ran, how many failed and their CPU time, as Fabric records them for anyone who can read the monitoring database. The queryset's tab of the same name shows the same to everyone in the workspace who can open it.

Monitoring sent to another workspace's Eventhouse isn't found yet: the tab looks only in the warehouse's own workspace. Not yet checked on a tenant: whether Microsoft's sign-in app gets a Kusto token (see [Permissions](permissions.md)), and the claim in `Identity` that names a person (the views try `upn`, then `unique_name`, then the object id).

### Running now

**Running now**, first among the tab's views, shows what runs on this warehouse at this moment. It works with or without workspace monitoring, because it reads the warehouse itself: [`sys.dm_exec_requests` joined to `sys.dm_exec_sessions`](https://learn.microsoft.com/fabric/data-warehouse/monitor-using-dmv), as you, on a short connection of its own (one login try of 15 seconds, and 30 seconds at most for each statement), every 15 seconds while the view is open (**Pause updates** stops that). It also lists a session that holds an open transaction with nothing running, the usual cause of [blocking](https://learn.microsoft.com/fabric/data-warehouse/troubleshoot-query-blocking). A blocked row says which session it waits on, and the blocking row says how many wait on it.

Fabric shows a workspace Admin everyone's requests, and anyone else only their own. The view says which one you see.

**Stop** (Admins only, as Fabric allows only them to run `KILL`) ends the whole session and rolls back the work it hasn't committed. The confirm names the person, how long the session ran, and the queries waiting on it. Before `KILL` runs, the app reads the session again on a connection of its own, never the editor's. If the session has ended, nothing is stopped. If it now belongs to someone else, it isn't stopped. In a workspace marked Prod on this PC, you type the warehouse's name to confirm. While warehouse changes are turned off (Settings > SQL, or your organization's `sql_warehouse_writes` policy), the list still shows but has no **Stop**, and the engine refuses a stop before it connects. Every stop is written to this PC's audit log first, and if that line can't be written, nothing is stopped. This app's own query shows **Cancel in editor**, which opens the Query tab, because `KILL` can't stop the session that runs it.

The view shows each request's `command` as Fabric gives it. Whether that's the full statement text on a Fabric warehouse isn't checked on a tenant yet.

## Open in SSMS

**Open in SSMS** in the page's toolbar starts SQL Server Management Studio on this warehouse (or SQL analytics endpoint), signed in as you with Microsoft Entra. The app reads the warehouse's SQL connection from Fabric (the same check every query uses: the server must end in `.datawarehouse.fabric.microsoft.com`) and starts SSMS with:

`ssms.exe [query.sql] -S <server> -d <database> -A ActiveDirectoryInteractive [-U <you>] -nosplash`

KratosForge passes SSMS no password or token: SSMS signs in on its own, and may ask you to pick your account. `-U` is your sign-in name, when the app knows it, so SSMS's sign-in box starts with it. Every value is checked before it goes on the command line, and none may start with `-`, so a warehouse name can't become another SSMS switch. Nothing in Fabric changes and no capacity is used until you run something in SSMS.

The arrow beside it has more:

| Item | What it does |
| --- | --- |
| **Open in SSMS with this query** | Writes the editor's text to a `.sql` file in the app's data folder (`ssms\`) and opens it in SSMS's query window. Files there older than a day are removed the next time. |
| **Copy server name** | Copies the warehouse's server name (its SQL connection string), to connect from any tool by hand |
| **Open in VS Code (MSSQL extension)** | Opens VS Code's [MSSQL extension](https://learn.microsoft.com/sql/tools/visual-studio-code-extensions/mssql/mssql-extension-visual-studio-code) connected to the warehouse with Microsoft Entra MFA (a `vscode://ms-mssql.mssql/connect` link) |

The app looks for SSMS 22, then SSMS 21, where they install by default (`C:\Program Files\Microsoft SQL Server Management Studio 22\Release\Common7\IDE\SSMS.exe`). When neither is there, **SSMS isn't on this PC** shows the server name to copy, with **Get SSMS** and **Choose SSMS's folder…**: pick the folder that holds `SSMS.exe` and the app remembers it on this PC. The app starts only an `SSMS.exe` whose signature Windows trusts and names Microsoft Corporation, so a file that is merely named `ssms.exe` is never started. The page never names the program: the shell finds SSMS itself each time. SSMS 20 and before don't take `-A`, so choose SSMS 21 or later.

## Estimated plan

**Estimated plan** in the editor's toolbar shows how Fabric would run the query, without running it. It works on a warehouse or SQL analytics endpoint, for one statement that reads (the same check as a run that reads); a change has no plan here.

- **Fabric works it out, the query doesn't run.** The engine turns on `SET SHOWPLAN_XML ON`, sends the query, and gets Fabric's showplan back instead of rows. It uses a little capacity, and the first one on each warehouse after the app starts asks first, like a run.
- **The Plan view** draws the plan as a tree of operators (scans, joins, aggregates), each with the objects it reads, Fabric's estimated rows, and its share of the statement's estimated cost. The heaviest operator is highlighted, and an operator Fabric flagged with a warning says so.
- **Copy XML** copies the showplan as Fabric sent it, to open in SSMS or another plan viewer.
- Rows and cost are Fabric's estimates, not measurements. The audit line is the usual `sql_execution` one, with `plan`; never the SQL.

## Results, Messages and Chart

Above the result, three views on every SQL page (lakehouse, local project and warehouse), and on a lakehouse page two more, Plan and Profile. Messages, Chart, Plan and Profile are Preview: on a lakehouse or local project page they carry the Preview tag and go when Settings hides preview features; on the Warehouse page the whole page is already Preview.

- **Results**: the rows a page at a time, with Copy and Export, as before.
- **Messages**: what the last run did: its target, when it was queued, started and ended, its state, rows and columns, why it was refused or failed, and its time limit. Never the SQL.
- **Plan** (lakehouse page, Preview): **Show the plan** asks DuckDB on this PC how it would run the query, or the selection, without running it: each step (read table, filter, join, group by, sort) with the table, filter or keys it works on and its estimated rows. Hover a step for all its details. The tables are opened to work it out, so reading OneLake uses a little capacity. One query that only reads.
- **Profile** (lakehouse page, Preview): **Profile the query** runs it again under DuckDB's profiler and shows each step's rows, time and share of the time, the slowest step marked, with the total time, rows read and peak memory: the same view as a notebook result's Query profile. It reads the tables again, which uses capacity. One query that only reads.
- **Chart**: a quick bar, stacked bar, line, area, pie, scatter or histogram of the result, with X axis, values, aggregate (sum, average, count, max, min) and series. It reads the rows already on this PC from the run's snapshot, up to the first 50,000, so nothing runs again and no capacity is used. It draws the first 60 X axis values (the note says how many more there are) and up to 7 series (the rest as Other).

With Preview features shown, **Run** on a script of several statements gives each statement its own result tab, here as on the other SQL pages. See [Several statements in one run](sql-execution.md#several-statements-in-one-run-preview). **Ctrl+Shift+Enter** runs only the statement at the cursor, with one result.

The page stays tagged Preview until the app's own sign-in has run a query on a tenant: the [tenant run](#tested-on-a-tenant) used another sign-in. Settings can hide preview features.

How a run works underneath (states, limits, what is refused): [Running SQL queries](sql-execution.md#queries-on-a-warehouse-preview).

## Tested on a tenant

On 2026-10-27 the warehouse checks were run against a real Fabric tenant, with main at `21d318fc`. They used the throwaway workspace `kf_tenant_test` on a Trial capacity and about 20 short warehouse queries. The engine ran from its own process, with the page's confirm logic ported to Python, so the app's window wasn't used. 25 of the 26 checks passed:

- **Changes (WH-10):** a change was refused while **Allow changes** was off, then previewed, confirmed and committed once it was on. A failed statement and **Stop** each kept nothing. `GRANT`, `BEGIN TRAN` and an `EXEC` the rules don't allow were refused before anything was sent. The audit log had one entry per run, none with SQL.
- **Project (WH-11 to WH-13):** importing the warehouse to files, comparing them with the warehouse and deploying all worked.

The run found two bugs, both fixed since:

- **WH-10.7 failed** ([#807](https://github.com/KratosDataGod/KratosForge/issues/807)). A workspace that belonged to no environment but had "test" in its name was taken for Test, so the page never asked for the warehouse name. Since [#808](https://github.com/KratosDataGod/KratosForge/pull/808), the environment comes only from the metadata project, and a workspace that isn't mapped counts as Prod ([Changing the warehouse](#changing-the-warehouse)).
- **Import picked up Fabric's own schemas** `queryinsights` and `_rsc`. Since [#809](https://github.com/KratosDataGod/KratosForge/pull/809), Import, Compare and Deploy leave out `queryinsights`, `_rsc`, `sys` and `information_schema`.

Still not checked on a tenant:

- **The app's own Azure SQL sign-in.** The app had no saved Azure SQL sign-in to use without asking, so the run used the Azure CLI's sign-in instead, and Fabric accepted that token. Microsoft's Fabric CLI sign-in app was later refused that token (AADSTS65002, live runs on 2026-10-30 and 2026-12-07), so with the default sign-in the app now gets it from the Azure CLI's sign-in app, for the same account ([permissions](permissions.md)). Not yet tried through the app on a live tenant.
- **The Monitoring tab** (WH-19): see [Monitoring](#monitoring-preview).

## The plan

| Stage | What it adds | State |
| --- | --- | --- |
| WH-01 | The Warehouse page and its warehouse target | Done |
| WH-02 | Object explorer: schemas, tables, views, procedures, functions, columns for completion | Done |
| WH-03 | Script as SELECT, CREATE, ALTER, DROP | Done |
| WH-04, WH-05 | SQL from a template, with fill-in parameters | Done |
| WH-04b | Your own templates, on this PC or shared through Git | Done |
| WH-06 | Saved and shared queries, on this PC or through Git | Done |
| WH-07 | Query history and Fabric query insights | Done |
| WH-10 | Changes to a warehouse (DDL, DML, EXEC) after a preview and confirm, in every environment; Prod asks you to type the warehouse's name | This release |
| WH-08 | Messages and a quick chart (several result sets come with scripts) | Done |
| WH-11 | The warehouse as files in Fabric's Git layout: Import, edit, New object | Done |
| WH-12 | Compare the project with the warehouse, object by object | Done |
| WH-13 | Deploy the project to the warehouse after a preview: create, CREATE OR ALTER, add NULL columns, drops never ticked; Test and Prod from Git only | This release |
| WH-09 | Estimated plan: Fabric's showplan as a tree of operators with rows and cost, without running the query | This release |
| WH-16 | Table detail: profile, a query at a past time, a clone script | Preview |
| WH-19 | Monitoring: Fabric's workspace monitoring for the warehouse, and its monitoring views built in Fabric as a KQL queryset | Preview |

Phase 3 (WH-09 to WH-13) is complete. Phase 4 (load and manage data) is proposed: load data (WH-15), table detail (WH-16), copies on this PC (WH-17, WH-14) and restore points (WH-18). Later stages (loading and managing data, Snowflake) follow the same pattern: a mockup first, then one change per feature.
