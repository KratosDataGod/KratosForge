# Notebook experience improvements

The notebook editor already covers almost every editing row of the parity matrix
(`docs/product/editor-parity.md`): code, SQL and Markdown cells; insert, duplicate, reorder, collapse,
multi-select; run cell, selected, above, below, all; interrupt; execution counts and times; variables;
data preview, paging and profiling; parameters and inputs; versions; Git with a notebook-aware diff;
import and export in Jupyter, Fabric and Databricks formats. This program does not rebuild any of that.

The gaps are reuse and guidance. Each improvement below is a story with a mockup before it is built.

| Improvement | Where it lives | Behaviour | Progressive disclosure | Story |
| --- | --- | --- | --- | --- |
| Blocks panel | The explorer's Resources tab, replacing the fixed snippet list (snippets move into it as simple blocks) | Search box, categories, each block with its one-line purpose and engine chips; choose a block to configure | Beginners see the 12 most-used blocks; "All blocks" shows the rest | WR-852 |
| Configure and preview | A side panel generated from the block's parameters | Column pickers filled from the selected dataframe's columns (Variables); live code preview; problems shown per field before any code is written | Advanced settings (variable names, severity) folded under "More settings" | WR-852 |
| Insert | Panel button and Enter | Inserts the Markdown and code cells below the current cell; nothing runs | none | WR-852 |
| Reopen | A block cell's toolbar | "Edit block settings" reads the provenance line and opens the panel with the configuration | Shown only on block cells | WR-852 |
| Palette | The existing command palette | "Insert block: ..." entries; type to search blocks | none | WR-857 |
| Contextual actions | Variables pane, and a table output's menu next to Clean (Wrangler) | For a selected dataframe: profile, check required fields, find duplicates, standardize text, add a hash key; each opens the panel pre-filled | Three suggestions, "More" for the rest | WR-856 |
| Save as asset | Cell multi-select menu; notebook menu | Save selected cells, or the notebook, to the personal or a project library | none | WR-875 |
| Library | Panel tab "My library" and "Project" | Search, tags, favorites, versions, update available, customized, untrusted badges; insert | Personal first | WR-853 |
| Runtime and dependency visibility | Panel and block cell toolbar | Engine, packages needed, and per-runtime status chips (verified, partial, unverified) | One chip per target, details on click | WR-852 |
| Portability check | Before Publish or Export to Fabric or Databricks | Lists block cells by status on the target, settings to change, cells to rewrite | Only when the notebook has block cells | WR-860 |

All of this is light-shell UI: no new left-rail item (the notebook already has one), no decorative art,
keyboard reachable, and it works with no AI service. Untested runtimes say so.
