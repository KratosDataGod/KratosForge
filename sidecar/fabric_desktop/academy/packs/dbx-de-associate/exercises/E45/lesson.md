# Merge conflicts in a notebook source file

**When Git stops.** A merge combines two branches. Git merges changes on different lines by itself.
When both branches changed the same lines, it can't choose, so it stops and writes both versions into
the file:

```text
<<<<<<< HEAD
the line as your branch has it
=======
the line as the other branch has it
>>>>>>> main
```

**Resolving.** Edit the file into what it should be, usually keeping both intentions, delete the
markers, then `git add` the file and `git commit` to finish the merge. Until then the merge is still in
progress. In a Databricks Git folder, the conflict screen lets you edit the file, keep all current
changes or take all incoming changes, then **Mark As Resolved** and **Continue Merge**, or abort.

**What not to do.**

- Commit straight away: the markers become part of the file, and a notebook cell with markers doesn't
  run.
- Take one side for the whole file (`-X ours`, `-X theirs`, or "keep all" in the UI) when both changes
  matter: the other change disappears without a warning.
- Abort and forget: the branch stays behind main.

**Notebook source files.** A Python notebook saved as a source file starts with
`# Databricks notebook source`, and its cells are separated by `# COMMAND ----------` lines. Keep them
when you resolve a conflict, or the cells run together.

Run shows what each Git command did. Check runs your whole session again in a fresh repository with
the PC's own Git.
