# Target architecture

## The parts

```
                    block definition (block.json + one template per engine)
                                     |
            +------------------------+-------------------------+
            |                        |                         |
     configure()              generate()                 verify()
  (check values)     (closed template language)   (run the block's tests)
            |                        |                         |
            +-----------+------------+                 verification.json
                        |                              (recorded green runs)
      +-----------------+------------------+-------------------+------------------+
      |                 |                  |                   |                  |
 notebook panel    command palette    fabric-desktop       integration        Academy lesson
 (WR-852)          (WR-857)           blocks CLI           registry: MCP +    "Open in notebook"
                                      (WR-851)             local API (WR-858)  (WR-854)
      |
 inserted cells: plain Polars / DuckDB / PySpark + a one-line provenance comment
      |
 asset library: personal (app data) | project (Git repo) | enterprise (central workspace, WR-872)
```

Every entry point calls the same three functions in `sidecar/fabric_desktop/forge_blocks/`. There is no
second implementation of a block anywhere, so a fix lands everywhere at once.

## Decisions

### FB-ADR-001: Blocks generate code; they are not a runtime

A block writes ordinary code that runs without KratosForge. The alternative, a `kratosforge` helper
package imported by notebooks, would be shorter to generate but would make every notebook depend on a
package Fabric and Databricks don't have, and would hide the logic a learner is supposed to read.
*Consequence:* generated code repeats small helpers (a column quoting function, a metrics dict). That is
accepted; it is what makes the code portable and teachable.

### FB-ADR-002: A closed template language, not Jinja or f-strings

Templates may only place values through fixed filters (`py`, `py_ident`, `sql_ident`, `sql_str`,
`spark_ident`, `num`, `option`, `json`) and use `for`, `if` and `pystr`. A value without a filter is
refused when the block loads. Jinja would allow expressions, attribute access and includes; f-strings
would let any value reach code unquoted. *Consequence:* a block author can't write arbitrary logic in a
template; logic belongs in the generated code, where the learner can see it.

### FB-ADR-003: Verified only from recorded runs

`verification.json` lists each block, engine and runtime whose tests ran green, on which engine version
and date. The test suite re-runs every local claim, so a claim can't outlive a change that breaks it.
Cloud runtimes can only become verified from a live-run record (WR-861, WR-862), never by hand.

### FB-ADR-004: Assets are files in places that already exist

Personal assets live in `forge-library` in the app's data folder; project assets in `forge-library` in a
Git repository opened in Source control, exactly as SQL templates do. No database, no sync service. The
enterprise library (WR-872) distributes the same files through the central workspace.

### FB-ADR-005: One engine per implementation; DuckDB through Python

Each implementation is one engine: Polars, DuckDB (called from Python, `duckdb.sql(...)`) or PySpark.
DuckDB runs from Python rather than a `%%sql` cell so the same code runs in a plain Python process,
Fabric's Python notebook and KratosForge. Spark SQL implementations can follow as a fourth engine when a
block is clearer in SQL.

### FB-ADR-006: Use the existing names

"Forge Blocks" stays as the working name: no existing product term covers a configurable,
multi-engine component ("snippets" are fixed text and "templates" are whole notebooks). UX owns the final
user-facing wording.

## Library scopes

| Scope | Where | Who changes it | Offline | Format |
| --- | --- | --- | --- | --- |
| Standard | `forge_blocks/blocks/` in the engine | KratosForge releases only | yes | block definitions |
| Personal | `<app data>/forge-library/` | the developer | yes | `kratosforge/forge-asset@1` files |
| Project | `<repo>/forge-library/` | the team, through Git review | yes (it's a clone) | same |
| Enterprise | central workspace, copied to a read-only local cache | enterprise owners | yes, from the cache | same, plus an approval record |

Rules: saving never replaces a different asset (new random id; existing assets need the version they
were read at); every save keeps the last 20 versions; a standard block update never changes a saved
asset, which shows *update available* and *customized* and regenerates only when the developer asks.
Imported assets get a new id, `trusted: false`, and nothing in them runs until a person inserts and runs it.

An asset may also carry optional `marketplace` fields (WR-918): `licence` (a short licence id such as MIT
or proprietary), `price_class` (free, included or paid), `entitlement` (the commercial catalog capability
it belongs to) and `publisher`. They are checked when the file is read, and an unknown key marks the file
damaged. They describe an asset and never grant anything: what is available is decided by the app's
entitlement check. `integrity` (a SHA-256 of the cells) is computed when an asset is read, exported or
imported, never taken from the file.

## Integration with existing capabilities

| Capability | How Forge Blocks uses it | Owner to coordinate with |
| --- | --- | --- |
| Notebook editor | Inserts cells with `{type, source, meta.forge_block}`; reads Variables for column pickers | Notebook parity / UX |
| Data Wrangler | Same safety model; a Wrangler step list can become a personal asset | this lane |
| Academy | Lessons name blocks (`academy` ids); exercises open as notebooks | Academy program |
| Business key registry | Hash key block follows the registry's text rule; registry alignment WR-864 | Central platform |
| Notebook templates | Shown as complete-notebook assets in the standard library | this lane (templates owner idle) |
| Central workspace | Enterprise library distribution (P2) | Central platform / Control plane |
| Integration registry | Read-only capabilities for agents | VS Code / integrations owner |
| Ranks and mastery | Achievements for validated outcomes | Mastery |
| Deployment (Fabric run, Databricks bundles) | Portability assessment before deploy | Deployment preview |
| Source control | Project library is files in the repo | Git |

## Security model

| Surface | Rule |
| --- | --- |
| Configuration to code | Checked by type before generation; values only through quoting filters; names checked as Python identifiers; control characters refused. Tests feed hostile names through every block and engine and parse the result. |
| Generated code | No credentials, no network calls, no KratosForge import; tests check imports and words like `secret` and `token`. |
| Running code | KratosForge never runs a block by itself. Inserted cells run only when the developer runs them, in the notebook's own kernel, like any code. The verifier runs only this package's own templates. |
| Imported assets | Size limits; new id; `trusted: false`; only known cell metadata kept; block configurations re-checked before code is generated from them. |
| File I/O | A library reads and writes only `<id>.json` in the folder it is given (ids are 32 hex characters). Writes are atomic (`jsonfile.write_text`). |
| Cloud | No block touches a cloud service in P0. Live verification runs need Chris's tap and use `kf_tenant_test` only. |
| Data leaving the PC | None. Library files hold code and configuration, not data. |
