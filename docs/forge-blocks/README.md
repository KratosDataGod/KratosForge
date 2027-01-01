# Forge Blocks and the learning library

This folder is the plan for making KratosForge the place to learn data engineering and then do it: a
library of **Forge Blocks** (reusable, configurable engineering components that write readable notebook
code), personal and project asset libraries, and a direct path from an Academy lesson to a working
notebook. It started from Chris's weekly initiative of 2026-12-09 ("Learn it. Build it. Understand it.
Validate it. Reuse it. Deploy it.").

It extends what exists rather than replacing it: the notebook editor, Data Wrangler's safe code
generation, the SQL template places (this PC and Git), the enterprise notebook templates, the business
key registry, Academy's exercise engine and sandbox, and the integration registry that AI agents use.

## Status

Planning plus the first engine slice (2026-12-09). Nothing here is a shipped screen. The engine
(`sidecar/fabric_desktop/forge_blocks/`) is its own pull request; screens wait for a mockup Chris has
approved. Cloud runtimes are **unverified** until a live run on `kf_tenant_test` is recorded.

## The deliverables

| # | Deliverable | Page |
| --- | --- | --- |
| 1 | Current-state capability assessment | [Current state](current-state.md) |
| 2 | Gap analysis | [Gap analysis](gap-analysis.md) |
| 3 | Target architecture | [Architecture](architecture.md) |
| 4 | Reusable component specification | [Component spec](component-spec.md) |
| 5 | Runtime compatibility matrix | [Compatibility](compatibility.md) |
| 6 | Academy integration design | [Academy integration](academy-integration.md) |
| 7 | Notebook experience improvements | [Notebook experience](notebook-experience.md) |
| 8 | Prioritized backlog, stories, acceptance criteria, test requirements | [Backlog](backlog.md) |
| 9 | Agent ownership | [Backlog](backlog.md#ownership) |
| 10 | Success measures and baseline | [Current state](current-state.md#baseline-measurements) |
| 11 | Working slices, tests, user and developer docs, release notes | One reviewed pull request per story ([Backlog](backlog.md)) |

## Principles

1. **One definition, every way in.** The notebook panel, the command palette, the CLI, the local API for
   agents and Academy lessons all use the same block definition and the same code generator.
2. **The code is the product.** A block writes ordinary Polars, DuckDB or PySpark that a developer can
   read, change and run anywhere its engine runs. No KratosForge import, no hidden runtime, no
   proprietary visual format.
3. **Verified means run.** A runtime shows *verified* only when the block's own tests ran green there and
   the run is recorded. Everything else says *unverified*, *partial* or *unsupported*, with the reason.
4. **Local first, cloud labelled.** Every core exercise and block runs on this PC with no paid capacity.
   Anything that needs Fabric or Databricks says so and needs a tap before it runs.
5. **Safe by construction.** Configuration values reach code only through fixed, quoting filters;
   imported assets are untrusted; generated code holds no credentials; saving never silently overwrites.
6. **Reward outcomes, not clicks.** Progress counts validated results (tests passed, checks green), never
   runs repeated.
