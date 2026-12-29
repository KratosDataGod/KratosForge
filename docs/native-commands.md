# Native commands: where KratosForge stands on each platform's own commands

A developer who knows Microsoft Fabric, Databricks or Snowflake should find the commands they know in the
places they know, under the names they know. `sidecar/fabric_desktop/native_commands.json` lists each
platform's own commands (navigation, the New menu, notebook and SQL editor commands) with the menu path
and order the platform uses, the platform's own documentation page, when it was checked and how sure the
record is. Each record carries one availability state for KratosForge. The module
`fabric_desktop/native_commands.py` checks every record when it loads.

This is reference data: it reads no tenant and changes no screen yet. The screens that will read it come
after their mockup is approved. It sits beside the other registries and doesn't replace any:
[capabilities.md](capabilities.md) says where code runs on each engine, [parity.md](parity.md) rates each
area at five levels, `docs/product/FEATURE_INVENTORY.json` holds the evidence for each feature, and a native
command record points at those feature ids rather than repeating their evidence.

## States

| State | Letter | Meaning | How a screen will show it |
|---|---|---|---|
| `native_full` | A | The platform has it; KratosForge's version is built and independently verified (the record says by what, and when) | As the platform shows it |
| `native_partial` | B | The platform has it; KratosForge does some of it (`limits` says what it doesn't) | Enabled for what works, with a small limit mark and the limit in its tooltip |
| `native_missing` | C | The platform has it; KratosForge doesn't yet. Always names a parity gap (`NPG-nnnn`) | Grayed out, where the platform puts it, with "Not yet in KratosForge" when focused |
| `exclusive` | D | KratosForge's own, with no platform command behind it (`value` says what it adds) | The KratosForge mark beside it |
| `cloud` | E | Works, but needs a connection to the platform (`connection`) | A connection mark; when signed out, how to connect |
| `contextual` | F | Never stored: worked out while the app runs, for a missing selection, sign-in or permission | Standard disabled, with what is missing |
| `unverified` | G | Built, or the platform's side unconfirmed, but not yet verified (`verify` says what is left) | Never as fully supported |

A command isn't supported because a button or a function exists: `native_full` needs an independent check
with a date. Built commands start as `unverified` until a reviewer verifies them.

## Research confidence

- `hands_on`: seen in the platform's product.
- `documented`: the platform's documentation page says so.
- `inferred`: the page implies it, such as an item's category in the New item panel or a menu's order.

Where the current interface couldn't be checked, the record says `inferred`, or the command is left out,
rather than guessed.

## Native menus (Preview)

Under the Fabric, Databricks or Snowflake skin, the Create page also shows that platform's own New menu,
in its words and order: New item in Fabric, + New in Databricks and Add New in Snowflake. It is drawn
from this inventory.

- A command KratosForge has runs from the menu. A mark beside it says how far it goes: Partly supported,
  Not yet verified, or Needs a connection. Select the mark to read what that means for the command.
- A command KratosForge doesn't have yet is grayed out. It stays reachable with Tab; select it to read
  that it isn't in KratosForge yet, with a link to the platform's own page about it. Press Esc to close.
- A command only KratosForge has carries the wolf-and-forge mark.

In a notebook, the Run tab uses the platform's name for a button once its command is supported or
partly supported: Cancel all in Fabric and Interrupt execution in Databricks today. A button whose
command isn't verified yet keeps its KratosForge name. The tab also starts with a menu of the platform's notebook commands, in its order: its own commands
first, then KratosForge's own and the ones that need a connection. Choosing a grayed-out command says
why, with a link to the platform's page.

It is on unless your organization turns preview features off by policy.

## Scorecard

Each number is kept apart. A grayed-out command counts as placed, never as working, and a built but
unverified command never counts as supported. The denominator is the commands in this inventory, not
everything the platform has.

<!-- BEGIN GENERATED: native-commands -->
| Platform | Commands inventoried | Supported (verified) | Partly | Built, not verified | Not yet (grayed out) | Needs a connection | Exclusive | Name differs | Gaps | Research: documented / inferred / hands-on |
|---|---|---|---|---|---|---|---|---|---|---|
| Microsoft Fabric | 41 | 0 | 5 | 14 | 20 | 3 | 3 | 7 | 18 | 17 / 24 / 0 |
| Databricks | 42 | 0 | 6 | 11 | 25 | 0 | 2 | 4 | 13 | 29 / 13 / 0 |
| Snowflake | 22 | 0 | 6 | 4 | 12 | 0 | 1 | 3 | 9 | 22 / 0 / 0 |

The state columns count every record, including KratosForge's own extras and connected commands with no platform command behind them; Commands inventoried counts only the platform's own commands.
<!-- END GENERATED: native-commands -->
