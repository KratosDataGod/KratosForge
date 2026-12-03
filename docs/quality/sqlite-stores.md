# SQLite stores

The SQLite files the engine and the agent keep on this PC, what each one holds, and whether a committed row must survive a power cut (QA-022). Every store opens its file with `sqlitefile.connect` or `sqlitefile.transaction` (`sidecar/fabric_desktop/sqlitefile.py`). Both set `synchronous=full`, so a commit returns only once its row is on the disk.

`sidecar/tests/test_sqlite_durability.py` enforces this in two ways:

- It fails on a `sqlite3.connect` anywhere else in the engine.
- It checks each store's connections commit with `synchronous=full`, even on a SQLite built to default to something less durable.

Paths are relative to the app's data folder, or to the agent's home for the agent's files.

| File | Opened by | Holds | Must a commit survive a power cut? | A file SQLite can't read |
|---|---|---|---|---|
| `queue.sqlite3` (agent) | `jobqueue.JobQueue` | Jobs, their claims and outcomes (run history), schedule state | Yes: a job that says succeeded must stay succeeded, or it runs twice | Moved aside, starts empty |
| `integrations/integrations.sqlite` | `integrations.store.IntegrationStore` (and `integrations.audit`) | Connected AI tools, their grants and approvals | Yes: an approval or a revoked grant must not come back changed | Moved aside, starts empty (tools connect again) |
| `platform/platform-<env>.sqlite`, `platform/keys.sqlite` | `central.client.LocalPlatform` | Platform keys this PC issued, admins and rules | Yes: a key issued or revoked must stay that way | Refused, kept as it is |
| `workloads.sqlite` | `workloads.store.ManagementStore` | Who owns each workload, change history, actions, audit entries not yet sent, collection cache | Yes, except the cache: history and unsent audit entries can't be rebuilt | Refused, kept as it is |
| `alerts.sqlite3`, `job_alerts.sqlite3` (agent), `alerts_outbox.sqlite`, `schedule_alerts.sqlite3` | `workloads.notify.Outbox` | Teams notices waiting to be sent, each route's backoff | Yes: a notice waiting must not be lost, and one sent must not go again | Moved aside, starts empty |
| `platform_outbox.sqlite`, `shortcut_alerts.sqlite3` (agent) | `workloads.notify.Outbox` and `workloads.platform_notify.Ledger` | Platform notices waiting, and which were sent and which breaks are open | Yes: a sent notice must stay marked sent | Moved aside, starts empty |
| `optimize/outbox.sqlite` | `optimize.outbox.Outbox` | Optimize and X-ray results waiting for the central lakehouse | Yes: results waiting must not be lost | Moved aside, starts empty |

Not stores, so they may open SQLite themselves (the test's `ALLOWED` list):

- `backup.py` reads the stores above read-only to copy them into a backup, and checks a restored file.
- `engines/local_sql.py` runs the person's own SQL against a database they chose.
- The Academy exercises under `academy/packs/` use an in-memory database.

Journal modes still differ: `queue.sqlite3` and `integrations.sqlite` use WAL, and the rest use SQLite's default rollback journal. With `synchronous=full`, both modes keep every commit through a power cut.

## Cost

These were measured on Linux on the build machine, not on Windows hardware:

- The extra pragma adds about 5 µs to each connection (opening and closing went from 24.5 µs to 29.1 µs).
- A WAL commit with `full` took 158 µs, against 12 µs with `normal`.
- `JobQueue.enqueue` took about 1.3 ms.

CPython's own SQLite builds already default to `full`: this build reports `DEFAULT_SYNCHRONOUS=2` and `DEFAULT_WAL_SYNCHRONOUS=2`. On those builds the change only makes the setting explicit. The 158 µs commit cost applies only where a build would have defaulted to `normal`.

## Writers in more than one process

SQLite's busy timeout isn't a queue. A writer that finds the file locked sleeps and tries again. Another process that writes in a loop can take the lock back between those tries every time, so the waiting writer gives up with "database is locked" after its whole 30 s timeout (#3477). `sqlitefile.writer_lock` makes a store's writers in every process and thread take turns in order. `integrations.store.IntegrationStore` uses it (#3558).

**Rule:** a store needs `writer_lock` only when another process has a hot writer for it, meaning a real path that writes it in a loop with little time between writes. Under that kind of load every store starves, so the store's real write rate decides it, not the store's code.

**Method (2026-12-02, Linux build machine).** Process A ran threads calling a store's real write method in a loop. Process B made one write of its own every 50 ms. Each of A's commits held the file 20 ms longer, standing in for a slow disk, and the busy timeout was 5 s.

| Store | B gave up (synthetic load) | Real writers in another process | Hot? |
|---|---|---|---|
| `integrations.sqlite`, without `writer_lock` (control) | Yes, at the 5 s timeout | Audit line per AI tool call, as fast as a client sends calls | Yes: fixed by #3558. With `writer_lock`, B waited 0.019 s p50, 0.08 s at most, over 209 writes |
| `queue.sqlite3` | 2 of 4 | Agent poll (5 s), lease heartbeats, CLI requeue/cancel | No |
| `workloads.sqlite` | 2 of 4, with one A thread | User actions, collection cache after Fabric calls | No |
| `alerts_outbox.sqlite` and the other `notify.Outbox` files | 3 of 6 | One write per alert | No |
| `platform_outbox.sqlite` ledger | 1 of 6 | One write per governance event | No |
| `optimize/outbox.sqlite` | 0 of 8 (3.7 s at most) | One write per failed lakehouse send | No |
| `platform/platform-<env>.sqlite` | 0 of 10 (4.1 s at most) | Key runs: `PlatformKeys.issue` in 20,000-key batches | No: see below |

The heaviest real path measured was a key run. A issued 100,000 keys every 0.9 s, back to back for 30 s, with no added delay, while B logged workload actions. B made 92 writes. None gave up; B waited 0.11 s p50 and 3.0 s at most, because it gets in between batches.

A new store, or a new path that writes an existing store in a loop from another process, should take `writer_lock` the way `IntegrationStore._tx` does.
