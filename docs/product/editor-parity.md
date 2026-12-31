# Notebook and SQL editor parity

Chris asked on 2026-11-13 for the notebook and SQL editor to have the same functionality as the major
notebooks and SQL editors: a feature parity matrix against the top ten, a roadmap, and an execution
plan ordered by capability and usefulness, reaching 95% as soon as possible and the last 5% soon after.

This page is that plan. It was read against main `e9e8e3e8b` (2026-11-13), and rows move as their PRs merge (last update 2026-11-28 at main `be5ef815c`, after an audit of every Have row against the code).

## How to read it

- **Comparison set.** Notebooks: JupyterLab 4, VS Code notebooks (Jupyter extension), Fabric
  notebooks, Databricks notebooks, Hex. SQL editors: SSMS 21/22, Azure Data Studio and its successor
  the VS Code MSSQL extension (Azure Data Studio was retired in February 2026), DataGrip, DBeaver,
  Snowflake Snowsight.
- **Other products' columns** come from each product's public documentation and common use as of
  November 2026. They were not re-read or re-tested for this page, and products change fast (Azure Data
  Studio was retired this year), so a dated correction to any cell is welcome. **Y** has it, **P** has part of it (or only
  through a common extension), **N** doesn't.
- **KratosForge** cells were checked in this repository's code at the commit above, with the file
  that shows it. **Have** = on main, **Partial** = some of it (the note says what is missing),
  **Gap** = missing. Preview features count as Have; they stay tagged Preview until tested.
- **Counted rows.** A capability is in the parity count when at least two of the five products in its
  group have it (Y or P). Rows that can't run on a PC (real-time co-editing, item sharing, R and Scala
  kernels) and the in-editor AI assistant (by policy KratosForge is AI-ready, not AI-dependent: AI tools
  reach it through the local API in [docs/ai](../ai/README.md)) are listed but not counted.
- **Score** = (Have + half of Partial) / counted rows.
- Earlier, deeper comparisons against Fabric and Databricks alone are in the notebook parity files
  (2026-10-20 program, about 96% of the rows that can run locally done) and the Azure SQL query editor
  check (2026-11-04). This page widens the set to ten products and adds the SQL editor.

## Where we stand

| Group | Counted rows | Have | Partial | Gap | Score |
| --- | --- | --- | --- | --- | --- |
| Notebook | 54 | 54 | 0 | 0 | 100% |
| SQL editor | 45 | 42 | 2 | 1 | 96% |
| **Both** | **99** | **96** | **2** | **1** | **98%** |

On 2026-11-28 every row marked Have was checked against the code on main. Ten didn't hold as written
and moved back: N09, N12, N19, N22 and N45 to Partial; S10, S36 and S37 to Partial (on the warehouse
and SQL endpoint pages, not the lakehouse page); and S41 to Gap. Before the audit this table read 98%.
Since then N12 (#3432), N45 (#3433), N22 (#3462), N09 (#3463) and N19 (#3511) are back to Have, and S37 and
S10 and S36 are Have again now that the lakehouse SQL page has saved queries, query history and templates too. S35 is
Have now that a Fabric warehouse's rows can be edited in the result grid (WR-1371).

Every notebook row is Have again. The SQL editor's editing is strong (dialects, schema-aware suggestions, hover and
signature help, Format SQL and a compatibility check that none of the others have), and its results
grid now sorts, filters, resizes, opens and copies over every row, with several statements and
result sets per run. Compare data (S34) now compares the rows of two tables or queries on this PC, on the lakehouse and
warehouse SQL pages, in Preview. Its open rows are running
queries (S41, needs a mockup), and two rows that need Chris's decision: open transactions across runs
(S18) and the rest of other engines (S42: Databricks SQL and Snowflake now run
there, reads only, in Preview; SQL Server and Postgres remain).

## Notebook matrix

Products: JL = JupyterLab, VSC = VS Code, Fab = Fabric, Dbx = Databricks.

| # | Capability | JL | VSC | Fab | Dbx | Hex | KratosForge | Where / what's missing |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| N01 | Code and Markdown cells; add, delete, move, drag to reorder | Y | Y | Y | Y | Y | Have | `notebook.js`; drag to reorder is `moveCellTo` in `nbcells.js` |
| N02 | Command-mode keys (A, B, DD, M, Y, Z, C, X, V, Shift+arrows) | Y | Y | Y | Y | P | Have | `notebook.js`, `nbselect.js` |
| N03 | Select several cells and run, delete, move or freeze them | Y | Y | Y | Y | P | Have | `nbselect.js` |
| N04 | Split and merge cells | Y | Y | Y | Y | N | Have | split in `notebook.js`, merge `nbselect.js:33` |
| N05 | Undo a cell delete | Y | Y | Y | Y | Y | Have | `notebook.js` |
| N06 | Find and replace across the notebook (case, word, regex) | Y | Y | Y | Y | P | Have | `nbfind.js` |
| N07 | Completion from the live kernel | Y | Y | Y | Y | Y | Have | `kernel_complete` (`sidecar/fabric_desktop/service.py`) |
| N08 | Hover docs and signature help | P | Y | Y | Y | P | Have | `nbintel.js`, `kernel_inspect` |
| N09 | Inline syntax and lint underlines | P | Y | Y | Y | N | Have | `nbintel.js` underlines a cell's Python syntax error in red, and names no cell defines and the Best practices findings in amber as you type (`nblint.py`, #3463) |
| N10 | Go to definition, find references, rename across cells | P | Y | N | P | N | Have | F12, Shift+F12 and F2 across Python cells, read with Python's parser (#2615) |
| N11 | Format a cell or the notebook | P | Y | Y | Y | N | Have | #470; the Format code button has its own thread |
| N12 | Multi-cursor, bracket matching, folding, comment toggle | Y | Y | Y | Y | Y | Have | bracket matching, folding and comment toggle in `notebook.js`; more than one cursor with Ctrl+D, Ctrl+click and Alt+drag (#3432) |
| N13 | Outline from headings; collapse a heading's section | Y | Y | Y | Y | Y | Have | outline in `notebook.js`; collapse a section is `toggleSection` in `nbcells.js` |
| N14 | Cell tags and titles | Y | Y | P | Y | Y | Have | `editTitle` and `addTag` in `nbcells.js` |
| N15 | Code snippets | P | Y | Y | N | Y | Have | `SNIPPETS` in `notebook.js` |
| N16 | Drag a table into a cell; Load data menu | N | P | Y | Y | Y | Have | `nbdrag.js` |
| N17 | Editor display settings: word wrap, font size | Y | Y | P | Y | P | Have | Settings > Editor: word wrap and font size for notebooks and SQL (`editorprefs.js`, #2791) |
| N18 | Vim key bindings | Y | Y | N | N | N | Have | Settings > Editor > Key bindings, Vim (Preview, #2791) |
| N19 | Rebind keyboard shortcuts | Y | Y | N | N | N | Have | Settings > Editor > Change keys (#2791) rebinds the editor commands and, since #3511, the notebook's command-mode keys (A, B, D D, M ...) |
| N20 | Markdown: numbered and nested lists, tables, code blocks, quotes, H4 to H6, clickable links | Y | Y | Y | Y | Y | Have | markdown-it: CommonMark, GitHub tables, nested lists, code, quotes, links opened in the browser (#2589) |
| N21 | LaTeX math in Markdown | Y | Y | Y | Y | Y | Have | KaTeX drawn as MathML, nothing fetched (#2589) |
| N22 | Images in Markdown, including pasted attachments | Y | Y | Y | Y | Y | Have | attachments already in an .ipynb and inline data images show and are kept on save (#2589); a PNG, JPEG, GIF or WebP pasted or dropped into a Markdown cell is saved as a Jupyter attachment (#3462); remote images are not fetched |
| N23 | Rich-text Markdown editing (toolbar, live preview) | N | P | Y | N | Y | Have | Formatting toolbar and Edit, Split or Preview view while editing a Markdown cell (`nbmarkdown.js`, Preview, #3329) |
| N24 | Run cell, all, above, below; restart and run all; interrupt | Y | Y | Y | Y | Y | Have | `notebook.js`, `nbnext.js` |
| N25 | Run the selected text or current line | P | Y | Y | Y | N | Have | `nbselect.js` |
| N26 | Execution count and time per cell | Y | Y | Y | Y | Y | Have | `notebook.js` execution count and run time on each cell |
| N27 | A session per notebook; several notebooks running | Y | Y | Y | Y | Y | Have | Preview, `kernel_sessions` |
| N28 | Kernel status, restart, list of sessions | Y | Y | Y | Y | Y | Have | `notebook.js` status and restart; the session list is `sessions.js` (Preview) |
| N29 | Variable explorer | P | Y | Y | Y | P | Have | `nbvars.js` |
| N30 | DataFrame viewer: paging, sort, search, profile | P | Y | Y | Y | Y | Have | #381, #382 (`frame_page`, `frame_profile`) |
| N31 | Debugger: breakpoints, step, inspect | Y | Y | N | Y | N | Have | Preview, `debugging.js` |
| N32 | Cell dependencies and stale outputs | N | N | N | N | Y | Have | Preview; beyond parity, not counted |
| N33 | Reactive run of dependent cells | N | N | N | N | Y | Gap | one product; not counted |
| N34 | SQL cells, result usable as a DataFrame | P | P | Y | Y | Y | Have | `%%sql`, `_sqldf` |
| N35 | Parameter cells and input widgets | P | P | Y | Y | Y | Have | `nbinputs.js` |
| N36 | Magics: `%run`, `%pip`, `%%sh`, `%timeit`, `%%capture` | Y | Y | Y | Y | P | Have | [Notebook magics](../notebook-magics.md) |
| N37 | Environment per notebook; install packages | Y | Y | Y | Y | Y | Have | Preview, `nbenv.js` |
| N38 | Progress for long operations | P | P | Y | Y | P | Have | runtime progress line |
| N39 | R and Scala kernels | Y | Y | Y | Y | P | Not counted | no JVM or R ships with the engine |
| N40 | Scratch console beside the notebook | Y | Y | N | N | N | Have | Notebook > View > Scratch, in the notebook's session (`nbconsole.js`, Preview, #2803) |
| N41 | Rich tables, no-code charts, several charts per result | P | P | Y | Y | Y | Have | #391, #546 |
| N42 | matplotlib, Plotly, Altair, Bokeh | Y | Y | Y | Y | Y | Have | `chart_output.py`, `vendor/vega` |
| N43 | ipywidgets | Y | Y | Y | Y | N | Have | `ipywidgets.js` |
| N44 | No-code data cleaning | N | Y | Y | P | N | Have | `wrangler.js` |
| N45 | Collapse, scroll and clear outputs; hide code | Y | Y | Y | Y | Y | Have | collapse, clear and hide code in `notebook.js`; the cell's ... > Scroll output keeps outputs to a fixed height, saved as `metadata.scrolled` (#3433) |
| N46 | Download a result as CSV, Excel or Parquet | N | P | Y | Y | Y | Have | `frame_download` |
| N47 | Find inside outputs | Y | Y | N | N | N | Have | Find searches cell outputs too (#2581) |
| N48 | Publish a notebook as a read-only report or app | P | N | N | Y | Y | Have | Notebook > Share > Open as report, outputs only in its own window (`nbreport.js`, Preview, #2797) |
| N49 | Presentation (slide) mode | P | N | N | Y | Y | Have | Notebook > View > Present, slides from # and ## headings or marked cells, outputs only (`nbpresent.js`, Preview) |
| N50 | Autosave, versions, diff, restore | P | P | Y | Y | Y | Have | `notebook-versions.js` |
| N51 | Export as .ipynb, .py, HTML | Y | Y | Y | Y | P | Have | `notebook-formats.js` |
| N52 | Export as PDF | Y | Y | N | P | Y | Have | Export as PDF through print to PDF (#2584) |
| N53 | Git with a notebook-aware diff | P | Y | Y | Y | Y | Have | `git.js:589` Notebook view |
| N54 | Comments on cells | N | N | Y | Y | Y | Have | `notebook-comments.js` |
| N55 | Notebook files, folders and search | Y | Y | Y | Y | Y | Have | `notebook-files.js` |
| N56 | Schedules and run history | N | N | Y | Y | Y | Have | Preview, `schedules.js`, `runs.js` |
| N57 | Real-time co-editing | P | P | Y | Y | Y | Not counted | can't run on one PC; teams share through Git |
| N58 | Item sharing and permissions | N | N | Y | Y | Y | Not counted | set in Fabric after Publish |
| N59 | In-editor AI assistant | P | Y | Y | Y | Y | Not counted | AI-ready by policy: AI tools use the local API |
| N60 | Dark mode and themes | Y | Y | Y | Y | Y | Have | Settings > Appearance > Color mode, Preview and opt-in, light stays the default; IT can set it (#2585) |

## SQL editor matrix

Products: SSMS, ADS = Azure Data Studio / VS Code MSSQL, DG = DataGrip, DBv = DBeaver, Snow = Snowsight.

| # | Capability | SSMS | ADS | DG | DBv | Snow | KratosForge | Where / what's missing |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| S01 | Query tabs kept between launches | Y | Y | Y | Y | Y | Have | `app/ui/query.js` |
| S02 | Highlighting for each SQL dialect | Y | Y | Y | Y | Y | Have | `sqleditor.js` |
| S03 | Schema-aware suggestions (tables, columns, aliases) | Y | Y | Y | Y | Y | Have | `sqleditor.js` |
| S04 | Format SQL | N | Y | Y | Y | Y | Have | `sql_format` |
| S05 | Find and replace, multi-cursor, folding, comment toggle | Y | Y | Y | Y | Y | Have | `sqleditor.js` |
| S06 | Live error and compatibility underlines | P | Y | Y | Y | P | Have | `sqlcompat`, ahead of the others |
| S07 | Hover a table, column or function for its details | P | Y | Y | Y | Y | Have | hover cards for tables, columns and functions in Spark SQL, T-SQL and DuckDB (#2598) |
| S08 | Go to (peek) definition of a table, view or procedure | Y | Y | Y | Y | N | Have | F12 opens a table, view, procedure or function in the Explorer (#2610, #2915); Alt+F12 peeks at its definition and opens it as a script (#2915) |
| S09 | Rename an alias everywhere | N | N | Y | N | N | Not counted | one product |
| S10 | Snippets and templates | Y | Y | Y | Y | P | Have | templates (`sqltemplates.js`) on the warehouse, SQL endpoint and lakehouse SQL pages; on a lakehouse, read-only Spark SQL and DuckDB templates and no T-SQL (Preview); no editor snippets apart from templates |
| S11 | Signature help for functions | P | Y | Y | P | P | Have | signature help for functions (#2598) |
| S12 | Run all or the selection; F5 and Ctrl+Enter | Y | Y | Y | Y | Y | Have | #2406 |
| S13 | Run the statement under the cursor | N | P | Y | Y | Y | Have | Ctrl+Shift+Enter runs the statement at the cursor (#2582) |
| S14 | Scripts with several statements and several result sets | Y | Y | Y | Y | Y | Have | split at `;` and `GO`, a result tab for each, stop on the first error, Preview (#2799) |
| S15 | Stop a running query | Y | Y | Y | Y | Y | Have | `sql_cancel` |
| S16 | Time, rows and a Messages view | Y | Y | Y | Y | Y | Have | `sqlMessages` in `query.js` (Messages is Preview on the lakehouse page) |
| S17 | Query variables and parameters | Y | P | Y | Y | Y | Have | `:name` and `{{name}}`, bound as typed values and never part of the SQL text, Preview (#2799, #2832) |
| S18 | Transactions and auto-commit control | Y | Y | Y | Y | P | Partial | warehouse changes go through Allow changes and a confirm; a script wrapped in `BEGIN TRAN` ... `COMMIT` runs as one guarded transaction (WR-204); no open transaction across runs |
| S19 | Sort the result grid by a column | P | Y | Y | Y | Y | Have | sorts every row of the run's result on this PC (#2792); the notebook table too |
| S20 | Filter or search the result grid | N | Y | Y | Y | Y | Have | a filter box under each header over every row (#2792); the notebook table too (#2818) |
| S21 | Resize and reorder result columns | Y | Y | Y | Y | Y | Have | drag or key to resize, Columns... to hide and reorder (#2798); the notebook table too (#2822) |
| S22 | Open a long text or JSON value in a viewer | P | Y | Y | Y | Y | Have | Open value (Enter) in a side panel, JSON laid out (#2796, #2822) |
| S23 | Copy selected cells, with or without headers, as CSV, JSON or INSERT | Y | Y | Y | Y | Y | Have | select a block with mouse or keys; Ctrl+C, and right-click to copy with headers, as CSV, JSON or INSERT (#2796, #2822) |
| S24 | Export as CSV, Excel and JSON | Y | Y | Y | Y | Y | Have | CSV, Parquet, Excel and JSON (#2587) |
| S25 | Chart a result | N | Y | N | P | Y | Have | `sqlchart.js` |
| S26 | Column statistics on a result | N | N | P | N | Y | Have | Column statistics over every row (`sql_column_stats`, #2796); in a notebook it opens Inspect (#2822) |
| S27 | Result history, pin a result | N | N | Y | Y | P | Have | History lists a tab's last 20 runs; Pin keeps a result, Preview (#2799) |
| S28 | Results pane: resize, maximize, hide (Ctrl+R) | Y | Y | Y | Y | Y | Have | maximize, hide with Ctrl+R, and resize (#2583) |
| S29 | Object explorer: schemas, tables, views, procedures, functions, columns | Y | Y | Y | Y | Y | Have | warehouse Explorer; lakehouse lists tables and columns |
| S30 | Script as SELECT, CREATE, ALTER, DROP | Y | Y | Y | Y | P | Have | warehouse ([Warehouses](../warehouse.md)) |
| S31 | Table detail, data preview, profile | P | P | Y | Y | Y | Have | Preview, `whdetail.js` (columns, profile); data preview is Script as > SELECT TOP (100) (`warehouse.js`), warehouse only |
| S32 | Diagram of tables and their relationships | Y | N | Y | Y | N | Have | Explorer › Diagram, from warehouse keys and names, read only, Preview (#2795) |
| S33 | Schema compare and deploy | Y | Y | Y | Y | N | Have | `whproject.js` |
| S34 | Data compare between two tables | Y | N | Y | Y | N | Have | Explorer › Compare data, or a table's menu › Compare with, on the lakehouse and warehouse SQL pages: two tables or queries, rows matched on key columns, number tolerances, read only, compared on this PC (a warehouse's runs in Fabric, after a confirm), Preview (`sqlcompare.js`, `sql_compare.py`) |
| S35 | Edit rows in the result grid | Y | N | Y | Y | N | Have | on a Fabric warehouse, with Allow changes checked: change, add and delete rows of a result from one table, reviewed as T-SQL and saved through the change confirm in one transaction, each statement changing exactly one row (`sqledit.js`, `sql_grid_edit.py`, WR-1371); not on a lakehouse, a SQL analytics endpoint, Databricks or Snowflake |
| S36 | Query history with search | P | Y | Y | Y | Y | Have | `whHistory` with search (`sqlhistory.js`) on the warehouse, SQL endpoint and lakehouse SQL pages; on a lakehouse it is the Explorer's Query history tab, without query insights (Preview) |
| S37 | Saved and shared queries | Y | Y | Y | Y | Y | Have | `sqlqueries.js` on the warehouse, SQL endpoint and lakehouse SQL pages; a lakehouse lists only the queries saved on it (Preview) |
| S38 | Open and save .sql files on disk | Y | Y | Y | Y | P | Have | open and save `.sql` files on this PC, Preview (#2799) |
| S39 | Estimated plan, drawn | Y | Y | Y | Y | P | Have | warehouse (`sqlplan.js`); lakehouse queries on this PC through DuckDB EXPLAIN, Preview (#2604) |
| S40 | Actual plan or profile after a run | Y | Y | Y | Y | Y | Have | Profile runs a lakehouse query under EXPLAIN ANALYZE and shows the Query profile, Preview (#2604) |
| S41 | Running queries; stop someone's | Y | N | P | Y | Y | Gap | `whmonitor.js` (Preview) reads completed queries only; no live list of running queries and no way to stop someone's |
| S42 | Connect to other engines (SQL Server, Postgres, Snowflake, Databricks SQL) | P | P | Y | Y | N | Partial | Runs on picker adds Databricks SQL warehouses and Snowflake warehouses, reads only (`sqlplatform.js`, Preview, WR-1091); SQL Server and Postgres not yet |
| S43 | SQL notebooks mixing SQL and Markdown | N | Y | N | N | Y | Have | notebooks with `%%sql` |
| S44 | SSMS-style keys beyond F5 (Ctrl+R, Ctrl+Shift+U/L) | Y | Y | Y | Y | P | Have | F5, Ctrl+Enter, Shift+Alt+F, Ctrl+R, Ctrl+Shift+U/L (#2583) |
| S45 | Dark mode | Y | Y | Y | Y | Y | Have | as N60 (#2585) |
| S46 | Go to line, bookmarks | Y | Y | Y | Y | N | Have | Ctrl+G (#2583); bookmarks with Ctrl+F2, F2 and Shift+F2 (#2618) |
| S47 | In-editor AI assistant | Y | Y | Y | Y | Y | Not counted | AI-ready by policy |

## Roadmap

Each item is scored **usefulness** (1 to 5: how often a developer hits it in a normal day) times
**reach** (how many of the five products have it), divided by **effort** (S = 1, M = 2, L = 3). Higher
goes first. Items that need a mockup start when Chris has answered it, so the build order runs the
items without one first. Items that add a screen or a panel get a mockup first; items that only change what an
existing control does go straight to a draft PR.

### Wave 1: to 95%

| Order | Item | Rows | Use | Reach | Effort | Score | Mockup? |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | **SQL export as Excel and JSON**, reusing the notebook's Excel writer | S24 | 4 | 5 | S | 20 | No: two items in the Export menu |
| 2 | **Run the statement under the cursor** (Ctrl+Shift+Enter, as in notebooks) | S13 | 4 | 4 | S | 16 | No: a key and a menu item |
| 3 | **Results pane**: maximize, hide (Ctrl+R), Ctrl+Shift+U/L, go to line (Ctrl+G) | S28, S44, S46 | 3 | 5 | S | 15 | No |
| 4 | **Open and save .sql files** | S38 | 3 | 5 | S | 15 | Yes (small) |
| 5 | **Markdown rendering**: CommonMark and GitHub tables, numbered and nested lists, code blocks, quotes, clickable links (opened in the browser), images from attachments, LaTeX math. Embeds markdown-it and KaTeX (both MIT) | N20, N21, N22 | 5 | 5 | M | 12.5 | No: renders what's there |
| 6 | **SQL hover and signature help** from the catalog the Explorer already read and the dialect's function list | S07, S11 | 4 | 5 | M | 10 | No: same hover as notebooks |
| 7 | **Query parameters**: `{{name}}` or `:name` values asked for before a run, kept with the tab | S17 | 4 | 5 | M | 10 | Yes |
| 8 | **Result grid**: sort, filter, resize and reorder columns, value viewer, copy selection with or without headers as TSV, CSV, JSON or INSERT, column statistics. Reuses the notebook table's engine paging (`frame_page`) and profile over the run's snapshot | S19 to S23, S26 | 5 | 5 | L | 8.3 | Yes |
| 9 | **Several statements per run, several result sets**: statements split by `;` and `GO`, a result tab for each, stop on the first error | S14 | 5 | 5 | L | 8.3 | Yes |
| 10 | **Export as PDF** (from the HTML export, through the system's print to PDF) | N52 | 2 | 4 | S | 8 | No |
| 11 | **Plan and profile for local queries**: DuckDB `EXPLAIN` as the plan view, `EXPLAIN ANALYZE` as the notebook's query profile | S39, S40 | 3 | 5 | M | 7.5 | No: existing Plan view |
| 12 | **Go to definition**: SQL F12 opens the object in the Explorer and scripts it; notebooks jump to the cell that defined a name and rename it across cells, found with Python's own `ast` over the cells | S08, N10 | 3 | 4 | M | 6 | No |
| 13 | **Transactions on a warehouse**: run `BEGIN TRAN` ... `COMMIT` as one guarded script, after item 9 | S18 | 2 | 5 | M | 5 | No |
| 14 | **Result history and pin a result** | S27 | 3 | 3 | M | 4.5 | Yes |
| 15 | **Table diagram** from warehouse keys and lakehouse naming, read only | S32 | 3 | 3 | M | 4.5 | Yes |
| 16 | **Editor settings**: word wrap and font size for notebooks and SQL; rebind keys; Vim mode (embeds `@replit/codemirror-vim`, MIT) | N17, N18, N19 | 2 | 4 | M | 4 | Yes (Settings rows) |
| 17 | **Find inside outputs** in notebook Find | N47 | 2 | 2 | S | 4 | No |
| 18 | **Notebook as a read-only report**: outputs only, from the HTML export, opened in its own window | N48 | 2 | 3 | M | 3 | Yes |
| 19 | **Scratch console** beside a notebook, in the same session | N40 | 2 | 2 | M | 2 | Yes |
| — | **Dark mode applied** to the shell, notebooks and the SQL editor (CodeMirror themes from the same tokens). Chris approved the color mode mockup on 2026-11-13; the Platform skins work built it in #2585 (merged), opt-in and Preview, with light the default | N60, S45 | 4 | 5 | M | 10 | Done |

Wave 1 closes 24 Gap rows and 11 Partial rows. Afterwards: 94.5 of 99 rows, **95%**. Item 3 shipped go to line first; bookmarks followed in #2618, so S46 is whole again.

### Wave 2: the last 5%

| Item | Rows | Why later |
| --- | --- | --- |
| Rich-text Markdown editing (toolbar, live preview) | N23 | Lower use; Markdown source stays the format saved |
| Presentation (slide) mode | N49 | Lower use |
| Data compare between two tables | S34 | Builds on the result grid and several result sets |
| Edit rows in the result grid | S35 | Built for a Fabric warehouse (WR-1371) after Chris's go and a Security read; lakehouse tables stay read-only on the SQL page |
| Connect to other engines (Azure SQL Database first) | S42 | Databricks SQL and Snowflake are built (WR-1091, Preview); Azure SQL Database needs a Security read (token audience, SQL auth) and Chris's go |

## Execution plan

- **One PR per item**, each a draft until Chris reacts, at most three open at once. Branches
  `claude/editor-parity-<item>`.
- **Mockups first** for items marked Yes, gathered into one clickable mockup so Chris answers once.
  Items marked No start at once, under Chris's go for this program (2026-11-13).
- **Reuse before building**: the notebook table's paging, profile and downloads move to the SQL page
  rather than being written twice; open-source components (markdown-it, KaTeX, the CodeMirror Vim mode)
  are vendored with their licences, offline, never fetched at run time.
- **Local first**: everything above runs on this PC with no Fabric job, except the warehouse rows,
  which run in Fabric as they do today.
- **Looks**: the light KratosForge shell, one page layout, no RPG styling in editors or grids.
- **Untested is Preview**: a new feature carries the Preview tag until it has been used for real.
- **Review**: each PR goes to a Quality reviewer, UX for UI copy, Security for rendering untrusted
  Markdown, opening links, files and connections. Release management merges.
- **Keeping score**: each merged PR changes its rows here from Gap or Partial to Have, and updates
  the table under [Where we stand](#where-we-stand). A row only moves when the code is on main.
- Already owned elsewhere and counted, not duplicated: the Format code button (its own thread) and F5
  runs the query (#2406).

## Fabric notebooks: 100%

Chris asked on 2026-11-13 for 100% parity with Fabric notebooks specifically. That goes beyond this
page's editor rows into what this PC's Spark runs. The Notebook parity thread owns it, in this order,
each its own PR and Preview until used for real:

| # | Item | Mockup | Status |
| --- | --- | --- | --- |
| F1 | Python UDFs: `F.udf`, `@udf`, `spark.udf.register` (usable from `%%sql`), `pandas_udf` | No | Merged #2617 |
| F2 | `mapInPandas`, `mapInArrow`, `groupBy().applyInPandas`, `foreach`, `foreachPartition` | No | Merged #2619 |
| F3 | DataFrame leftovers: `freqItems`, `inputFiles`, `to(schema)`, `withMetadata`, `writeTo(...)` | No | Merged #2626 |
| F4 | `spark.catalog.listTables`, `listDatabases`, `listFunctions` from the attached lakehouse | No | Merged #2627 |
| F5 | MERGE with schema evolution and dynamic partition overwrite, under the write lease | No | Merged #2631, #2635 (Preview) |
| F6 | `OPTIMIZE`, `VACUUM`, `RESTORE` and `DeltaTable` maintenance from code, behind the app's guards | No | Merged #2639 (Preview) |
| F7 | `notebookutils` writes: `lakehouse.loadTable`, `create`, `update`; `notebook.create`, `update`, `updateDefinition` | No | Done as far as it can go on this PC: `lakehouse.loadTable` runs here (#2637, Preview). Creating or changing Fabric items from code is a hand-off: the notebook is marked as needing Fabric and runs there (`fabric_run.py` `_UTILS_FABRIC`), as Publish to OneLake is the guarded way from this PC |
| F8 | Rich-text Markdown editing (N23), after the Markdown renderer | Yes | Merged #3329 (Preview) |
| F9 | Editor display settings (N17, Wave 1 item 16) | Yes | Merged #2791 (Preview for Vim) |
| F10 | Dark mode applied (N60): mockup approved 2026-11-13, merged in #2585 | Yes | Merged #2585 |

What can't run on a PC stays a one-click hand-off to Fabric rather than a silent failure: real Spark
executors and Scala, R and .NET cells, `rdd` and pandas-on-Spark, continuous streaming and watermarks,
Python UDTFs, `fs.mount` of other storage, managed private endpoints and workspace identity, the Spark
UI (query progress and profile run locally instead), co-editing and sharing, and Copilot (out by
policy). 100% means every Fabric row is done on main or is one of these hand-offs with a working path.
