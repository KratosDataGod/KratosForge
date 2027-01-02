# Development status

The state of development at the end of the last product management cycle. It's replaced each
cycle, and the history is in Git. The counts come from `python docs/product/tools/product_data.py summary`.

**Product check of 2027-01-02 11:42 UTC, main 2d6afe96.** Covers the PRs merged from #135 to #4265.

## Summary

- Morning check, 2027-01-02: 17 PRs merged after 1e3dfa2d. 1 was product data, and the other 16 were linked by title.
  PB-148 lineage from Unity Catalog and Snowflake is In progress, built on fakes only (#4246). Also: Snowflake Compute lists warehouses read only (#4197), Optimize lakehouses gained Check all and Upgrade (#4233), saved work accounts switch from the account menu (#4201), T-SQL JSON_MODIFY runs locally (#4257), Forge Blocks gained recipes and 17 blocks (#4250, #4245, #4234), and Academy gained DP-600 model exercises and Learn lessons (#4248, #4247).
- Evening check, 2027-01-01: 36 PRs merged after eee10d68. 3 were product data or operations, and the other 33 were linked by title.
  PB-115 Fabric Best Practice Analyzer live is Accepted with Documented Limitations (the product owner's card, 19:21Z): live run 3 passed 19 of 19 checks and returned 26 findings on a model the app built, and a rule semantic-link-labs fails on is listed as not evaluated (#4147). Also: Home has one main action (PB-113), Editions has View as, Compare and License (PB-142), notebooks run headless in CI (PB-145), T-SQL decimals past 38 digits are exact (PB-106), and Academy gained Databricks questions and capstones, DP-600 and DP-700 labs and offline certificates (PB-135, PB-128).
- Evening check, 2026-12-31: 13 PRs merged after 2845079c. 2 were product data or the weekly review, and the other 11 were linked by title.
  No backlog item changed state. One Monitor's build merged (PB-144): Monitor lists Databricks job runs and Lakeflow updates, and Snowflake tasks, dynamic tables and loads, read only; it needs a live read and acceptance. The SQL page runs on files on this PC with no sign-in (PB-140), rows can be edited in the result grid on a Fabric warehouse (PB-106), where-to-run advice sits beside Runs on (PB-104), and first-run copy leads with the next step (PB-113).
- Morning check, 2026-12-31: 25 PRs merged after 786b7fba. 2 were product data or the weekly review, and the other 23 were linked by title.
  Three gap items move to In progress as their builds merged: PB-149 Find across Databricks, Snowflake and Fabric (#4200), PB-150 Running now and Stop on a warehouse's Monitoring tab (#4140), and PB-151 query history and templates on the lakehouse SQL page (#4095, #4096). Each needs a live read and acceptance; a live stop on a warehouse needs its own card. Also: the Deploy tab in Source control (PB-041), the Metrics across models card (PB-110), Databricks Jobs writes with confirms (PB-140), Keep in Fabric for IT (PB-124), the licence issuer's sandbox adapter (PB-142), and more T-SQL and Spark SQL answers that match the platforms.
- Evening check, 2026-12-30: 45 PRs merged after 2cd67587. 5 were product data or docs, and the other 40 were linked by title.
  PB-152 moves to In progress as its build merged: the SQL page's Profile tab for Databricks and Snowflake runs (#4181). PB-145 stage 2 merged (#4162). Every feature moved out of Preview (#4178), so verification and the Stable gate's live journeys now mark what is unproven. Warehouse SQL and Monitoring tokens come through the Azure CLI sign-in app (#4100), T-SQL arithmetic types no longer give silent wrong answers (PB-106), and IT gets policies for admin writes, sign-in and audit actions (PB-124). Five write features passed their automated steps live (verify-ga-writes runs bc3a35abe9 and 6f4668d992) and stay Partially Verified until their by-hand checks are done.
- Evening check, 2026-12-28: 46 PRs merged after 5f1caa06. 1 was product data, and the other 45 were linked by title.
  No backlog item changed state. The read-only grants review for Unity Catalog and Snowflake (PB-146, Preview) and stage 1 of project checks in a team's CI (PB-145) merged; both need a live check before acceptance. The SQL editor gained a Create tile, a Stop window fix and a native command inventory (PB-140); HASHBYTES now runs locally, one of PB-020's recorded limits (PB-106); DP-600 questions and exercises (PB-128), the Forge Blocks engine (PB-123) and new-user walkthrough fixes (PB-113) landed. PB-115's two live best practices runs on a throwaway model both stopped inside semantic-link-labs on an unrefreshed model, and a further run follows #4147. Fourteen features passed their automated steps live (verify-next20 runs 942b1e3d00 and 98d76a7b69) and stay Partially Verified until their by-hand checks are done.
- Backlog update, 2026-12-27 (no merges since 5f1caa06): PB-020 Local Warehouse simulation is accepted with documented limitations (the product owner's card, 12:35Z): set-based warehouse T-SQL now runs on this PC in a local data project; procedural T-SQL is split out as PB-153 (Proposed). PB-002 and PB-052 are owned by the PC live test lane, and the seven tier-1 live journeys are now the Stable release gate.
- Evening check, 2026-12-21: 15 PRs merged after 9df5898b, all linked by title.
  PB-144 moves to In progress as its build opened (#4105, Preview), out of draft on the product owner's card. The SQL page now runs reads on Databricks SQL and Snowflake warehouses (PB-140, Preview). More Spark and T-SQL answers match the platforms (PB-103, PB-106), incident checks read each table's own runs (PB-105), and lineage holds back sends while IT's host list can't be read (PB-081).
- Morning check, 2026-12-21: 2 PRs merged after f1ad9e11, both linked by title.
  Two items moved to In progress as their builds opened: PB-145 project checks in a team's CI (#4093) and PB-146 the read-only grants review (#4092). The product owner's cards are recorded on PB-147 to PB-152: PB-147, PB-148 and PB-152 to plan and build, PB-151 to build, and PB-149 and PB-150 for a mockup only. More Spark typing matches Databricks, and pmod rewrites grow linearly on DuckDB 2.0 (PB-140).
- Evening check, 2026-12-20: 11 PRs merged after c3804c5a. 1 was product data, and the other 10 were linked by title.
  No backlog item changed state. Five new Proposed items from a capability gap review (#4065): PB-145 project checks in a team's CI (P1), PB-144 one Monitor across platforms, PB-146 access review across Databricks and Snowflake, PB-143 Snowflake plan and deploy (P2), and PB-147 stateful streaming on this PC (P3); each needs the product owner's card. More T-SQL, Spark and Databricks SQL answers match the platforms (PB-106, PB-103, PB-140), DP-600 gains questions (PB-128), and policy audit records name the settings they leave out (PB-124).
- Morning check, 2026-12-20: 24 PRs merged after 8d77c92e. 3 were product data or docs, and the other 21 were linked by title.
  No backlog item changed state. Lineage records each catalog send in the audit trail and follows IT's catalog and host lists (PB-081). More T-SQL answers match SQL Server (PB-106), more Spark and Databricks checks behave as Spark (PB-103, PB-140), and Snowflake arrays and INSERT OVERWRITE run locally (PB-140). Academy exercises gain standard fields and DAX, KQL and TMDL snippets (PB-128). The docs now present KratosForge as working alongside Fabric, Databricks and Snowflake (#4025, #4043).
- Evening check, 2026-12-19 (main was unchanged from 12-17 23:42 to 12-19 11:42): 7 PRs merged after 4184072d. 2 were product data, and the other 5 were linked by title.
  No backlog item changed state. All five are tests and hardening (PB-101): browser tests for untested UI lines, tests and mutation batches for the FLOAT and interval rewrites, and the picomatch audit exception renewed to 2027-01-17. The product docs now describe Fabric, Databricks and Snowflake as platforms KratosForge works with (#4027).
- Morning check, 2026-12-17: 3 PRs merged after c31b8fb6. 1 was product data, and the other 2 were linked by title.
  No backlog item changed state. A FLOAT now compares as a DOUBLE in CASE, decode, IN, nullif, array_contains and set-operation subqueries (PB-140).
- Evening check, 2026-12-16: 9 PRs merged after 780f9a18. 1 was product data, and the other 8 were linked by title.
  No backlog item changed state. Five Databricks/Spark typing fixes (FLOAT, intervals, date arrays, ANSI) go to PB-140; the notebook debugger sends a step key pressed during an Evaluate (PB-085); the Academy sandbox fits E80 under its memory limit (PB-128); a debugger browser test waits for the Evaluate reply (PB-101).
- Morning check, 2026-12-16: 10 PRs merged after 3b3c2bf9. 1 was product data, and the other 9 were linked by title.
  No backlog item changed state. Seven more Databricks/Spark fixes (boolean casts, map and array lambdas, array_remove of NULL, next_day) go to PB-140; Preview uploads are retried one by one and at-scale tool calls are timed by CPU (PB-101).
- Evening check, 2026-12-15: 10 PRs merged after 7daff588. 1 was product data, and the other 9 were linked by title.
  No backlog item changed state. Six more Databricks/Spark fixes (to_json, make_date, explode_outer, and values inside a struct or map cast to text) go to PB-140; test hygiene and the MSI lifecycle check's exit code go to PB-101.
- Morning check, 2026-12-15: 20 PRs merged after bad58eec. 1 was product data, and the other 19 were linked by title.
  No backlog item changed state. Grouping, totals, date parts and the current time give Fabric's answer locally (PB-106); Optimize shows a neutral Skipped state (PB-104); Settings warns when the SQL temp folder is not on a fixed local drive and three more policy settings are admin-only (PB-124); six more Databricks array and map fixes (PB-140); engine tests now run in balanced halves (PB-101).
- Evening check, 2026-12-14 (the morning check found main unchanged): 24 PRs merged after 99893e08. 2 were product data and the weekly review, and the other 22 were linked by title.
  No backlog item changed state. The generated Direct Lake model now marks each dimension's surrogate key as its key column (#3969). PB-041's read-only live check on kf_tenant_test (passed 10 Dec, nothing written) and PB-115's live run of 14 Dec are recorded: 17 of 18 checks passed, and the BPA step waits on a semantic model in the test workspace. Also Spark windows and percentile refusals, Databricks map and sequence fixes, T-SQL window checks, the retention floor and Optimize's Skipped state.
- Evening check, 2026-12-13: 15 PRs merged after a5492131. 1 was product data, and the other 14 were linked by title.
  No backlog item changed state. A commercial readiness evidence report landed (PB-142), more Databricks/Spark edge
  cases answer as Spark (PB-140), and the Spark 3.5.5 differential was recaptured twice (PB-103).
- Morning check, 2026-12-13: 2 PRs merged after 44fd4347, both Databricks/Spark parity (PB-140): window frames the
  wrong way round (#3924) and element_at under ANSI (#3925). No backlog item changed state.
- Evening check, 2026-12-12: 22 PRs merged after b5de4a5f. 1 was product data, and the other 21 were linked by title.
  New PB-142 records the commercialization program Chris started on 2026-12-11 (catalog, editions and entitlements,
  Community Preview with nothing gated; #3880, #3899). OpenLineage events can go to a catalog address (PB-081, Preview),
  more Databricks/Spark MAP and array forms answer as Spark (PB-140), and a Spark 3.5.3 query corpus tests windows,
  GROUP BY and ORDER BY (PB-103). No other item changed state.
- Morning check, 2026-12-12: 15 PRs merged after 56edebf6. 14 were linked by title; the commercial catalog (#3880,
  WR-900 to WR-903, Community Preview with nothing gated) has no backlog item yet. No backlog item changed state.
  Deployment preview names files it can't read (PB-041), a V-Order footer is read once (PB-104), Spark SQL is tested
  differentially against Spark 3.5.5 (PB-103), and deltalake 1.7 is allowed and tested in CI (PB-101).
- Evening check, 2026-12-11: 15 PRs merged after 7ed22afc. 1 was product data, and the other 14 were linked by title.
  No backlog item changed state. Six features now have inventory rows of their own (WR-904), each with its tests run
  here: Academy (FEAT-DEV-05), Ranks (FEAT-DEV-06), App Studio (FEAT-FAB-14), Fabric Excellence Assessment
  (FEAT-ADM-12), Enterprise Savings Intelligence (FEAT-ADM-13, Partially Implemented: the ledger has no screen) and
  semantic model analysis (FEAT-META-20, engine only). Merges: Databricks MAP and window fixes (PB-140), T-SQL
  datetimeoffset and the Warehouse sign-in app message (PB-106), Restart sees the attached lakehouse and Monitor never
  shows a negative time (PB-101).
- Morning check, 2026-12-11: 5 PRs merged after 6cd02f86, all linked by title. No backlog item changed state.
  FORMAT 'P', negative 'C', negative zero and TRY_PARSE now match Fabric (PB-106). Databricks median and percentile of
  DISTINCT values run, and zip_with and array_sort comparators count nesting correctly (PB-140). A SQL translator sweep
  writes Spark decimals, intervals, doubles and arrays as text the way Spark 3.5 does (PB-120).
- Evening check, 2026-12-10: 10 PRs merged after 1af5fa7e. 1 was product data, and the other 9 were linked by title.
  No backlog item changed state. Local T-SQL numbers 14 more common mistakes and stops on query shapes a Fabric
  Warehouse refuses, and a divide by zero stops a warehouse batch as the 12-07 live run found (PB-106). Databricks
  VARIANT percentiles stop by name and more array index paths are fixed (PB-140). A SQL translator sweep makes Spark
  arrays, structs and maps compare as Spark 3.5 (PB-120).
- Morning check, 2026-12-10: 13 PRs merged after 5957f56e. 1 was product data, and the other 12 were linked by title.
  Side by side now runs only the TPC-H benchmark, with Prove checking notebooks (#3728), so PB-076 moves to In review.
  Deployment preview reads a Fabric Git folder with parameter.yml and compares it with the workspace (#3838, #3843), so
  PB-041 moves to In progress; its live read on kf_tenant_test still needs Chris's go. Also Databricks/Spark array and
  Snowflake lambda fixes (PB-140), twelve more local T-SQL answers and ISNUMERIC (PB-106), Depends on… (PB-085) and
  F.percentile (PB-103).
- Evening check, 2026-12-09: 2 PRs merged after 2251880d. 1 was product data, and the other was a SQL translator sweep
  (#3827). Chris accepted DP-700 offline practice (PB-128) with documented limits by card tap at 21:06Z: there are no
  Fabric-verified checks and no local KQL engine. The PB-128 review records both. PB-128 stays Accepted.
- Morning check, 2026-12-09: 8 PRs merged after aff1deb3. 1 was product data, and the other 7 were linked. Every
  reviewed DP-700 exercise is now live, so Academy Practice lists all 102 (#3822). DATE_BUCKET runs on the local engine
  (#3746), and the main window saves the open notebook before it closes (#3825). No item changed state.
- Evening check, 2026-12-08: 24 PRs merged after c4b71696. 1 was product data, and the other 23 were linked. PB-060
  moved to In progress on Chris's 12-03 go: KratosForge now scans an entity for sensitive columns and carries
  classification to data products (#3777, #3778). PB-034 moved to In progress on the same go: New notebook from this
  table opens the wizard on the table's templates (#3808). Academy added 40 DP-700 practice questions in four new types (#3804),
  and a priority main fix lets the Academy sandbox start on Windows when Pillow can't be read (#3805). Two SQL translator
  sweeps landed (#3802, #3818).
- Morning check, 2026-12-08: 27 PRs merged after bf801dd7. 4 were product data, weekly review or docs, and the other 23
  were linked. The PB-052 live harness now checks the caller, concurrent keys, join and domain import, and retries
  UDF_Platform 500s (#3695, #3784). App Studio can ask for a change to a Fabric App (#3703). Promote finds the caller's
  role in a new session (#3773), and no page shows null or undefined as text (#3789). No item changed state.
- Evening check, 2026-12-07: 35 PRs merged after 40082b8f. 1 was product data, and the other 34 were linked. Local
  Spark now matches Spark on decimal division, integer casts, -0.0 in nested keys and MERGE on one table version, and
  Delta reads match on deltalake 1.6 and 1.7 (#3696, #3741, #3749, #3763, #3768, PB-103). App Studio deploys a Fabric
  App once the workspace name is typed (#3697). The Excellence Assessment ranks workspaces by assured score (#3719).
  SQL translator sweeps WR-278, WR-280 and WR-283 landed (#3731, #3753). No item changed state.
- Morning check, 2026-12-07: 29 PRs merged after 5d5a87c0. 1 was product data, and the other 28 were linked. PB-085
  moved to In progress on Chris's 12-03 go: notebook cells now go stale when a table they read gets a new version
  (#3726). The Excellence Assessment verifies remediation with billed savings only (#3723), table maintenance waits
  for a running job (#3738), SQL translator sweep WR-281 covers T-SQL windows and paging (#3729), and ISDATE runs
  locally (#3658). The rest was hardening, fuzzing and tests under PB-101.
- Weekend checks, 2026-12-06 (morning run missed, folded into the evening run): 37 PRs merged after d126dc08. 1 was
  product data, and the other 36 were linked. The Excellence Assessment gained change-based reassessment, a planning
  handoff and an Academy lesson map (#3686, #3699, #3709). Academy added a study planner (#3666). SQL translator sweeps
  WR-275, WR-277 and WR-279 landed (#3644, #3647, #3711), table maintenance keeps a table's own retention (#3708), and
  Settings and the CLI save the same support bundle (#3714, PB-062). The rest was hardening, fuzzing and mutation
  scores under PB-101. No item changed state.
- Evening check, 2026-12-05: 30 PRs merged after 542d5a41 once the App Studio pause lifted, all linked. App Studio
  connects an AI from provider tiles and starts a new Fabric App with its own Node.js (#3675, #3676). Academy published
  DP-700 batch 1, fifteen SQL exercises that run on this PC (#3671). The approved lanes are landing: central platform
  dry run with Fabric faked (#3662, PB-052), Narrator checklist rows checked from the accessibility tree (#3650, #3672,
  PB-063), local T-SQL date parts (#3649, PB-106) and Spark decimal and interval answers (#3656, #3660). Databricks
  Compute view and Lakeflow update arrived in Preview (#3634, #3651). No item changed state.
- Evening check, 2026-12-04: 1 PR merged after afdd92f3 while other lanes paused for the App Studio demo. App Studio
  now opens, checks and dry-runs a Fabric App project (#3673, WR-772, WR-773, WR-775, PB-127). No item changed state.
- Morning check, 2026-12-04: 15 PRs merged after aa25ca38. 1 was product data, and the other 14 were linked.
  Academy gained a spaced review engine, planned DP-600, PL-300 and DP-900 packs hidden from learners, and exams that
  count toward Readiness (#3612, #3614, #3617, PB-128). App Studio has a program plan and reads a Rayfin project into
  an app manifest in the engine (#3652, #3654, PB-127). Local Spark matches Spark on decimal median and percentile and
  on chained named windows (#3609, #3615). No item changed state.
- Evening check, 2026-12-03: 19 PRs merged after be20c203. 1 was product data, and the other 18 were linked.
  Databricks now stops by name on sets, ordering and nested VARIANTs, and a column declared VARIANT counts as one
  (#3594, #3602, #3607, #3610). Local Spark binds window keys and named windows with ANSI casts on DuckDB 2 (#3593,
  #3606, #3608) and casts nested types to string as Spark does (#3600). The Academy program plan landed as docs
  (#3613, PB-128). Six platform and test fixes went under PB-101. No item changed state.
- Morning check, 2026-12-03: 14 PRs merged after 9ef36fe6. 1 was product data, and the other 13 were linked. Most
  were VARIANT parity: Snowflake sorts and flattens VARIANT values as Snowflake does, and Databricks refuses grouping or
  comparing a VARIANT by name (#3579, #3580, #3582, #3585, #3587, #3590, #3592;
  WR-334b to WR-341). Local Spark writes decimal text as Spark does in
  concat, casts and nested values (#3583, #3584, #3588), and change impact reads each check once (#3591). No item
  changed state.
- Evening check, 2026-12-02: 9 PRs merged after d5980e9d. 1 was product data, and the other 8 were linked. Local
  Spark reads and writes decimal text as Spark does (#3570, #3571), and VARIANT comparison and ordering match Snowflake
  and Databricks (#3573, #3575). The rest was test and CI hardening, including separate sqlglot-range and next-DuckDB
  CI jobs (#3577). No item changed state.
- Morning check, 2026-12-02: 13 PRs merged after e19d5e2d. 1 was product data, and the other 12 were linked. The
  new parity screens got keyboard focus and announced evidence (#3563) and Narrator checklist rows (#3562). More
  Snowflake functions run as in Snowflake (#3557, #3568), and local Spark matches Spark 3.5 for ceil, floor, explain,
  csv nullValue and applyInPandas (#3559, #3565, #3569). No item changed state.
- Evening check, 2026-12-01: 26 PRs merged after ef315da8. 1 was product data, and the other 25 were linked. Settings
  > Connections > Check (#3537, PAR-003) and Workspaces > Databricks > Catalog (#3543, DBX-002) shipped in Preview, and
  the engine lists Databricks clusters and SQL warehouses with a Databricks Connect verdict (#3515, DBX-005). The
  Platform parity page gained its Preview-exit tests (#3540). Local DuckDB runs now size their memory limit from free
  memory and spill outside OneDrive (#3521). Databricks and Snowflake SQL functions marked Differs or Not checked now
  match or are refused by name (#3544, #3545, #3556). No item changed state.
- Morning check, 2026-12-01: 37 PRs merged after ba0bcac7. 3 were product data or docs, and the other 34 were
  linked. The mobile companion PoC merged behind its developer flag (#3491): pairing, the LAN listener and relay, the
  Settings tab and the phone screens, with no cloud resources. Enterprise hardening WR-420 to WR-428 have all merged,
  so PB-124's remaining EA work is EA-024 (the rollback check script from #3502, run on Chris's PC) and EA-030 (the
  Narrator pass). Settings > Platform parity shipped in Preview from the approved mockup (#3532, PAR-004), and the
  Databricks engine can list Unity Catalog objects and validate, create and start jobs (#3499, #3513). Notebook
  command-mode keys can be rebound (#3511). No item changed state.
- Evening check, 2026-11-30: 15 PRs merged after e034465c. 2 were product data or the weekly review, and the other 13
  were linked. Secret values show masked in every view (#3485, WR-422), and logs and receipts mask remembered secrets in
  long lines and encoded forms (#3486, WR-424). EA-016 closed as a documented limitation (#3484). The accessibility audit
  now opens every tab and sub-tab (#3439), and the Narrator checklist has a table per rail page (#3488), so PB-063 waits
  only on the Windows Narrator pass. PAR-005 gives one registry answer for where an action can run (#3493, library
  only). FEAT-AUTH-01 now cites the continuous access evaluation code and tests (#2417). No item changed state.
- Morning check, 2026-11-30: 18 PRs merged after c8511f1b. 1 was product data, and the other 17 were linked. Parity
  cases now run read-only on Snowflake and Databricks SQL warehouses (#3479, PAR-002), Snowflake stages and COPY INTO
  are checked on this PC (#3476, SF-009), and Snowflake shows in Workspaces, Monitor and Optimize > Cost (#3471), all in
  Preview under PB-140. Sign-in handles continuous access evaluation behind Preview (#2417). Profile > Ranks shows
  tiers, shields and the next step (#2245), and the Best practices card can be shared with a team (#3475, Preview).
  Notebook code cells underline undefined names (#3463), and Markdown cells take pasted images (#3462). The OSSIE metric
  registry engine slice merged (#3442). No item changed state.
- Evening check, 2026-11-29: 23 PRs merged after 26c78c04. 1 was product data, and the other 22 were linked. Guest
  accounts can sign in to the organization that invited them (#2419, Preview), and sign_in_tenant is in LOOSENING, so
  the limit recorded when PB-061 was accepted is now met. Notebooks gained a Format button on each code cell and
  %%tsql formatting (#2578, FEAT-NB-20), and N23 and N49 had their Preview-exit work (#3457). MERGE works on
  deletion-vector and column-mapped tables (PB-015). Snowflake tasks, streams and dynamic tables can be checked on this
  PC (SF-008, Preview, PB-140). No item changed state.
- Morning check, 2026-11-29: 31 PRs merged after 42631cfc. 2 were product data (#3403) and the first mobile companion
  story (MC-001), and the other 29 were linked. New PB-141 (In progress, P3) and FEAT-EXT-07 record the mobile companion PoC,
  which Chris approved by card on 2026-11-28 at $0, with MC-001 (#3408) as its first story. Home has one status strip and Getting
  started folds away once you have a notebook (PB-102). Notebook cells gained multiple cursors and Scroll output
  (PB-103). Windows hardening rounds 7 and 8 and a wider fuzz landed (PB-124). The KratosForge Environment gained its
  export configuration engine (PB-139), and Academy gained the Readiness dashboard (PB-128). No item changed state.
- Evening check, 2026-11-28: 11 PRs merged after be5ef815. 1 was a docs check of editor parity, and the other 10 were
  linked. The debugger change reverted on 11-27 is back with its fix (#3412, PB-103). A person's own settings can never
  loosen an organization's policy (WR-421, PB-124). Excellence findings show change templates as proposals, and trends
  across snapshots are in the engine (PB-138). Skill trees zoom, pan and fit (PB-134). No item changed state.
- Morning check, 2026-11-28: 3 PRs merged after f679a9ca, all linked. The KratosForge Environment's Adopt step links
  the Prod Platform database, and the CP-012 live-run runbook and the CP-015 inventory engine landed (PB-139). A model's
  last best-practice check now appears in Optimize > Opportunities (PB-115). No item changed state.
- Evening check, 2026-11-27: 22 PRs merged after 3b422564, all linked. Five Previews shipped from approved work: the
  SLA report under Reports (PB-105), Compare data on the SQL page (S34, PB-106), sharing an Optimize assessment
  (OE-004, PB-104), comparing one workload's cost across Fabric, Databricks and Snowflake (PB-137), and Snowflake
  warehouse credits (SF-006, engine only, PB-140). Academy gained eight exercises and a diagnostic from Home (PB-128).
  Role filters and members are withheld from the AI tools' Ossie export (PB-110). No item changed state.
- Morning check, 2026-11-27: 32 PRs merged after 7b43ff88. 1 was the mobile companion docs, and the other 31 were
  linked. On this PC only one OPTIMIZE, VACUUM or RESTORE of a table runs at a time, so overlapping compactions no
  longer double rows, and time travel survives Delta log cleanup (PB-099). Snowflake gained object listing, query
  history and a simulated Snowpark on this PC, all in Preview (SF-004, 005 and 007, PB-140). The accessibility audit
  now checks every tab of every rail page (PB-063). One debugger hardening change (#3357) was reverted by #3395 after
  intermittent browser test failures on main. No item changed state.
- Evening check, 2026-11-26: 8 PRs merged after 046f9d3e. 1 was product data, and the other 7 were linked. Cell code
  can no longer read the app's request stream (hardening round 9, PB-103). A T-SQL MERGE INSERT with no VALUES is
  refused (PB-106). Three-platform parity gained 21 cases, including expected errors (PAR-002, PB-140). The support
  bundle is listed as saved from Settings (PB-062). No item changed state.
- Morning check, 2026-11-26: 7 PRs merged after 9ea9dfde. 1 was product data, and the other 6 were linked. Ossie
  work dominated (PB-110). The Direct Lake model builder now writes through the one TMDL writer (OSSIE-007a), and
  Ossie gained a fixture corpus, a converter-upgrade check, large-model scale tests, stricter writers and speed-ups.
  The SQL translator matches substring edges and sub-second timestamps across T-SQL, Spark and Snowflake (#3238,
  PB-120). No item changed state.
- Evening check, 2026-11-25: 15 PRs merged after b4bc548d. 2 were product data, and the other 13 were linked.
  Direct Lake fallback risk shipped in Preview with one verdict per model, a growth forecast and a SKU what-if
  (#3343, PB-110), and Ossie gained a compatibility matrix and a Snowflake export profile (engine only). Notebooks
  gained Present mode (N49, #3338, Preview) and a measured budget for 2,000-cell notebooks (WR-134, PB-103). The
  local API takes the caller's address from the socket only (#3342, PB-095). No item changed state.
- Morning check, 2026-11-25: 11 PRs merged after 84a36dd6, all linked. Databricks Unity Catalog volumes work on this
  PC with a Volumes screen (#3323, Preview, PB-120), and Markdown cells have a toolbar and preview (N23, #3329,
  Preview, PB-103). Command-line restore is audited (WR-418, PB-124). Five test-stability PRs landed, and no test
  reaches the network (#3311, PB-101). No item changed state.
- Evening check, 2026-11-24: 30 PRs merged after a73ebb71. 3 were product data and a docs accuracy sweep, and the
  other 27 were linked. A failed critical control now caps the Excellence rating below Exemplary (#3305, PB-138), and
  Warehouse controls joined it (FEA-303). Command-line pipeline runs go through the audited, fail-closed call (WR-416)
  and governance errors name the setting (WR-414, PB-124). A Databricks Asset Bundle can be checked on this PC
  (WR-321, Preview, PB-120). Notebooks merge by cell across VS Code and the app (#3306, Preview, PB-109), and class
  achievement cards sit above the skill trees (#3277, Preview, PB-134). No item changed state.
- Morning check, 2026-11-24: 38 PRs merged after 293fb38d. 3 were the weekly review, docs audit 26 and a docs
  accuracy sweep, and the other 35 were linked. Every Prod, approve, confirm and typed-name action is now proven to
  fail closed (WR-410), and delete-my-data is proven to remove every inventoried store (WR-412, PB-124). Academy
  practice exams gained new question types with partial credit (PB-128). The Excellence Assessment records accepted
  risks and exceptions (FEA-404, PB-138). Browser tests now cover 77 pages and panels. No item changed state.
- Evening check, 2026-11-23: 16 PRs merged after 0fdeb4d7. 1 was a product data PR, and the other 15 were linked.
  The semantic model Best practices check card shipped in Preview from the approved mockup (#3210, PB-115). Databricks
  SQL cells on this PC read Unity Catalog names (WR-316, PB-120). Parity cases now have a local runner and run records
  (PAR-002, PB-140). Regular expressions answer as each platform does or stop by name (WR-257). No item changed state.
- Check, 2026-11-23 (main didn't move between 11-20 and 11-23, so the weekend checks had nothing to refresh): 42
  PRs merged after ea988e99. 2 were product data and docs PRs, and the other 40 were linked. PB-115 moved to In
  progress: the live test can run the semantic model best practices check (#2913), and the product owner typed 'yes, run
  it' for the live run on 11-20; it waits on his Allow on his PC. Profile > Skill trees shows the developer classes as talent trees in Preview (#2955,
  PB-134). A read-only Snowflake SQL warehouse engine is in Preview (SF-003, PB-140). Every notebook cell write path
  now waits for a Prod workspace's name (WR-131, PB-124).
- Evening check, 2026-11-20: 23 PRs merged after bdb6f251. 2 were product data and docs audit PRs, and the other 21
  were linked. Settings > Environment shows the KratosForge Environment with Upgrade's plan and confirm (CP-010), and
  the environment's own cost is kept apart from savings (CP-011, PB-139). Each table can choose its Delta features at
  publish, with a typed confirm when a reader can't read them (PB-099). Semantic parity levels and Fabric Semantic
  View files landed (PB-110). Property tests show savings and the optimizer never invent a saving. Docs audit 25
  merged with a checker that runs the docs' examples (#3142). No item changed state.
- Morning check, 2026-11-20: 32 PRs merged after 75bf5b39. 1 was a product data PR, and the other 31 were linked.
  A new program has an item: PB-140 Three-platform parity (Phase 0 assessment and scored backlog in #3112; Snowflake
  key-pair and PAT sign-in in Preview, #3113; computed P3, In progress). The central control plane (PB-139) landed
  CP-001 to CP-009 in the engine. Promote, rollback, restore and Save as table in a Prod workspace now wait for its
  typed name (PB-124). Lineage exports OpenLineage run events in Preview (PB-081, #2949).
- Evening check, 2026-11-19: 40 PRs merged after 1719d5db. 2 were product data and docs audit PRs, and the other 38
  were linked. A new program has an item: PB-139 Central control plane, the KratosForge Environment (Phase 0 plan,
  decisions and stories CP-001 to CP-017 merged in #3109; computed P3, In progress). Every Prod write path is listed
  with its guard and two gaps are closed (#3100, PB-124). Silent wrong answers in double rounding and text-to-number
  comparisons are fixed across Spark, T-SQL and Snowflake (#3101). The Excellence Assessment added capacity and
  semantic model controls (PB-138), and docs audit 24 merged (#3014).
- Morning check, 2026-11-19: 39 PRs merged after ad1ac4cf. 1 was a product data PR, and the other 38 were linked.
  The Excellence scorecard is on Optimize > Assessment in Preview (FEA-109, PB-138), with notebook and pipeline
  controls. A semantic model card saves an Ossie file as TMDL with a Round-trip check (PB-110 slice 3). Optimize asks
  first on a capacity warning, and Prod schedules write their started line before they run (PB-124). Fuzzing, coverage
  and mutation batches 94 to 148 hardened the engine (PB-101). No item changed state.
- Evening check, 2026-11-18: 50 PRs merged after 7be2906d. 4 were product data and work queue PRs, and the other 46
  were linked. Writes to Delta tables now use deletion vectors and column mapping by default (PB-099, #2971), as the
  product owner asked. Savings Intelligence added sync states, period figures and pricing scenarios (PB-137), and the
  Excellence Assessment its first controls (PB-138), all engine only. Spark SQL on this PC matches Spark 3.5 for JSON,
  hashing and the session time zone (PB-103). The mastery engine (#2206, PB-134) and the Ossie to TMDL save (#2910,
  PB-110) merged, and an accessibility audit covered every page (#3016). No item changed state.
- Acceptance, 2026-11-18: the product owner accepted PB-061 (missing policy keys) with documented limitations on
  the decision card at 12:55 UTC. The Group Policy templates haven't been applied from a live domain or Intune yet, and
  the sign-in tenant key (#2419) joins the trust-widening list when it lands.
- Morning check, 2026-11-18: 52 PRs merged after 8838a247. 5 were product data, docs audit and plan PRs, and the
  other 47 were linked. Two new programs have items: PB-137 Enterprise Savings Intelligence (plan #2940; schema v2 and
  the attribution waterfall engine merged) and PB-138 Fabric Excellence Assessment (plan #2939; the assessment engine
  merged). Group Policy ADMX templates (#2258) closed the last missing key, so PB-061 is now In review: its implementation review recommends Accept with documented limitations
  (the Group Policy templates haven't been applied from a live domain). Run 11's
  live check fed local T-SQL a warehouse's answers (PB-002). Data health watches table freshness, volume and schema
  and can open an incident (PB-105). Notebook cells now wait for a Prod workspace's typed name, and CSV exports guard
  against formula cells, as the product owner chose on 2026-11-17.
- Evening check, 2026-11-17: 45 PRs merged after 80cebf61. 1 was a product data PR, and the other 44 were linked.
  Spark on this PC now gives Spark's answers for strings, regular expressions, aggregates, arrays, maps, generators and
  window functions, and casts as Spark's ANSI-off setting does (PB-103). Local T-SQL refuses COPY INTO, BULK INSERT and
  OPENROWSET by name and matches a warehouse's data types, procedures and table-valued forms (PB-106). Untested
  Fabric writes are tagged Preview and every Fabric write is guarded (PB-124), and FOR TIMESTAMP AS OF reads local
  Delta tables as they were (PB-099). No item changed status in these merges.
- PB-136 accepted, 2026-11-17: Chris chose 'Accept with limits'. Notebooks run in a process of their own by default;
  the trial gaps (a per-user 3.12 venv, the two #2601 fixes on his PC, a live tenant) stay listed as limits.
- Morning check, 2026-11-17: 47 PRs merged after 58a112e4. 3 were product data, docs audit and work queue PRs, and
  the other 44 were linked. The SQL page gained several statements per run, query parameters, .sql files, result
  history and a table diagram (Preview), and its result grid can sort, filter, select, copy and arrange columns.
  Local T-SQL now matches a Fabric Warehouse, or refuses by name, for collation, percentiles, MERGE, scripts, names,
  SET options and JSON functions (PB-106). Notebooks gained Open as report and a Scratch console (Preview) and the
  same result table tools (PB-103). Databricks and Snowflake function checks moved on (PB-120), names and ids are
  checked whole (PB-124), and the Monitor run banner is back (PB-102). No item changed status.
- Evening check, 2026-11-16: 44 PRs merged after 7bd752a5. 3 were product data, work queue and weekly review PRs,
  and the other 41 were linked. Local T-SQL now matches a Fabric Warehouse at its edges for dates, arithmetic,
  conversion and decimals, a warehouse script in BEGIN TRAN ... COMMIT runs as one transaction, and the editor gained
  word wrap, font size and Vim settings (Preview) (PB-106). Spark on this PC cleared the last Fails rows of the
  DataFrame API list and writes files as folders of part files (PB-103). Every SQLite store now commits durably
  through one helper (PB-124), and every Fabric and OneLake write is tested failing (PB-101). No item changed status.
- Morning check, 2026-11-16: 36 PRs merged after a13d0a0f. 2 were product data and docs audit PRs, and the other
  34 were linked. Local data gained a Delta reader matrix for the Fabric-safe profile, and a table outside it now names
  the feature and the readers it would break (PB-099). App Studio checks PBIR page ids as folder-safe names (PB-127).
  Most of the rest was test work: mutation batches 39 to 54, shell code split out for tests, and Windows tests for
  signature, policy, engine folder and disk checks (PB-101). No item changed status.
- Evening check, 2026-11-15 (run 01:03 on 11-16): 22 PRs merged after b76c42d2. 1 was a product data PR, and the
  other 21 were linked. Cancel now resends its interrupt when a cell missed it and keeps writes that were in flight
  (PB-103). The SQL check splits on GO only on its own line and points at the failing token (PB-106). Home's banner
  art and progress panel are back (PB-102). The shell gained tests and Windows coverage, and mutation testing batches
  32 to 38 landed (PB-101). No item changed status.
- Morning check, 2026-11-15: 22 PRs merged after 7178e900. 1 was a product data PR, and the other 21 were linked.
  Databricks parity moved on: Databricks SQL cells read widgets, parse_json keeps decimals of up to 38 digits, and
  concat writes timestamps and doubles as Spark does (PB-120). Three correctness fixes landed (PB-124), Spark decimals
  find mixed-case names (PB-103), and mutation testing batches 20 to 31 landed (PB-101). No item changed status.
- Evening check, 2026-11-14: 27 PRs merged after 2dc0bc43. 3 were product data, docs audit or operations PRs, and the
  other 24 were linked. Notebook Spark on this PC (Preview) gained Python UDFs, mapInPandas and applyInPandas,
  spark.catalog listings, dynamic partition overwrite, MERGE with schema evolution, OPTIMIZE, VACUUM and RESTORE, and
  notebookutils.lakehouse.loadTable; notebooks also gained go to definition, find references and rename across cells
  (PB-103). The SQL editor gained bookmarks (PB-106). Base64 from the app is decoded strictly everywhere (PB-124), and
  mutation testing batches 11 to 19 landed (PB-101). No item changed status.
- Morning check, 2026-11-14: 9 PRs merged after af7d786b. 1 was a product data PR, and the other 8 were linked. The
  SQL page shows Plan and Profile for lakehouse queries (Preview), copies results as CSV, JSON or INSERT statements,
  and F12 finds the table under the cursor (PB-106). Notebook templates for Silver and Gold tables landed (PB-103),
  and the skin look series finished with real previews on each skin card (PB-102, Preview). No item changed state;
  PB-136's acceptance waits on the product owner.
- Evening check, 2026-11-13: 38 PRs merged after 6cab0dc3. 3 were product data and operations PRs, and the other 35
  were linked. Notebooks now run in a process of their own by default (PB-136, now In review: the Windows trial on
  Python 3.12 passed in every area). Settings has a color mode IT can set, and audit trails and receipts take an IT
  time limit (PB-061; the Group Policy templates are left). The SQL editor gained run-at-cursor, hover help, Excel and
  JSON export and Open in SSMS (PB-106). Notebooks export as PDF and render Markdown tables and math (PB-103). The
  optimization engine assesses a workspace for duplicate work (PB-104, Preview), skins choose their look from fixed
  choices (PB-102, Preview), and the engine can live in an admin-only folder by policy (PB-124, Preview).
- Acceptance, 2026-11-13: the product owner accepted PB-073 (notebook cell time and memory limits) with documented
  limitations. Notebooks still share the in-engine kernel unless **Run notebooks in their own process** is on; making
  it the default is PB-136, which waits on a clean Windows trial and the product owner's go. The 19 feature request
  issues moved to a roadmap label, so open issues now track bugs only.
- Morning check, 2026-11-13: 8 PRs merged after 36844275. 2 were product data and docs audit PRs, and the other 6
  were linked. The policy key docs now match what the app reads, with a test to keep them in step (PB-061). Agent
  schedules that are edited or removed in agent.toml run once, as configured now (PB-124). No item changed state;
  PB-073's acceptance waits on the product owner.
- Evening check, 2026-11-12: 16 PRs merged after 7c3dbd0e. 1 was a product data PR, and the other 15 were linked.
  Mutation testing reached batch 10, covering the policy and approval gates, SQL translation and local PySpark
  (PB-101). Spark on this PC handles extract on text, NaN literals and read.csv's default comma, and SQL cells that
  end in comments run (PB-103). Set-aside copies made in the same instant no longer replace each other (PB-124). No
  item changed state; PB-073's acceptance waits on the product owner.
- Morning check, 2026-11-12: 18 PRs merged after 86c07814. 1 was a product data PR, and the other 17 were linked.
  Spark SQL's session, clock and random functions answer as in Fabric, and unnamed columns are named as Spark names
  them (PB-103). A failed Delta write no longer leaves the next query stuck (PB-099). Blocked files name AppLocker or
  WDAC, Windows FIPS mode is explained, and errors cite a request id only when one was sent (PB-124). Mutation
  testing now pins the write, commit and clear-up paths. No item changed state; PB-073's acceptance waits on the
  product owner.
- Evening check, 2026-11-11: 19 PRs merged after 47416473. 2 were product data and docs audit PRs, and the other 17
  were linked. App Studio gained its Model connections screen and a working Publish dialog (PB-127, Preview). Local
  data projects read Delta tables under folders with spaces or non-ASCII names and refuse a write Windows can't read
  back (PB-099). CI installs from hashed lock files, workflows pin their actions, and the shell's Rust crates are
  gated by clippy and cargo-deny (PB-124). No item changed state; PB-073's acceptance waits on the product owner.
- Morning check, 2026-11-11: 72 PRs merged after 17e7ea06. 2 were product data and docs audit PRs, and the other 70
  were linked. Incidents gained their measures (time to acknowledge, time to resolve, SLAs met) in the engine
  (PB-105); what's left there is the reports screen, which needs a mockup, and service desk tickets, which need the
  product owner's go. Estate X-ray Optimizes ticked small-files findings together (PB-104). Sign-in survives a
  damaged saved sign-in and an unreachable Microsoft sign-in, the app follows the Windows proxy, and tools start by
  full path (PB-124). Runs that ended mid-write list their leftover files (PB-067), and support bundles are proven to
  carry no secrets (PB-062). PB-073 moved to In review: its cell time and memory limits shipped, and the review
  recommends Accept with documented limitations. The default flip moves to the new PB-136, waiting on a clean Windows
  trial and the product owner's go.
- Evening check, 2026-11-10: 21 PRs merged after 5d2fc045. 3 were product data PRs, and the other 18 were linked.
  The secret scan no longer flags commit ids and warns reviewers about changes to its own filters, the agent's crash
  log tells a crash from a handled fault, and expired local copies are swept daily (PB-124). VS Code says when a cell
  is too large before sending it and asks again after a dropped check (PB-109). Living Experience now defaults to
  Subtle, and only achievements celebrate (PB-102, Preview). PB-120 was accepted with documented limitations.
- Acceptance, 2026-11-10: the product owner accepted PB-120 (platform support levels and one engine contract) with
  documented limitations. Only Fabric is proven live, to level 2; Databricks and Snowflake are verified at level 0.
  The SQL portability report and the two-engine comparison have no screen yet, and function checks use one
  documented example per function on this PC.
- Morning check, 2026-11-10: 17 PRs merged after d5a867c0. 1 was a product data PR, and the other 16 were linked.
  Every outbound request now retries throttling or says why it is sent once, Fabric lists follow both kinds of
  continuation, CI scans for secrets, and a short memory soak runs in CI on Linux and Windows (PB-124). Notebooks on
  this PC answer spark.catalog about the lakehouse and read or write Unity Catalog style names, or refuse by name
  (PB-103). No item changed state.
- Evening check, 2026-11-09: 54 PRs merged after 2bf8ea1b. 5 were product data, docs audit and operations PRs, and
  the other 49 were linked. The weekly review's hardening stories landed: retries go through one module, Fabric
  errors and the app's errors name a next step, a write whose reply was lost is never made twice, IT can check audit
  exports, and every shipped lock file is scanned (PB-124). A seeded kill test for local Delta writes runs in CI on
  Linux and Windows (PB-099). The Databricks Associate track gained seven exercises (PB-135). PB-120 moved to In
  review with its implementation review, which recommends Accept with documented limitations; the decision card waits
  on the product owner. Docs audit 16 marked the 28 features whose only verification gap is a live tenant run.
- Acceptance, 2026-11-09: the product owner accepted PB-128 (Academy) for the DP-700 track with documented
  limitations. 48 of 49 objectives have built exercises, eventstream errors has a recorded gap, and objectives that
  need Fabric complete only with Fabric runs. The Databricks track moves to PB-135 (In progress), because 7 of its 33
  objectives have neither an exercise nor a gap.
- Morning check, 2026-11-09: 41 PRs merged after e5e6bec4 (nothing merged on 2026-11-08). 2 were product data and
  docs audit PRs, and the other 39 were linked. Academy DP-700 gained three capstones (PB-128), and the last failing
  Databricks SQL functions now run or are refused by name (PB-120). Local Delta's first-append race, slowdown from run
  count and stores without limits are fixed (PB-099). Expired sign-ins, HTTPS inspection and the agent's install folder
  are hardened (PB-124). The app works at 200% zoom and in Windows contrast themes (PB-063). No item changed state.
- Evening check, 2026-11-07: 74 PRs merged after 56e3826b. 4 were product data PRs, and the other 70 were linked.
  Audit lines for Prod and confirmed actions are now written first, and the action doesn't run without one. An
  authorization matrix lists every state-changing call (PB-124). The Living Experience Home hero, Forge Activity view,
  empty-state art and motion modes landed in Preview (PB-102). Databricks and Snowflake SQL answer as their docs show
  in more places (PB-120), and Academy's question bank is re-checked and grows to 498 (PB-128). The Data mesh owner's
  own scores moved PB-130 from P2 to P3 (#2182) before it was accepted. PB-134's owner is now the mastery thread, and
  its scores stay provisional until that owner sends its own.
- New item, 2026-11-07: PB-134 Developer classes and mastery (In progress), from the product owner's brief of 14:17 UTC.
  Classes and talent trees build on the profile's verified evidence, and mastery levels never come from time spent.
  The first PR is engine-only (#2206, draft). Screens wait for the owner's reaction to the mockup.
- Acceptance, 2026-11-07: the product owner accepted PB-130 (data product promises, status and change windows) with
  documented limitations. All three screens are Preview and untested on a Fabric tenant, Status is only as current as
  the team's own incident check, and the change window warns but never blocks a promote.
- Morning check, 2026-11-07: 83 PRs merged after c750da45. 2 were product data and docs audit PRs; the other 81 were
  linked, 54 of them type checks, tests and hardening (PB-101). The engine's type-check baseline is now empty, so every
  module type-checks. A stopped local Delta write cleans up after itself, and each commit is flushed to disk before the
  write returns (PB-067). Academy gained 20 more DP-700 exercises (PB-128), and credentials stay out of the engine log
  and backups. No item changed state.
- Evening check, 2026-11-06: 97 PRs merged after de881016. 3 were product data PRs; the other 94 were linked, 52 of
  them type checks, tests and hardening (PB-101). Screen readers now hear dialog descriptions, command bar results and
  page changes (PB-063; the Windows Narrator pass is still to come). Every outbound call works behind a corporate
  proxy, and the build pins its base image and build tools (PB-124). Academy gained Git, database project and access
  control exercises (PB-128), the skin color tokens are finished (PB-129), and workloads and incidents are stricter
  about unknown states (PB-105).
- Acceptance, 2026-11-06: the product owner accepted PB-129 (platform skins) with documented limitations: appearance
  and workflow come in one skin, there's no Import skin screen yet, and the demonstration mocks the cloud parts. The
  first two follow as PB-132 and PB-133 (Proposed).
- Review, 2026-11-06: PB-129 (platform skins) moved to In review; its review recommends Accept with documented
  limitations (docs/product/reviews/PB-129-skins.md).
- Morning check, 2026-11-06: 46 PRs merged after a7631920. 2 were product data and docs audit PRs; the other
  44 were linked. Platform skins recorded their end-to-end demonstration with mocked cloud parts and check
  keyboard, axe and reduced motion in every skin (PB-129). Axe now runs on every dialog with an empty baseline,
  and a Narrator checklist is ready for the Windows pass (PB-063). Notebooks gained df.show(), cube, rollup and
  more Column helpers as in Spark 3.5, with a PySpark API coverage list (PB-103); T-SQL functions on this PC
  have a generated page (PB-106). The MSI's silent install and detection are documented (PB-124).
- Evening check, 2026-11-05: 78 PRs merged after 7c7ed9e2. 1 was a product data PR; the other 77 were linked.
  App Studio can plan an app from a description, apply asked-for changes as one undoable step and publish a
  Power BI report behind a check and a typed confirm (PB-127). The Databricks-familiar and Snowflake-familiar skins
  landed (PB-129, Preview). Embed Studio's Power BI page is in Workspaces (PB-121, Preview). Academy runs exercise
  scripts in the AppContainer by default on Windows, with more DP-700 exercises (PB-128). Local T-SQL, Spark SQL and
  Snowflake answer as those platforms do in more places, and local T-SQL is about 3x faster. Audit remediation
  (PB-124, score 64): one transaction helper, narrower Tauri permissions, the previous build kept until the new
  engine answers (#1596). Axe covers the most-opened dialogs, with a guard for new ones (PB-063).
- Morning check, 2026-11-05: 6 PRs merged after 03d2b53a. 2 were product data PRs; #1828 (a data product's page
  no longer has a Business terms card) updated its own rows, and the other 3 hardened Academy's AppContainer (PB-128).
- Acceptance, 2026-11-05: the product owner accepted PB-131, now titled "Let people remove Academy's runtime
  access grants", after a Windows test in #1823 showed the grants removed with none left.
- Evening check, 2026-11-04: 16 PRs merged after 1ca71e38. 1 was a product data PR; the other 15 were linked.
  Databricks gained Preview screens (PB-120): job runs and Lakeflow updates in Monitor, DBUs from billing after a
  confirm, notebook folder sync and Asset Bundle validate, plan and deploy; their parity levels were re-assessed.
  PB-131 is In review: Settings > Advanced > Exercise sandbox removes the Academy sandbox's permission after a
  confirm, and Security chose no uninstall step (review docs/product/reviews/PB-131-1820.md, Accept with
  documented limitations recommended). Also Academy AppContainer hardening and UDF_Platform fixes.
- Morning check, 2026-11-04: 13 PRs merged after 9b7848eb. 2 were product data and docs audit PRs; the other
  11 were linked. Academy (PB-128) added PySpark, pipeline and Python exercises run from the Academy page, and
  an opt-in AppContainer for exercise scripts on Windows. Its access grants on the person's Python runtime aren't
  removed on uninstall yet, so new PB-131 (Proposed, required) tracks that before it is on by default.
  Incidents stage 3 (PB-105): assigned incidents in the bell and Teams or email delivery. PB-016's package
  source is recorded as decided (IT wheel folder, then PyPI if policy allows; #1765). PB-128 stays P3 on its
  owner's scores: Chris's directive is the go and sets no priority.
- Evening check, 2026-11-03: 55 PRs merged after 5f8144f7. 2 were product data PRs; the other 53 were
  linked. Three new In progress items record work already merged: PB-128 KratosForge Academy (DP-700 and
  Databricks Data Engineer Associate plans, objective registries, exercises graded on what a learner writes,
  an exam engine, Assessments, and Academy replacing Learn in the rail, all Preview), PB-129 platform skins
  (P0 from Chris's brief: skin manifest, the KratosForge and Fabric-familiar skins, parity levels) and PB-130
  data product promises (Kept or Broken, Status, change window). PB-040 Fabric workspace Git moved to In
  progress (link, differences, Update from Git), and PB-123 too (Profile Impact tab). Also: incidents
  stage 2, App Studio's page and local preview, Databricks and Snowflake CLI connections, Spark result
  fixes, a per-user MSI and environments from the IT wheel folder.
- Morning check, 2026-11-03: 35 PRs merged after 9367abf7. 5 were product data, docs audit and queue PRs;
  the other 30 were linked. Fabric App Studio started (new PB-127): its design, the app specification
  with undo, model connections that use the person's own model and key, sanitized semantic model
  metadata and a compiler to a Power BI report definition. It is the first place KratosForge itself
  calls a model, and it stays off until a model is connected. Also: the Optimize plan (PB-104), a team
  guidance level set by policy (GD-09), an installable VS Code extension on Preview (PB-109), window
  zoom with every page fitting at 200% (PB-063), shortcut requests made in every environment, and
  schedules that run while you're signed out.
- Acceptance, 2026-11-03: the product owner accepted PB-014, PB-125 and PB-126, and PB-084 with documented
  limitations (no Windows or live Teams run).
- Evening check, 2026-11-02: 58 PRs merged after 32cbd98f (#1166 to #1699). 7 were product data,
  docs audit and operations PRs; the other 51 were linked. The whole Learn curriculum landed (PB-126,
  six batches with the Forge Trial capstone lab), and Profile has ranks earned from verified work and
  a profile picture (PB-125). The notebook names the cells the compatibility check can't read, from
  the approved mockup (PB-014). A late table now reaches Teams once (PB-084, #1553). More enterprise
  audit fixes merged (PB-124), and a keyboard-only pass covers every rail page. PB-014, PB-125 and
  PB-126 moved to In review.
- Decisions, 2026-11-02: the product owner accepted PB-119 (Learn v1) and PB-005 (token cache, with documented
  limitations until a Windows check with a second account), chose fix (a) for PB-084 (only incidents post to
  Teams, #1553), and asked for a UX mockup of Unknown cells before PB-014 is re-reviewed.
- Morning check, 2026-11-02: 66 PRs merged after 761a7949 (#1550 to #1638). 3 were product data
  PRs; the other 63 were linked. An enterprise engineering audit (#1571, docs/audits/) scored
  readiness 54/100 and opened the EA remediation backlog, and its first fixes landed: Spark casts,
  division by zero, dates, CSV options and hash() now answer as Spark does or refuse, Cancel stops
  queries a notebook opened, and a killed scheduled run no longer holds its schedule. The engine
  build installs from hashed pins and checks its Python and source hashes. Local T-SQL casts, LIKE
  ranges, DATEDIFF(week) and window averages answer as T-SQL does. OneLake leases are judged on
  OneLake's clock, and publish overwrites commit against the version they read. The sign-in cache
  is changed under a lock (PB-005 finding 1). Lab time and memory limits now have tests (#1552),
  so PB-119's criterion 2 names them.
- PB-119 split (2026-11-01, #1551): Learn v1 is In review, Guided Development is PB-122 (In progress,
  8 of 10 rows merged) and Learn phase 2 is PB-123 (Proposed; each slice needs the product owner's go).
- Evening check, 2026-11-01: 35 PRs merged after 063b84ed. 5 were product data and docs PRs; the other 30 were linked.
  The engine's pyproject allows DuckDB 2 (#1401, decision D-E10), while the app keeps 1.5.6. Learn
  adds Query profile notes, decision patterns and a guidance level per subject (GD-04, GD-05,
  GD-08, Preview). The rest is hardening: redaction of Basic credentials and Databricks secrets,
  reply text from Fabric, Databricks, OneLake and Graph kept to one short line, files and
  connections closed, and type-check fixes.
- Acceptance, 2026-11-01: the product owner accepted PB-027, PB-096, PB-098, PB-116, PB-117 and
  PB-118, three of them with documented limitations. PB-098's criterion now reads "a test fails
  when lists meant to agree disagree".
- Morning check, 2026-11-01: 103 PRs merged after b3c5b223 (#1359 to #1523), all hardening and tests.
  The remaining screens and their writes have real-browser tests, and several gained the danger or
  risk-check confirm they lacked. Databricks sign-in, profiles and discovery refuse replies that
  aren't the documented ones. More engine readers work on DuckDB 2.0, and CI runs on it, though 2.0
  isn't allowed yet. Errors stay one bounded line. App state files are written safely. Engine HTTPS
  trusts the Windows certificate store, and support bundles leave out tenant and OneDrive names.
  No backlog item finished. PB-014's review asks for Unknown cells in the notebook (#1362).
- Evening check, 2026-10-31: 99 PRs merged after f3750b9d (#1205 to #1357), the full-speed day.
  Most are hardening and tests. The engine is ready for DuckDB 2.0 (#1341's parts), OneLake reads,
  writes, shortcut checks and leases wait out throttling, governance requests say what stays in
  Fabric after a decline or withdrawal, and ten more screens have real-browser tests. Also: the
  compute check follows %run and notebook.run and reports Unknown (PB-014), support bundle slice 1
  (PB-062), Learn GD-03, GD-06 and GD-10, and Databricks, Spark and Snowflake SQL that answers as
  those platforms do. PB-014 and PB-062 are now In progress.
- Morning check, 2026-10-31: three more PRs merged. Snowflake functions are checked value by
  value against Snowflake's docs (PB-117, #1202), a time limit or early Cancel says truthfully
  whether a remote statement stopped (#1201), and every platform role write leaves an audit row
  (PB-052, #1200). PB-117 moved to In review in the queue refresh (#1196).
- Evening check, 2026-10-30: 23 PRs merged after 02118fa4, besides the product data PRs.
- Acceptance batch 2 (2026-10-30, #1163): the product owner accepted 19 items, 10 of them with
  documented limitations, and approved the changed criteria for PB-031, PB-049 and PB-072.
- Merged:
  - Learn guidance levels, with Professional the default (GD-01, #1161), and Try the fix and Compare
    beside SQL findings (GD-02, #1162). Also Explain and Lesson buttons (#1160) and the Microsoft
    Fabric path (#1159). All Preview.
  - The Getting started panel on Home (#1147).
  - Column completion in notebook `%%sql` cells, offline too (PB-027, #901).
  - Prove takes Spark notebooks with MERGE, UPDATE and DELETE (PB-015, #1157).
  - The AI client checklist run with Claude Code, Codex CLI and curl (PB-096, #1185).
  - The remaining allow_ policy switches fail closed (PB-061, #1150). The engine's method lists are
    checked against each other (PB-098, #1152). HD-050 slices 6 and 7 (#1153, #1156).
  - Databricks SQL whole results and functions (#1180, #1183), and retries for remote Spark and
    Databricks calls (#1191).
- PB-027 and PB-096 moved to In review. PB-061 is In progress: the keys FD-105 lists are still to
  decide. PB-015 stays In progress for its live Prove run.
- Inventory: 144 features. 122 are Implemented, 12 Partially Implemented, 4 Implemented but Not Exposed, 2 Missing and 4 Planned.
  3 are Verified, 129 Partially Verified and 12 Unverified. Fabric sign-in, listing and Spark SQL now have one recorded live run.
- Backlog: 129 items (7 P0, 33 P1, 60 P2, 29 P3). 13 are Proposed, 35 In progress, 2 In review and 79 Accepted.
- PB-125 (Learn ranks and profile pictures) and PB-126 (Learn curriculum content batches) are new and Proposed, from the
  product owner's ask of 2026-11-02; they build once the rank ladder is approved.
- PB-124 (new, In progress, P0 like PB-101): the enterprise audit's EA remediation backlog (docs/audits/), tracked as its own item.
  44 of its PRs are merged; it tracks fixes only.

## Workstreams

| Workstream | Owner thread | Backlog | State |
| --- | --- | --- | --- |
| Local execution and compute | Local data engine and OneLake publishing | PB-094, PB-068, PB-015 | Kernel measured (#895); key lookups merged (#913); #933 open |
| Fabric, SQL and warehouse | Build full warehouse development experience | PB-002, PB-043, PB-106 | Smoke-test harness merged (#884, #919); the live run waits on a yes |
| Data Factory and pipelines | Data Factory; Local Fabric pipeline execution | PB-107, PB-037 | #799 draft; DF-8 and P5 need a go |
| Semantic models | Best Practice Analyzer; TMDL and OSI conversion | PB-110, PB-112 | BPA live run next |
| Governance and mesh | Enterprise governance foundation; data mesh | PB-057, PB-053, PB-083 | Block policies stop promote (GOV-003, #924); endorsed filter (#889) |
| Developer experience | UX oversight; action-first; VS Code | PB-078, PB-077, PB-070, PB-063 | Audit fixes (#926, #951), tab rows (#988), High Contrast (#990), Browse buttons (#987) |
| Testing and security | Codebase audit; engineering quality | PB-074, PB-072, PB-051, PB-101 | Long calls bounded (#898); mypy and ruff in CI (#1011, #1032); HD-050 slices 3 and 4 |
| Databricks and Snowflake | Fabric and Databricks unified development | PB-116, PB-117, PB-118 | Livy (#891) and the loss report (#1053) merged; engine picker (#1096); Fabric verified to level 2 |
| Release | Release management | | Working |

## Open pull requests

See GitHub for the live list. Every queued story with an open PR is In progress in the backlog.

## Blocked on the product owner

Trusted Signing (PB-001) and a non-production workspace for the live harness (PB-002, PB-003) are the
two release gates. Also waiting: acceptance of the 2 In review items (PB-024, PB-045), a tenant run of
the Data Factory writes and the BPA run, governance steps 8 and 12, Direct Lake on zstd, and the privacy
and support details.

## Orchestration

Development runs when the product owner or a thread wakes the project coordinator. A product
check twice a day (11:42 and 23:42 UTC) refreshes this data and proposes assignments. Pull request events can reach the thread that opened the PR. Quality review gates every PR,
and only Release management merges.
