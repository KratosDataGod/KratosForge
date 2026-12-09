---
site_group: Internal engineering
---

# Academy grading and the learner process

> **Internal — engineering working material.** This is a dated implementation, design, or planning record. Use the user guides for current instructions and check releases for shipped behavior.

Stories: ACD-004 (validators), ACD-005 (learner process), ACD-011 (Python, PySpark and Delta
exercises), ACD-012 (pipeline exercises). Security read 2026-11-03: v1 ships without an OS sandbox,
as Preview and with first-party packs only, under the conditions in [Security conditions](#security-conditions).

## What we are protecting, and from what

The learner owns the PC and runs Academy as themselves. Academy is not trying to hide the PC from
them. The risks are:

1. **Accidental damage.** An exercise answer (a loop that writes forever, a `shutil.rmtree` with a
   wrong path, a fork bomb) must not harm the person's files, the app's data folder, or their
   Fabric tenant.
2. **Credential reach.** Learner code must never hold or reach the person's Fabric/Entra tokens,
   the token cache, the keys DB, the app's settings, or an attached lakehouse.
3. **Gaming the grade.** The learner's process must not be able to read the reference solution or
   hidden checks, or write the validator's inputs anywhere but its own workspace.
4. **Hostile content (later).** Starter code and broken environments are authored by pack authors.
   Today every pack ships in this repo and is reviewed. If packs can ever be imported (ACD-017),
   starter code becomes untrusted third-party code that runs on open.
5. **Hostile outputs.** Validators run in the engine process and read files the learner wrote, so
   those files are untrusted input to the engine (symlinks, junctions, huge files, Delta logs that
   point outside the workspace).

## Layout

```
<data>/academy/<pack>/<exercise>/      the workspace (learner owns it; Reset deletes and recreates)
  start/ ... copied from the pack's starter assets only
  .tmp/                                TEMP/TMP/HOME for the learner process
<install>/fabric_desktop/academy/packs/<pack>/grading/<exercise>/   reference + hidden checks (read only, never copied)
```

The workspace is created under `<data>/academy` with the same containment checks as Learn labs
(`labs.lab_dir`): ids only, resolved parent must equal the base, and the workspace folder itself
must not be a reparse point. Reset refuses to follow a link and only removes a folder whose
resolved parent is `<data>/academy/<pack>`.

## Layers for `python_lab` (learner Python, Polars, DuckDB, delta-rs)

| Layer | What it does | Boundary? |
| --- | --- | --- |
| L1 separate process | `python -I -X utf8 bootstrap.py`, cwd = workspace, stdin closed, CREATE_NO_WINDOW. Environment built from scratch: only PATH, PATHEXT, SYSTEMROOT, WINDIR and locale vars; TEMP/TMP/HOME/USERPROFILE/APPDATA/LOCALAPPDATA point into `.tmp`; no proxy vars, no `FABRIC_*`, no `AZURE_*`. Not the notebook kernel: no `kernel_host`, no token callback, no lakehouse sync, no RPC back to the engine at all; results go out as one JSON line on stdout. | Yes, for credentials held in memory by the engine |
| L2 limits | Windows: a Job Object with KILL_ON_JOB_CLOSE, ACTIVE_PROCESS_LIMIT = 1 (no child processes at all, so no fork bomb and no `cmd /c`), JOB_MEMORY limit (default 1 GB), per-job user CPU time limit; the engine also enforces a wall-clock limit (default 60 s) and output cap (1 MB). POSIX (CI only): new session, RLIMIT_AS, RLIMIT_CPU, RLIMIT_FSIZE, RLIMIT_NOFILE, wall clock, killpg. | Yes, for resource exhaustion |
| L3 audit hook | Installed by the bootstrap before learner code: refuses `socket.*`, `subprocess.Popen`, `os.system`, `os.exec*`, `os.spawn*`, `os.posix_spawn`, `os.fork`, `os.startfile`, `ctypes.dlopen`/`ctypes.dlsym`/`ctypes.call_function`, `winreg.*`, `open` for write and `os.remove/rename/mkdir/rmdir/chmod/symlink/link` outside the workspace, and `open` for read outside the workspace and the Python install (`sys.base_prefix`, `sys.prefix`, site-packages), always refusing the `fabric_desktop` package folder and the app's data folder. `duckdb.connect` is wrapped, and the module's default connection set the same way, so every connection gets an `extension_directory` outside the workspace that is never created, `autoinstall_known_extensions=false` and `autoload_known_extensions=false` (also passed in the connection's config, ahead of the learner's own), then `allowed_directories=[workspace]`, `enable_external_access=false`, a memory limit and `lock_configuration=true` (checked on DuckDB 1.5.6: reading `/etc/passwd` raises PermissionException; `INSTALL`, `FORCE INSTALL`, `LOAD` and a URL read fail with an error). Polars `read_*`/`scan_*`/`write_*`/`sink_*` and `deltalake.write_deltalake`/`DeltaTable` are wrapped to refuse URLs and paths outside the workspace. Imports of `fabric_desktop`, `msal` and the sign-in packages are refused. | **No.** Defense in depth: native code (a compiled extension, delta-rs object store, a pre-loaded `_ctypes` handle) is not seen by Python's audit hooks |
| L4 OS sandbox | Windows AppContainer: the learner process gets no network capability and file access only to folders ACL-granted to its AppContainer SID (the workspace read/write; the bundled Python runtime and site-packages read only). | Yes, for files and network, enforced by the kernel |

## Security conditions

The Security read (2026-11-03) agreed v1 doesn't need L4, as Preview with first-party packs only,
on these conditions:

1. The Job Object is assigned to the process while it is suspended, before any learner code runs,
   with no breakaway; a child process fails even as the first statement.
2. The learner process can't import `fabric_desktop`, `msal` or the engine's other sign-in
   packages (they aren't on its `sys.path`, and the audit hook refuses the import), and reads under
   the `fabric_desktop` package (which holds `grading/`) and the app's data folder outside the
   workspace are refused.
3. No claim about network. Polars, delta-rs and native extensions do I/O the audit hook never
   sees, so their read, scan, write and sink entry points are wrapped to refuse URLs and paths
   outside the workspace. That guards against accidents, not against someone determined.
4. Honest wording: "the process holds no tokens and gets none from the app". It runs as the same
   Windows user, so a deliberate learner can still read their own on-disk sign-in cache; only L4
   changes that. The UI says "runs as you on this PC, without your sign-in, with time and memory
   limits", never "sandboxed".
5. Validators run only after the learner process has exited and its Job is closed.

ACD-005b (Windows AppContainer, no `internetClient` capability, no access to
`%LOCALAPPDATA%\FabricDesktop`, read only on the runtime folder) is required before imported or
third-party packs, or any "sandboxed" claim. It is built: see "The AppContainer (ACD-005b)" below.

## Grading material

- Validators run in the engine process, never in the learner process, and read reference data from
  `grading/` in the install folder. Nothing from `grading/` is copied to the workspace, passed in
  the learner's environment, or sent to the UI before the learner asks for the explanation after an
  attempt.
- No grading secrets exist: hidden checks are data in the pack, and the app is open source, so a
  determined learner can read them in the repo. The goal is that a run can't read them by accident
  or by its process, not secrecy.
- Fabric exercises (ACD-014, later) use the learner's own sign-in; no shared credentials.

## Validators reading learner outputs (ACD-004)

Learner outputs are untrusted input to the engine (`academy/workspace.py`):

- Every path a validator reads is resolved and must stay inside the workspace; any component that
  is a symlink, junction or other name-surrogate reparse point is refused (same rule as
  `notebook_files_service`). A file with more than one hard link is refused too, since a hard
  link isn't a reparse point and can name a file outside the workspace.
- Size caps before reading (file count, bytes, rows); JSON parsed with a size cap, and too-deep
  nesting refused. Tables are read by DuckDB under its memory limit with a row cap, never whole
  into Python first.
- Messages name the column, row count or reason, never cell values or file contents beyond a short
  value that doesn't look like a secret.
- Delta tables: the `_delta_log` commits are read as data, and any `add`, `remove` or `cdc` path that
  is absolute, a URI with a scheme, or escapes the table folder after decoding and normalisation
  fails the check, as does a deletion vector stored at an absolute path. A table with a checkpoint
  (or `_last_checkpoint`) is refused: exercise tables have a handful of commits and are checked from
  them only. `delta_table` reads its facts from the checked log and opens no data file.
- DuckDB connections used by validators: `enable_external_access=false`, `allowed_directories`
  limited to the workspace, memory limit, locked configuration, time limit (as Learn labs).
- Validators never import, `exec` or `eval` anything from the workspace. Pipeline JSON and
  settings documents are parsed, never run.

## The learner process as built (ACD-005)

`academy/sandbox.py` runs one script: `sandbox.run(work, script, data_root, time_limit=60,
memory_limit=1 GB, cpu_limit=120, lib_roots=None)`. It returns `status` (`ok`, `error`,
`time_limit`, `memory_limit` or `refused`), the exit code, stdout and stderr (each capped at
1 MB), the seconds taken and the limits, and `runs_as`, the sentence the UI shows: "you on this
PC, without your sign-in, with time and memory limits".

How each Security condition is met:

1. **Job before code.** On Windows the process starts with `CREATE_SUSPENDED`, goes into a Job
   Object (one active process, job memory, job CPU time, kill on close, die on unhandled
   exception, no breakaway flags), and is resumed only then (`NtResumeProcess`). The bootstrap
   asks Windows whether the process is in that job by its handle, and the bootstrap opens the
   job by its random name and checks the same, exiting with code 3 before reading the script if
   it isn't (a job the engine itself runs in, like a CI runner's, doesn't count). Others can only
   query the job by name: its access rules grant nothing else. Tests: a child process fails as the first statement with plain Python and no hook; the
   bootstrap won't run outside a job. On Linux (CI only), the process gets its own session and
   `RLIMIT_DATA`, `RLIMIT_CPU`, `RLIMIT_FSIZE`, `RLIMIT_NOFILE` and no core file.
2. **No engine imports, no grading reads.** The interpreter runs as `python -I -c`, with a short
   line that reads `_bootstrap.py` from the install folder (a whole bootstrap on the command line
   would near Windows' 32,767-character limit), so the script's folder is never on `sys.path`. A meta path finder and the `import` audit event
   refuse `fabric_desktop`, `msal`, `msal_extensions`, `pymsalruntime`, `azure`, `keyring`,
   `win32cred`, `mssql_python`, `mcp`, `cffi` and `_cffi_backend` (cffi calls any native library's
   functions from Python). Reads and listings under the `fabric_desktop` package
   (which holds `grading/`), under those packages, and under the data folder outside the workspace
   are refused.
3. **No network claim.** Python sockets, `urllib`, `http`, `ssl` and similar are refused, but
   that is not a network boundary. Polars `read_*`, `scan_*`, `write_*` and `sink_*`;
   `deltalake.write_deltalake` and `DeltaTable`; pyarrow parquet, dataset, csv, feather, orc, json
   and IPC readers and writers (`CSVWriter`, `ORCWriter`, the record batch file and stream writers
   among them); remote pyarrow file systems; every pandas `read_*` function and its parquet,
   feather, orc, HDF5, XML and Stata writers; and every DuckDB connection all refuse URLs, `storage_options` and paths outside
   the workspace. A DuckDB connection, the module's default one included, gets these settings in
   this order before its configuration is locked: `extension_directory` set to a folder outside the
   workspace and `allowed_directories` that is never created (DuckDB's default, under `HOME`, would
   be inside the workspace), `autoinstall_known_extensions` and `autoload_known_extensions` off, then
   `allowed_directories` = the workspace, external access off and a memory limit. The three extension
   settings also go into the config of every `duckdb.connect()`, ahead of the learner's own, so they
   already hold while DuckDB opens the database. So DuckDB can't install, download or load any
   extension: `INSTALL` and `FORCE INSTALL` (from any repository) fail with a permission error, and a
   URL read (`read_csv('http://...')`) fails because `httpfs` isn't loaded and won't be fetched. The
   extensions built into DuckDB (`parquet`, `json`, `icu`) still read and write the workspace.
   `duckdb.connect`, the native `_duckdb.connect` and any module that imported it by name are one
   replaced function. DuckDB's own connect is held only by an audit hook of its own, which opens each
   connection from plain values (a database in the workspace or `:memory:`, settings of plain types)
   and hands it back; no module, closure, traceback or frame the learner's code can reach holds it.
   A connection's config may hold only settings that change how queries run (`threads`,
   `memory_limit`, which is set to 1GB again after connecting, `TimeZone`, `default_null_order`,
   `disabled_optimizers` and a few like them, listed in `DUCKDB_CONFIG_KEYS`); any other key, such as
   one naming a file or folder (`temp_directory`, `secret_directory`, `extension_directory`), is
   refused with a PermissionError.
   Importing `duckdb` or `_duckdb` again (after removing it from `sys.modules`, through
   `importlib.util.module_from_spec`, `ExtensionFileLoader` under any name, or `_imp.create_dynamic`)
   is refused, since a fresh native module would bring back the original; `importlib.reload` of
   either keeps the replaced function. The same
   functions reached through submodules (`polars.io.csv.functions.read_csv`) are replaced too.
   `pyarrow.OSFile`, `memory_map`, `create_memory_map`, `input_stream` and `output_stream` check
   their path. `pyarrow.fs.LocalFileSystem` is a subclass whose path methods check every path
   (`SubTreeFileSystem` can't confine a file system, since it lets `..` through), and every other
   pyarrow file system is refused. `FileSystem.from_uri` takes only a checked path and hands back
   the checked local file system. The same replacements are made in `pyarrow._fs`, `pyarrow.lib`
   and every pyarrow module that imported these names. If DuckDB's default connection can't be locked, its
   module-level functions are refused (fail closed). These
   libraries are imported before the audit hook starts, because some (Polars, pyarrow) load
   native code through ctypes, which the hook then refuses. A wrapper holds no reference to the
   library function it stands for (no `__wrapped__`, closure cell, default or global): it holds that
   function's number, makes path objects plain text, and raises an audit event that another audit
   hook answers. That hook alone holds the libraries' own readers and writers (and deltalake's native
   query builders), each with its own path check, and runs that check on the arguments before it
   runs the one asked for, so the event gets the same check whatever raised it. The check reads only
   plain text, bytes and lists of them, and refuses any other value a library could take as a file
   name (a subclass of those, or an object with `__fspath__`), so none of the caller's code runs
   during it. deltalake's QueryBuilder functions, which that hook also holds, take only exact plain
   values (the builder's number, the SQL text, settings as a dict of text, and a `DeltaTable` whose
   table is in the workspace). The error it hands back has no traceback into the hook. `deltalake.writer.write_deltalake` and the other submodule names get the
   same wrapper. These are Python-level guards, defense in depth under the process limits. The
   process-level network boundary is ACD-005b.

   The libraries' native modules get the same checks by name, in every module of the package that
   holds them (the native module too):
   - deltalake (`deltalake._internal`): `RawDeltaTable` (and `is_deltatable`), `write_to_deltalake`,
     `create_deltalake`, `convert_to_deltalake`, `create_table_with_add_actions` and
     `DeltaFileSystemHandler` (and `from_table`, which takes only a table opened through the check)
     are run by the library hook with the bootstrap's own functions, which check the path and refuse
     storage options. `deltalake.fs.DeltaStorageHandler` opens its folder through them.
     `get_table_uri_from_data_catalog`, `init_tracing` and `shutdown_tracing` are refused.
   - pyarrow (`pyarrow.lib` and the `pyarrow._*` modules): `_feather.write_feather`,
     `_feather.FeatherReader`, `_parquet.ParquetReader.open`, `_parquet.ParquetWriter`,
     `_orc.ORCReader.open` and `ORCWriter.open`, `_csv.CSVWriter`, `MemoryMappedFile.create`,
     `CompressedInputStream`, `CompressedOutputStream`, the `_open` of the record batch file and
     stream readers and writers, `FileSystemDataset.from_paths`, `FileSystemDatasetFactory`,
     `ParquetDatasetFactory`, `_filesystemdataset_write` and `make_fragment` of the parquet, IPC,
     CSV, JSON and ORC formats check their path. A stand-in class is a subclass of the native one,
     so `isinstance` answers as before. File systems other than the local one (`SubTreeFileSystem`,
     `PyFileSystem` and the remote ones) and `_copy_files` are refused in every pyarrow module.
   - Polars plugins (`register_plugin_function`, a shared library named by its path) are refused.
     Pillow's FreeType fonts (`PIL._imagingft.getfont`) are read through Python's `open`, which the
     audit hook checks, and handed to FreeType as bytes.
   - Those native modules (`deltalake._internal`, `pyarrow.lib`, `pyarrow._*`, Polars' runtime,
     `PIL._imagingft`) can't be imported again, under any name or from their file, and native code
     (a compiled module) is loaded only from the Python install, never from the workspace.

   Known limits of these Python-level guards: a native class stays reachable from an object the
   library made (`type(DeltaTable(...)._table)`, `type(...).__mro__`, an instance's own methods such
   as a reader's `open`; on Windows a Delta file handler's own methods can reach files beside the
   handler's folder), from `object.__subclasses__()`, and from a stand-in's `isinstance` check;
   Polars' native readers stay reachable the same way (`polars._plr`). A learner can't build such a
   class by name, but can reach it from those. Signal handlers (`signal.signal`) are not refused.
   Where ACD-005b runs (Python exercises on Windows), the AppContainer bounds what native code
   can reach. Delta and PySpark exercises always run in the v1 process, outside the AppContainer:
   for them only the process limits (time, memory, CPU, Job Object) apply, and nothing stops code
   written to do it from reading or writing the person's own files. Moving those exercises under
   ACD-005b is the real fix.
4. **Wording.** The process holds no tokens and gets none from the app. It runs as the same
   Windows user, so the person's own sign-in cache on disk is theirs to read; only ACD-005b
   changes that.
5. **Validators after the Job.** `run` returns only after the job is terminated and reports no
   active process (Windows), or the process group is killed (Linux). A test checks that nothing
   writes to the workspace after `run` returns. Because of this ordering, the check-then-read gap
   in `workspace.py` is acceptable. That includes Windows `scandir` entries, which carry no inode,
   so `links()` can't detect a swap there.

Also:

- The environment is built from scratch: `PATH`, `PATHEXT`, `SYSTEMROOT`, `WINDIR`, `COMSPEC`,
  processor and locale variables, with `TEMP`, `TMP`, `HOME`, `USERPROFILE`, `APPDATA` and
  `LOCALAPPDATA` set to `<workspace>/.tmp`. No proxy, `FABRIC_*`, `AZURE_*` or `PYTHON*` variable from the engine
  reaches it.
- `lib_roots`: read-only folders put first on `sys.path`, for learner libraries the engine builds
  (the Databricks path's generated PySpark package). A folder is refused if it is a link, holds or
  sits in the engine package, or holds the workspace or the data folder.
- What learner code can't do, by design, and what to do instead: change a DuckDB setting after
  connecting (the configuration is locked; pass settings that change how queries run to `duckdb.connect(config=...)`); load
  an extension DuckDB doesn't have built in (the extension folder is outside the workspace and never
  created, and autoinstall and autoload are off);
  read a Delta table with `DeltaTable.to_pyarrow_table()` or `to_pyarrow_dataset()` (they go
  through `PyFileSystem`, which is refused; use `deltalake.QueryBuilder`). `deltalake.QueryBuilder`
  runs one `SELECT` or `WITH ... SELECT` over the Delta tables registered with it: DataFusion's
  `CREATE EXTERNAL TABLE ... LOCATION` and `COPY ... TO` read and write files from native code, so
  they, other statements and session settings outside `datafusion.execution.*` are refused.
- On Windows, `workspace.links()` opens each file the validators read to get its link count, so
  opening a OneDrive cloud-only placeholder in an exercise folder downloads it first.
- The script, the workspace and its `.tmp` folder are resolved through `workspace.inside()`, so a
  link, a path outside the workspace or a device name is refused before anything runs.

## The AppContainer (ACD-005b)

`academy/appcontainer.py`. On Windows, `sandbox.run` can start the learner process in an
AppContainer, on top of everything above (the Job Object, the audit hook, the wrappers). It is **on by
default** since 2026-11-05, once the five points below were settled (`KRATOSFORGE_ACADEMY_APPCONTAINER=0`
turns it off). Delta and PySpark exercises always use the v1 learner process, and a setup that
fails falls back to it.

What Windows CI showed on the first run (2026-11-04):

- The kernel layer holds. A bare Python in the AppContainer couldn't read files outside its folder
  (`CreateFileW` included), write outside, reach loopback or the internet, open the engine's pipe,
  read a saved credential, or import the engine package.
- **DPAPI still unseals.** An AppContainer process can unseal a blob sealed with the person's DPAPI
  key. The token cache stays safe only because the AppContainer can't read the sealed file.
- **Folders readable by every AppContainer.** Anything whose ACL grants ALL APPLICATION PACKAGES is
  readable inside, such as Program Files and, on the CI image, the whole Python install (msal
  imported). An engine installed under Program Files would expose `grading/` the same way, so the
  install needs a deny or a moved grading folder before this layer can be claimed.
- **Exercise libraries.** Inside an AppContainer, Windows refuses `GetFinalPathNameByHandleW` with
  DOS drive letters, the call `os.path.realpath` and Rust's `canonicalize` use to resolve a path, and
  the folders above the profile can't be read. What that meant and what changed:
  - The Python guards used `realpath`, which handed `work\..` back as given, so `os.chdir('..')`
    looked inside the workspace. The guards now collapse `.` and `..` first, as Windows itself does
    (`GetFullPathNameW`). In an AppContainer, where links can't be resolved, a path inside the
    workspace is checked folder by folder and refused if any part is a link or can't be checked.
  - DuckDB compares its allowed directories with case, and was given the workspace lowercased. It now
    gets the workspace as Windows spells it, and DuckDB and Polars read exercise files.
  - delta-rs still fails ("Access is denied") for every path form: relative, absolute, `file://` and
    `\\?\`. It resolves table paths with `canonicalize`. Until delta-rs handles this, Delta exercises
    can't run in an AppContainer. A strict xfail test pins it, so a delta-rs that fixes it shows up.

Before it is turned on by default (Security's musts):

1. **Install deny.** Done: before any run in an AppContainer, the engine puts deny ACEs for ALL
   APPLICATION PACKAGES (S-1-15-2-1) and ALL RESTRICTED APPLICATION PACKAGES (S-1-15-2-2) on its own
   package (`grading/` included), inherited by all it holds, once per engine start (an update brings
   in new folders). An explicit deny outranks an allow from a folder like Program Files. If Windows
   won't set it, the run uses the v1 learner process. These ACEs stay: they only keep AppContainers
   out of the app's own package. A Windows test grants ALL APPLICATION PACKAGES on a folder, shows a
   bare AppContainer process can read it, and then can't once the deny is on.
2. **DPAPI, a standing rule.** An AppContainer process can unseal the person's DPAPI blobs, so no
   DPAPI-sealed file may ever be in a folder an AppContainer can read: not the workspace, not the
   profile folder, not anywhere that grants ALL APPLICATION PACKAGES. Enforced (2026-11-05):
   - The workspace is copied into the profile only if no file in it holds a DPAPI blob (a raw blob,
     its base64 form as sealed settings store it, or the sign-in cache's header); otherwise the run
     is refused and says which file.
   - The runtime grant refuses an inherited grant on the data folder, the sign-in cache's folder or
     any folder above them, and any granted file that holds a DPAPI blob.
   - Before the first run, the data folder and the sign-in cache's folder are checked for an ALL
     (RESTRICTED) APPLICATION PACKAGES allow (read as SDDL, so the language Windows names groups in
     doesn't matter), and so are the sealed files in them. If any has one, runs use the v1 learner process.
   The folder checks and never granting the data folder are the main controls. The file scan is a
   second line and finds only those three forms: a base64 blob at another offset, or a DPAPI-NG
   blob, gets past it. Inherited grants below the data folder are allowed, so the engine's own
   sealed files (`msal_cache.bin`, `settings.json`) sit directly in the cache folder and the data
   folder, never in a subfolder; a test fails if a new place starts sealing with DPAPI.
3. **The guard fails closed.** Done: inside an AppContainer a path in the workspace that has a link
   in it, or a folder that can't be checked, is refused, and `..` is collapsed before any check.
4. **A way to remove the grants.** Done in Settings (PB-131): Settings > Advanced > Exercise
   sandbox says whether runs use an AppContainer and how many folders hold the runtime grant, and
   "Remove exercise permissions" (after a confirm) calls `academy_sandbox_remove_grants`, which runs
   `appcontainer.revoke_runtime()` under the setup lock and lists any folder Windows wouldn't change.
   The next exercise run grants them again. Nothing is removed while an exercise runs in an
   AppContainer (it would lose its imports): the action says to try again when it has finished.
   No uninstall step (Security, 2026-11-04): the packaged
   engine is app-owned (`%LOCALAPPDATA%\FabricDesktop\engine`), and after uninstall its ACEs grant
   read and execute only to our capability SID. A program that could ask for that capability runs as
   the person and can read the folder already, so nothing gains access it didn't already have. docs/enterprise-install.md says to run the Settings action first. A
   developer whose `FABRIC_DESKTOP_PYTHON` points at their own Python should run "Remove exercise
   permissions" before switching back to the app's engine, or before uninstalling that Python.
5. **Delta exercises.** delta-rs resolves paths in a way an AppContainer is denied (above). Delta
   exercises need a delta-rs that doesn't, or keep running in the v1 learner process. Decided
   (Chris, 2026-11-04): they keep running in the v1 learner process. `pylab.appcontainer_ok(ex)` is
   false for `delta_lab` exercises and for any Python exercise a `delta_table` check grades, and
   `pyspark_lab` never asks for one (its PySpark shim reads and writes Delta through delta-rs); those
   run the v1 way with the v1 wording even where the AppContainer is on.

- **A profile per run.** `KratosForge.Academy.<random>`, so two runs never share a SID or a folder.
  The workspace is copied into the profile's own folder (`GetAppContainerFolderPath`), which Windows
  grants to that SID, and copied home after the Job has ended, refusing links both ways (2,000 files,
  1 GB). No ACL of the person's folders is changed. Closing the profile deletes its folder.
- **The runtime grant.** Read and execute for a capability SID (`KratosForgeAcademyRuntime`) on the
  interpreter, its standard library and only the learner packages (Polars, pyarrow, delta-rs,
  DuckDB, pandas, NumPy, sqlglot and what their metadata says they need). It's granted once per engine
  start, never on a whole site-packages folder and never on the engine's package, so `grading/` stays
  unreadable. The bootstrap is copied into the profile beside the workspace, not inside it.
  These grants are persistent ACEs on the person's Python install. They're recorded in
  `<data>/academy/appcontainer-grants.json` (the capability's SID and each path) and made again only
  when that record or the interpreter's own ACE is missing. Paths that no longer exist (an engine
  start's temporary `kf_learner` folder) drop out of the record. `appcontainer.revoke_runtime()`
  removes the grants with `icacls` (always `%SystemRoot%\System32\icacls.exe`) `/remove:g` and lists
  any path it couldn't change. It removes only the SID derived from the capability's name, never one
  read from the record (anything running as the person can write that file), and uses only absolute,
  plain paths from it. Settings calls it through `academy_sandbox_remove_grants` (audited) after a
  confirm. It never removes the install deny. `academy_sandbox_status` says whether runs use an
  AppContainer and, if not, why, and how many recorded paths hold the grant.
- **Copying home.** Files come home only from an empty job. If the job's processes aren't all gone
  after it is ended, nothing is copied and the run fails in words. The copy goes into a new folder
  beside the workspace and is swapped in only once it's whole and within the caps, so a refused copy
  leaves the learner's workspace as it was; `run()` then raises `workspace.Refused`, with the reason in
  words.
- **Profiles a crash left behind.** On the first run after the engine starts, profiles named
  `KratosForge.Academy.*` (found under `HKCU\Software\Classes\Local Settings\Software\Microsoft\
  Windows\CurrentVersion\AppContainer\Mappings`) whose folder hasn't changed for 10 minutes are
  deleted with `DeleteAppContainerProfile`.
- **Package names are visible.** The runtime grant gives site-packages read on the folder itself,
  so imports can find the learner packages. A script can therefore list the names of every installed
  package, but it can't read any package the grant doesn't name: `import msal` makes an empty
  namespace package, and `msal/__init__.py` can't be opened. Accepted by Security.
- **No disk quota.** Nothing caps how much a script writes in the profile's folder, the same as v1.
  The copy home is capped (2,000 files, 1 GB).
- **The process.** `CreateProcessW` with `SECURITY_CAPABILITIES` (that one capability, no network
  capability) and a `HANDLE_LIST` of its two pipes and a QUERY-only handle to its job. It starts
  suspended and runs `-I -X utf8 -B`, with TEMP in the workspace's `.tmp`. The bootstrap checks the job
  through that handle (an AppContainer has its own object namespace, so it never looks the job up by
  name) and checks that its token is an AppContainer's (`TokenIsAppContainer`). Otherwise it stops
  with exit 3 before the script runs.
- **Wording.** A run in an AppContainer says "an AppContainer on this PC: no network and no access to
  your own files, with time and memory limits". It never says "files only in the exercise folder"
  while folders every AppContainer can read (below) are open. If Windows refuses a step before the script
  starts (an old Windows, a policy that blocks AppContainers, a runtime folder whose ACL can't be
  changed), the run uses the v1 learner process and its v1 wording, and `appcontainer.status()` says
  why.
- **Tests (Windows CI, `test_academy_appcontainer.py`).** A bare Python in the AppContainer, with no
  hook and no wrappers, can't:
  - read a file outside the workspace, the engine package or `grading/`, even through `CreateFileW`;
  - write outside the workspace;
  - connect to loopback or the internet;
  - open the engine's named pipe;
  - read the person's saved credential (`CredReadW`);
  - import the engine package or msal, or read the token cache in the data folder.

  The tests also check:
  - a run's files come home, but only from an empty job, and a refused copy leaves the workspace as
    it was;
  - the profile is deleted, and a crash's leftover profiles are swept while a fresh one is kept;
  - the grants are recorded, removed and made again;
  - the fallback works and gives its reason;
  - a v1 process told it's in an AppContainer stops.

## Python and Delta exercises (ACD-011)

`academy/pylab.py` is the `python_lab` and `delta_lab` adapter. An exercise's folder holds the
starter script (`starter: answer.py`) and the data files it reads (`files`); its grading folder holds
`solution.py` and at least two `wrong-*.py`. Grading copies only those listed files and the learner's
script into the workspace, runs the script with `sandbox.run`, and, once the process and its job have
ended, runs the checks in the engine on what is left:

| Check | Reads |
| --- | --- |
| `notebook_ran` | the run itself: it finished without an error (optional `prints`) |
| `artifact_present` | files and folders, through `workspace` |
| `config_matches` | a JSON file (`path`, `rules`) |
| `schema_matches`, `data_quality` | a parquet, CSV or JSON file loaded by the validators' locked DuckDB (a file it can't read fails, with the reader's message cut to 200 characters) |
| `delta_table` | the checked Delta log; no data file is opened |

A run that stops early (an error, the time or memory limit) is reported on its own, in words, and the
other checks are skipped. `exercises.problems()` refuses a Python exercise without a `.py` starter, a
`solution.py`, two wrong answers, plain file names in `files`, or with `uses` (a Learn SQL lab).
`exercises.self_test()` runs the reference and each wrong answer in a fresh workspace of its own.

## `pyspark_lab`: notebookutils and streaming (DP-700 E20, E26, E42)

A PySpark exercise's `spark` comes from the generated `kf_learner` package (`academy/learner_pkg.py`).
Besides Delta tables under `tables/`, it gives the answer what Fabric notebooks use for orchestration
and streaming, all inside the workspace and all in the v1 learner process (the shim uses delta-rs):

| Module | What the answer gets |
| --- | --- |
| `notebookutils_lab.py` | `notebookutils` (and `mssparkutils`): `notebook.run`, `exit`, `runMultiple`, `validateDAG` over the exercise's `notebooks/*.py` (Fabric's `.py` format; arguments set after the parameters cell, a run depth of 10); `fs` over `Files/` only, refusing links; `runtime.context`. Credentials, Key Vault, lakehouse items and mounts raise "isn't in an Academy exercise". |
| `pyspark_stream.py` | `spark.readStream` from a Delta table or a `Files/` folder (csv, json, parquet) and `df.writeStream` to a table, `foreachBatch` or the console, always as `availableNow`. `checkpointLocation` must be under `Files/`. |
| `pyspark_delta.py` | `delta.tables.DeltaTable`: `forName`, `merge` (run by delta-rs), `update`, `delete`, `history`. |
| `notebook_dag.py` | runMultiple's DAG rules, shared with the notebooks' own notebookutils, so the two can't drift. |

An exercise lists the notebooks (`notebooks`: `.py` files in its folder, copied to `notebooks/`) and
data files (`files`, copied to `Files/` or `Files/<files_folder>/`) the answer starts with; every run,
reference and hidden included, gets the same ones. `exercises.problems()` refuses a notebook that
isn't a plain `.py` name and a `files_folder` that isn't a plain folder path. A notebook another one
runs is the exercise's own file, run in the same learner process with the same limits, so a child
notebook has no more reach than the answer. What a pass shows stays honest: the stream ran as
`availableNow` on DuckDB's PySpark API and delta-rs, not on Spark.

## `pipeline_lab` (ACD-012)

`academy/pipelab.py`. The learner's answer is a pipeline file (`starter: pipeline.json`) or a
runMultiple DAG (`dag.json`) in the workspace, read with the workspace caps (4 MB, links refused) and
parsed as data. A pipeline runs in the engine on `orchestration/runner.py` with no notebook runner
and no lakehouse reader, waits that take no time, a 20-second run limit and at most 200 activities.
Only control-flow activities run (Set Variable, Append Variable, If Condition, Switch, ForEach,
Until, Wait, Fail, Filter, Execute/Invoke Pipeline); any other activity (Copy, Web, a notebook, a
script, a Lookup, an unknown type) runs only when the exercise gives a mock for it by name, and
otherwise the check fails in words before the run starts. Mocks, parameters and child pipelines come
from the exercise's own folder, never from the workspace, and child pipelines are held to the same
rule. Expressions are evaluated by the pipeline expression engine only (no Python eval). A mocked or
Inactive container runs none of its children, as in the runner, so its children need no mock.
Exercise authors keep every Until timeout under the 20-second lab limit, or the run stops on the lab
limit rather than on the timeout the exercise means to test.

| Check | Reads |
| --- | --- |
| `pipeline_outcome` | the run record: `status`, `activities`, `outputs`, `return_value` (validators) |
| `dag_matches` | the DAG, checked with notebookutils' own runMultiple rules (unknown keys, missing or circular dependencies), then `notebooks`, `exact`, `after` pairs and `max_concurrency`; no notebook runs |

An exercise's grading folder holds `solution.json` and at least two `wrong-*.json`.

## Delivery

1. **PR-E (ACD-004)** `academy/validators.py`: `schema_matches`, `data_quality`, `config_matches`,
   `artifact_present`, `delta_table`, `pipeline_outcome`, plus `academy/workspace.py` (safe paths
   and caps). No learner code runs. Tests: each validator passes a reference and fails two planted
   wrong answers with a named reason; link, junction, absolute Delta path and size-cap refusals.
2. **PR-F (ACD-005)** `academy/sandbox.py` + `academy/_bootstrap.py`: L1 to L3. Tests are escape
   attempts: import `fabric_desktop` or `msal`, Polars write outside or https read, path traversal, symlink, reading `grading/`, socket, env token, subprocess, fork bomb,
   memory and time limit, writes outside, Reset. Windows CI runs the Job Object tests.
3. **PR-I (ACD-011)** `python_lab`/`delta_lab` adapters and `notebook_ran`.
4. **PR-H (ACD-012)** `pipeline_lab` and runMultiple exercises.
5. **ACD-005b** AppContainer, if Security asks for it before v1, it goes before PR-I.

These are engine-only; the exercise format (ACD-002, lead thread) wires them in. Each PR gets a
Security CLEAR and a Second quality PASS before Release management merges it.
