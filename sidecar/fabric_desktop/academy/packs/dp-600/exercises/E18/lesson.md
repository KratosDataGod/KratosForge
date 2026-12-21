# .gitignore for Power BI projects (cache.abf, localSettings.json)

Someone put the Sales project in Git by copying the project folder into the repository with a .gitignore from an older Power BI template. Now every commit carries the semantic model's local data cache (cache.abf) and each person's localSettings.json, so teammates keep overwriting each other's settings, while the model's editorSettings.json, which the whole team is meant to share, never reaches Git.

## What you'll do

Give a Power BI project's repository the .gitignore Power BI's project docs describe: ignore each item's cache.abf and localSettings.json, stop tracking the copies already committed without deleting them locally, and keep the shared editorSettings.json in Git.

## What goes in Git and what doesn't

| File | What it is | In Git? |
| --- | --- | --- |
| `*.SemanticModel/.pbi/localSettings.json` | Model settings for the current user and computer | No |
| `*.SemanticModel/.pbi/cache.abf` | A local cached copy of the model and its data from the last edit | No |
| `*.Report/.pbi/localSettings.json` | Report settings for the current user and computer | No |
| `*.SemanticModel/.pbi/editorSettings.json` | Model editor settings shared across users and environments | Yes |
| `definition/`, `.pbism`, `.pbir`, `.pbip` | The project's definition | Yes |

When Power BI Desktop saves a project into a folder (or a Git repository) with no .gitignore, it writes one with these two lines:

```
**/.pbi/localSettings.json
**/.pbi/cache.abf
```

It doesn't touch a .gitignore that already exists, which is how this repository kept its old one.

## Two things to know about Git

- A .gitignore only stops **untracked** files from being added. Files already committed stay tracked until you remove them from the index.
- `git rm --cached <path>` removes a file from the index and leaves it on disk. Plain `git rm` deletes it from disk too.

## How it runs here

Your answer is a Git session. Each git line runs real Git on this PC in a repository made for this exercise, and a write block replaces a file's whole content. Any patterns that ignore exactly the right files pass: the checks look at what's tracked, what's on disk and whether `git status` is clean, not at your exact lines.

## Common mistakes

- Writing the .gitignore and stopping there: files already committed stay tracked.
- Using `git rm` without `--cached`, which deletes your local cache and settings.
- Ignoring the whole `.pbi` folder, which also hides editorSettings.json from the team.
- Forcing editorSettings.json in with `git add -f` but leaving the old rule that ignores it.
- Forgetting the report's own localSettings.json.

## In practice

Let Desktop write the .gitignore when you first save a project into a new repository, and review any .gitignore you copy from elsewhere. The files you untrack still exist in earlier commits; if a cache ever held sensitive data, removing it from history is a separate, deliberate job.

## What this run proves

- Your Git session, replayed with Git on this PC, leaves main without cache.abf or either localSettings.json, with editorSettings.json and a .gitignore committed, the local copies still on disk, and a clean status: Git now ignores the files left behind.

## What it doesn't prove

- That Power BI Desktop writes these files the same way on your PC: the files here are small synthetic stand-ins (cache.abf is text, not a real ABF backup).
- Removing the files from earlier commits: they stay in the history. If a real cache held sensitive data, rewriting history is a separate job this lab doesn't do.
- Line-ending and encoding settings for PBIP files (autocrlf, UTF-8 without BOM).

## Sources

- [Power BI Desktop projects (PBIP)](https://learn.microsoft.com/power-bi/developer/projects/projects-overview): the .gitignore Desktop creates and its two lines, and that it's created only when none exists.
- [Power BI Desktop project semantic model folder](https://learn.microsoft.com/power-bi/developer/projects/projects-dataset): what localSettings.json, cache.abf and editorSettings.json in the .pbi folder hold, and which belong in gitIgnore.
- [Power BI Desktop projects Git integration](https://learn.microsoft.com/power-bi/developer/projects/projects-git): working with a project in a local Git repository.
