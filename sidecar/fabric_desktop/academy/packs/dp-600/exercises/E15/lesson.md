# Branch-out strategy for a team workspace

Finance BI is the team's shared workspace, connected to main. Four developers now want to work without stepping on each other: Rosa and Tomas in new workspaces, Uma, who is only a Viewer today, in a new one too, and Vik in a sandbox workspace he already has, which isn't on a capacity and holds work he never committed. Someone has also suggested simply switching Finance BI to each person's branch when they need it.

## What you'll do

Plan how a team that shares one Git-connected workspace gives each developer an isolated workspace: who can branch out and with which workspace role and repository permissions, when to branch out to a new or an existing workspace, what an existing workspace needs first, and how changes come back.

## What to know

- A workspace is connected to a single branch and is a shared runtime: changes made in it affect everyone who uses it, so each developer works in a workspace of their own.
- **Branch out** creates a new branch from the source workspace's last commit and either creates a new workspace connected to it or switches an existing workspace to it.
- Who can branch out: Admin, Member or Contributor of the source workspace, with Read and Create branch permissions in the repository. A Viewer can't.
- Into an existing workspace: you must be its Admin, or a Member or Contributor with **Allow users with at least Contributor role to change Git branch** turned on there. The target workspace must have a capacity.
- Branching out into an existing workspace can delete items that aren't saved to Git: commit what you want to keep first.
- **Switch branch** on a workspace syncs it with another branch and overrides all its items with that branch's content.
- The way back: commit to the feature branch, create a pull request into main, and after the merge update the team workspace from Git.

## How it runs here

This lab is a simulation of service behaviour, not Fabric or Power BI. settings.json holds the situation (facts, needs) and the settings you choose; fields you fill start as null or empty. Check my work reads the document as data against a model built from the Microsoft Learn pages below; Run lists every setting so you can see what the checks read. Any document that ends in the right settings passes, whatever order you write them in.

## Common mistakes

- Giving a new developer Admin or Member when Contributor is enough to branch out.
- Forgetting the Create branch permission in the repository.
- Branching out into an existing workspace without committing the work that's only there, or without a capacity.
- Switching the team workspace to a feature branch, which replaces its items for everyone.
- Updating the team workspace before the pull request is merged: there's nothing new on main yet.

## In practice

Use one workspace per developer (or per feature) named after the branch, keep the team workspace on main as the integration environment, and protect main with a branch policy so changes arrive only through reviewed pull requests.

## What this run proves

- Simulation of service behaviour: your branch-out choices, workspace roles, repository permissions, the existing workspace's settings and the flow back to main match the rules on the Microsoft Learn pages cited in the lesson, checked as data on this PC.

## What it doesn't prove

- That anything is branched out, synced or committed: nothing runs in Fabric or Git here (E14 practises the Git side with real Git).
- Selective branching, deployment plans that come with branching out, and which item types Git integration supports.
- Your Git provider's branch policies and pull request settings.

## Sources

- [Develop using a branched workspace](https://learn.microsoft.com/fabric/cicd/git-integration/branched-workspace): branching out to a new or existing workspace, the existing workspace's requirements, the warning about uncommitted items, and the flow back to main
- [Basic concepts in Git integration](https://learn.microsoft.com/fabric/cicd/git-integration/git-integration-process): the workspace roles and Git permissions each operation needs, and what Switch branch does
- [Manage branches in Fabric workspaces](https://learn.microsoft.com/fabric/cicd/git-integration/manage-branches): one branch per workspace and why developers use separate workspaces
