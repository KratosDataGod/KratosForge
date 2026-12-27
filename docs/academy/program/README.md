# Academy program: from one certification to a professional learning platform

This folder is the plan for the next stage of KratosForge Academy, started on 2026-12-03. It builds on
the [Academy plan](../README.md), which took Academy from nothing to a Preview DP-700 path, and it
replaces none of it. The earlier pages still describe the parts they cover (registry, exercise format,
sandbox, assessments); these pages say what comes next and why.

**The goal is professional competency, not a pass mark.** Someone should be able to install KratosForge,
follow a path, build and break and fix real things on their own PC, and leave with evidence that they
can do the work. Certification readiness is one result of that, never the only one.

## Status

Planning and early engine work (2026-12-03). Academy itself is in Preview. Nothing in this folder is a
shipped feature unless the page says so and links the merged change. New screens wait for a mockup
Chris has approved; new subsystems wait for his approval on a card that says what it approves.

## The deliverables

| # | Deliverable | Page |
| --- | --- | --- |
| 1 | Current-state assessment | [Current state](current-state.md) |
| 2 | Learning options capability matrix | [Learning options matrix](competitive.md) |
| 3 | Certification objective coverage matrix | [Certification catalog and coverage](certifications.md) |
| 4 | Local execution and simulation capability matrix | [Capability matrix](capability-matrix.md) |
| 5 | Target architecture | [Target architecture](architecture.md) |
| 6 | Training content specification | [Training package format](package-format.md) |
| 7 | User experience design | [Experience design](experience.md) |
| 8 | Prioritized implementation backlog | [Backlog](backlog.md) |
| 9 | Implementation-ready user stories | [Backlog](backlog.md#stories) |
| 10 | Acceptance criteria | [Backlog](backlog.md#stories) (on each story) |
| 11 | Test strategy | [Quality](quality.md#test-strategy) |
| 12 | Security and privacy assessment | [Security and privacy](security-privacy.md) |
| 13 | Content governance standards | [Quality](quality.md#content-governance) |
| 14 | Release roadmap | [Roadmap](roadmap.md) |
| 15 | Agent coordination plan | [Roadmap](roadmap.md#coordination) |
| 16 | Working, tested functionality | The stories in the backlog, each as its own reviewed pull request |

## Principles this plan holds to

- **Reuse first.** One registry, one exercise format, one sandbox, one evidence ledger, one readiness
  model, one progression system (ranks, classes, skill trees, achievements). New certifications are
  content packs and adapters, never copies of the Academy.
- **Local first, honest always.** Everything a learner needs for locally supported training runs on
  their PC with no Fabric capacity, tenant, cloud account, AI subscription or API key. Every activity
  says how it runs ([capability matrix](capability-matrix.md)), and nothing local is presented as the
  same as Fabric unless evidence shows it.
- **Evidence over time spent.** Progress, readiness and achievements come from demonstrated work.
  Reading, watching and clicking earn nothing that claims competency.
- **Original content only.** Questions, scenarios and datasets are written for KratosForge. No exam
  dumps, no recalled exam items, no copied course material. KratosForge is not a Microsoft exam
  provider and never says or implies it is.
- **Complete before wide.** One finished path beats four half-built ones. A path is done only when it
  meets the [definition of done](quality.md#definition-of-done).
