# Mutation testing, batch 789

One module, scored for the first time in the debugger lane: SQL from a template on the Warehouse page: the gallery, its fill-in fields, and your own templates (`app/ui/sqltemplates.js`). There is no JS mutation tool in the repository, so the mutants were made by a script (`jsmutate.py`, kept in the project files), as described below.

The run was at `main` 5d5a87c0e (2026-12-07). The script lists every candidate mutant outside comments, strings, template text and regex literals, of these kinds: equality (`===`/`!==`, `==`/`!=`), boundary (`<`/`<=`, `>`/`>=`), logical (`&&`/`||`, `??` to `||`), bool, a removed `!`, arithmetic (`+`/`-`, `*` to `/`), an integer `n` to `n + 1`, and `return EXPR;` to `return;`. It ran 60 of 110 candidates (`--cap 60 --seed 7`). Each mutant was written to the file and the test set run with `node --test --test-concurrency=1` against the real browser harness; a failing run is a kill, and the file was put back after each. Mutants that no longer compile are dropped (0 here). A run that passed 300 seconds counts as killed (0 here).

## Results

| Module | Test files run | Mutants | Before: killed / survived | Before | After: killed / survived | After | Left |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `app/ui/sqltemplates.js` | `sqltemplates-coverage.test.cjs`, `sql-templates.test.cjs` (+ `sqltemplates-mut789.test.cjs`) | 60 of 110 | 37 / 23 | **61.7%** | 56 / 4 | **93.3%** | 4 equivalent |

No bugs were found.

### What the survivors were, and the tests that now kill them

- The gallery opens on its first group, with that group marked and its templates listed.
- A template shows its description, and a copy keeps it; an emptied field holds Open; a new template's title and group are limited to 100 and 200 characters, and a copy is saved to My templates.
- Editing a repository's template leaves its group empty when it has none of its own, and keeps it in its repository.
- An import, or an Export of your template, that is refused is said as an error; Delete asks in red.
- A SQL analytics endpoint is offered each of the three security templates that only read.
- A name and a list of names are checked at 128 characters, for an empty name in the list, and for ].
- → `app/tests/browser/sqltemplates-mut789.test.cjs`.

Each "after" figure is a re-run with `--only` of every survivor, with the new test file in the set. Adding a test can't revive a killed mutant.

### Left

| Module | Line | Mutant | Why it is left |
| --- | --- | --- | --- |
| `app/ui/sqltemplates.js` | 179 | `??` to `\|\|` | `String(value ?? "")` to `\|\|`: every caller passes text (a field's value or the template's default), never 0 or false. |
| `app/ui/sqltemplates.js` | 226 | `\|\|` to `&&` | `opts.id \|\| null` to `&&`: the id is only passed for one of your templates, which isn't in the list until it is read, and the read (`load(opts.id)`) picks it then either way. |
| `app/ui/sqltemplates.js` | 317 | `??` to `\|\|` | A field's value `sel.values[p.name] ?? p.value` to `\|\|`: the detail is only drawn just after `sel.values` is emptied (`pick`, `load`), so the default is always used either way. |
| `app/ui/sqltemplates.js` | 360 | `400` to `401` | The check of a template being written waits 401 ms in place of 400; nothing can tell. |
