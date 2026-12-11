# Commit a .pbip project to Git and resolve a TMDL merge conflict

The Sales report is saved as a Power BI project (.pbip), so its semantic model is a folder of TMDL text files in Git. On feature/margin-blank you're making Margin % show blank instead of 100% for orders whose cost hasn't arrived yet. Meanwhile a teammate's change landed on main: Margin % now shows one decimal, on the line right below your expression, and a new Order Count measure sits at the top of the same Sales.tmdl. Your branch has to carry all three changes before it goes back to main.

## What you'll do

Commit a change to a Power BI project's TMDL on a feature branch, merge the team's main branch in, resolve the conflict in the table's .tmdl file so every change survives, and deliver the branch to main.

## The project in the repository

```
.gitignore
README.md
Sales.pbip                         points at the report folder
Sales.Report/definition.pbir       the report, bound to ../Sales.SemanticModel
Sales.SemanticModel/definition.pbism
Sales.SemanticModel/definition/model.tmdl
Sales.SemanticModel/definition/tables/Sales.tmdl   one file per table
```

In TMDL a measure is one declaration line followed by its properties, indented with tabs:

```
	measure 'Margin %' = DIVIDE([Total Sales] - [Total Cost], [Total Sales])
		formatString: 0.00%
```

Your change is the first line; your teammate's is the second. Because they're neighbours, Git can't combine them on its own.

## Steps

1. `git switch feature/margin-blank`.
2. Write the whole Sales.tmdl with the new expression `IF(ISBLANK([Total Cost]), BLANK(), DIVIDE([Total Sales] - [Total Cost], [Total Sales]))`, then `git add` and `git commit`.
3. `git merge main`. Git reports a conflict in Sales.tmdl; Run shows the markers (`<<<<<<<`, `=======`, `>>>>>>>`).
4. Write the file as it should end up: your expression, main's `formatString: 0.0%`, and the Order Count measure Git already merged in. Then `git add` and `git commit` to finish the merge.
5. `git switch main` and `git merge feature/margin-blank`.

Any other order of commands that ends in the same repository passes: the checks read the branches and files, not your commands.

## How it runs here

Your answer is a Git session. Each git line runs real Git on this PC in a repository made for this exercise, and a write block replaces a file's whole content. Only everyday commands run (status, log, diff, switch, add, commit, merge and similar); nothing reaches a remote.

## Common mistakes

- Making the change on main instead of the feature branch.
- Resolving with `-X ours` or `-X theirs`: one side of the conflicting lines wins and the other person's edit is silently lost.
- Committing the file with the conflict markers still in it: that isn't valid TMDL.
- Rewriting the file from your own copy and losing the Order Count measure that Git had already merged.
- Resolving on the branch but never merging it into main.

## In practice

Keep each table in its own .tmdl file (TMDL's folder layout does this for you), keep branches short-lived, and merge main into your branch often, so conflicts stay small. In a team, the last step is a pull request rather than a local merge into main.

## What this run proves

- Your Git session, replayed with Git on this PC, leaves main with your feature branch merged in and nothing left half done.
- Sales.tmdl on main keeps your blank-safe Margin % expression, main's one-decimal formatString and main's Order Count measure, with no conflict markers, and the other PBIP files are unchanged.

## What it doesn't prove

- That Power BI Desktop opens the project or that the DAX is valid: no TMDL is deserialized and no DAX is evaluated here; only the text of the file is checked.
- A Fabric workspace's Git integration (Source control pane, Commit, Update): here you use Git directly on the files Desktop or Fabric would write.
- Pull requests, reviews and branch policies in Azure DevOps or GitHub.

## Sources

- [Power BI Desktop projects (PBIP)](https://learn.microsoft.com/power-bi/developer/projects/projects-overview): the project's folders, the .pbip file pointing at the report folder, TMDL in the definition folder as source-control-ready text.
- [Power BI Desktop project semantic model folder](https://learn.microsoft.com/power-bi/developer/projects/projects-dataset): TMDL keeps a file per table, designed for git diffs and merge conflicts.
- [TMDL overview](https://learn.microsoft.com/analysis-services/tmdl/tmdl-overview): measure declarations, properties such as formatString, and tab indentation.
