# Mutation testing, batch 856

A whole-module score of `meta/lineage_push.py`, aimed at the code merged this week. The module sends each run's OpenLineage event to the catalog address an environment sets (`openlineage_url`, WR-695, Preview). It refuses an address that isn't HTTPS, holds a user name, password, query, `;` part or fragment, or names this PC or a private network. It sends only to a host this PC allowed: the person's Allow in the app, or `agent.lineage_hosts` for an agent. IT's policy can turn sending off (`allow_lineage_send = false`) or set the list of hosts itself (`lineage_hosts`). Sending never fails or holds up a run.

Three commits changed it on `main` since 2026-12-14:

- #4028 (WR-450, commit dbbfa724a): each run's lineage send to a catalog is recorded in the audit trail. Each run that had something to send adds one `lineage_send` line to the app's or agent's trail: the catalog's host, how many tables' events were sent and how many weren't, and why not (`send`'s `audit` argument and `_record`). It also changed `meta_service.py`, `agent.py` and `runtime.py`, to hand each run the right trail.
- #4029 (WR-451, commit c9c0adebf): a lineage host list set by policy applies to agents too. An agent sends only to a host on both IT's list and agent.toml's (`_hosts_set_by_it` and the agent branch of `_send`).
- #4026 (WR-1006, commit d75924dd6): when IT sets the catalog list, a run to another catalog says so and offers no Allow, and Allow itself says the same (`allow_host` and the app branch of `_send`).

These are governance controls, so this batch takes all 144 of the module's mutants, not only those on the changed lines. 27 of them sit on lines the three commits last changed: 17 on #4028's, 6 on #4029's and 4 on #4026's. `meta_service.py` has 1 mutant on #4028's lines (line 781, which trail `meta_run` passes on), and it was run too. #4028's lines in `agent.py` (1 line, `self.runtime.lineage_audit = self.audit`) and `runtime.py` (5 lines: the `lineage_audit` class attribute and the `send` call in `run_environment`) hold no mutants. No earlier page scores `lineage_push.py`.

The run was at `main` c3804c5af (2026-12-20), with `sidecar/tools/mutate.py`, `--seed 7 --kinds all`, on DuckDB 1.5.6. The cap was raised to 100000, so every mutant of the module was run and no sample was drawn; the `meta_service.py` mutant was picked with `--only`. A wrapper raised the per-mutant timeout from 120 to 600 seconds, with the tool unchanged; no mutant's run timed out. Each pytest session got a fresh temporary folder. The test set was the three commits' own files (test_lineage_send_audit, test_lineage_agent_policy_hosts, test_lineage_push_it_hosts) and the module's other tests (test_lineage_push, test_lineage_push_hardening). test_network_hosts and test_retry_inventory also name the module, but they read `docs/` and `app/` and check the source text, so they were left out. The `meta_service.py` mutant ran with test_lineage_send_audit and test_lineage_push. Mutant 74 (line 231, the run's time check negated) was run again by hand on a mutated copy, and it fails `test_a_host_on_both_lists_is_sent`. The "after" run reran the 10 survivors with `--only`, with the new file added.

The new tests pass on DuckDB 1.5.6 and 2.0.1, with sqlglot 30.23 and 30.27, and against the module as `ast.unparse` writes it. The new file is `test_meta_lineage_push_mutation_b.py`.

## Results

| Module | Test files run | Mutants (point + boundary) | Before: killed / survived | Before | Point before → after | Boundary before → after | After: killed / survived | After | Left |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `meta/lineage_push.py` | test_lineage_send_audit, test_lineage_agent_policy_hosts, test_lineage_push_it_hosts, test_lineage_push, test_lineage_push_hardening (+ test_meta_lineage_push_mutation_b) | 144 of 144, whole module (140 + 4) | 134 / 10 | **93.1%** | 133/140 → 139/140 | 1/4 → 4/4 | 143 / 1 | **99.3%** | 1 equivalent |
| the same, on the three commits' lines | the same | 27 of 144 (27 + 0) | 26 / 1 | **96.3%** | 26/27 → 27/27 | none | 27 / 0 | **100%** | none |
| `meta_service.py` | test_lineage_send_audit, test_lineage_push | 1 of 658, targeted (1 + 0) | 1 / 0 | **100%** | 1/1 → 1/1 | none | 1 / 0 | **100%** | none |

No bugs were found. Every mutant that weakens a policy or host check in the three commits' code (IT's list for an agent, IT's list in the app, Allow under IT's list, policy off) was already killed, and so was every mutant of the audit line: a skipped line, a wrong count, a wrong outcome or reason. One survivor did weaken an address check, on an older line: see line 63 below. The code itself refuses such an address.

### What the survivors were, and the tests that now kill them

- **The address check (line 63)**: an address that holds a user name or a password is refused. The tests gave only addresses with both, so `parsed.username or parsed.password` could become `and`, and an address with a user name alone (`https://someone@host/`) or a password alone (`https://:secret@host/`) would be kept in the project's files and used. Now each is checked on its own.
- **The address length (line 54)**: an address of exactly 2000 characters is allowed and one of 2001 is not. No test gave an address at the limit, so `>` could become `>=`.
- **The catalog's answer (line 250)**: only 2xx is "sent". The tests gave 299 and 302 but not 300, so the upper bound could become 301 or `<= 300`.
- **The run's time budget (line 231)**: a run stops sending once more than 30 seconds have passed. With the module's own clock set to exactly 30 seconds, the next table is still sent; just past it, it isn't. Before, `>` could become `>=`.
- **Each post (lines 40 and 274)**: a post runs on a daemon thread, so one that hangs never keeps the app or agent from closing, with socket timeouts of 3 seconds to connect and 5 to read. No test read the thread or the timeout, so `daemon=True` could become False and each number could change.
- **The audit line (line 164)**: a `lineage_send` line keeps at most 5 distinct reasons. The test read the cap from the module's own constant, so the constant could change; now a run with 7 reasons keeps the first 5 in sorted order.
- → `test_meta_lineage_push_mutation_b.py`.
- **`meta_service.py`**: nothing survived.

### Left

| Module | Line | Mutant | Why it is left |
| --- | --- | --- | --- |
| `meta/lineage_push.py` | 86 | `internal`'s `return False` (a host that isn't an IP address in any form) dropped, so it returns None | Equivalent: its only caller reads it as `if internal(...)`, and None is false. |

These are new pages for the module, so no earlier batch's reason is reused or withdrawn.
