# Git folder workflow: branch, change, commit

**What a Git folder is.** A Databricks Git folder (formerly Repos) is a clone of a remote Git repository
in your workspace. Its Git dialog lets you create and switch branches, see changed files, commit and
push, and pull.

**The workflow.**

1. Create a branch from the base branch, usually main: in the Git dialog, **Create Branch**, a name,
   and the base. In Git, `git switch -c feature/dedupe-orders main`.
2. Change the notebooks and files.
3. Commit with a message that says what changed. In the Git dialog, **Commit & Push** commits and pushes
   to the remote. Here, `git add` and `git commit`; this lab has no remote.
4. If you can't commit to the default branch, open a pull request from your branch in your Git provider.

**Notebooks as source files.** Notebooks can be saved as source files (`.py`, `.sql`, `.scala`, `.r`),
which are plain text in the repository. Notebook outputs aren't committed by default in that format. A
Python notebook's source file starts with the line `# Databricks notebook source` and separates cells
with `# COMMAND ----------` lines. Keep both when you edit the file outside the notebook editor.

**Start from today's main.** A branch made from an old branch, or a change written on an old copy of a
file, undoes work that landed on main since. Always write your change on top of the file as your
branch's base has it.

Run shows what each Git command did. Check runs your whole session again in a fresh repository with
the PC's own Git.
