---
site_group: Internal engineering
---

# Narrator checklist (EA-030)

> **Internal — engineering working material.** This is a dated implementation, design, or planning record. Use the user guides for current instructions and check releases for shipped behavior.

The second half of the accessibility pass (PB-063 part 2), done on a Windows PC with Narrator. It takes about 45 minutes. Each rail page has its own short table, so one page fits on one screen. The automated half already runs on every pull request: axe on every page and dialog ([accessibility-audit.md](accessibility-audit.md), `a11y-dialogs.test.cjs`), a keyboard-only walk of every rail page (`keyboard-pass.test.cjs`) and the dialog keyboard checks (`dialog-keyboard.test.cjs`). The automated half also checks that Enter on a rail page moves focus to the page's level 1 heading. Those tests run in Chromium, so they can't hear what Narrator says. This list covers only what a person has to listen for.

Each "Expect" line comes from what the app tells assistive technology on `main`, read in Chromium's accessibility tree, and the tabs are the ones the accessibility audit opens. Narrator words things in its own way ("button" or "Button", "current page" or "current"), and that's fine. Mark **Fail** when a name is missing, wrong or not read at all, or when focus lands somewhere you can't tell where it is.

`narrator-rows.test.cjs` checks rows 2.3.5, 2.11.4, 2.11.5, 3.2 to 3.4 and 4.1 to 4.3 the same way on every pull request: the focused control's role, name and states in Chromium's accessibility tree, where focus lands, and that each message reaches a live region once. On those rows the Windows pass only listens for how Narrator says it.

## Before you start (2 minutes)

- Use the Preview build, signed in to the test tenant `kf_tenant_test`. Nothing in this list writes to Fabric.
- Turn Narrator on with **Ctrl+Win+Enter**. The Narrator key is **Caps Lock** (or Insert).
- Keys you'll use:
  - **Tab** and **Shift+Tab** move between controls.
  - **Caps Lock+Space** turns scan mode on and off.
  - In scan mode, **H** jumps to the next heading.
  - **Caps Lock+0** reads the current item again.
  - **Esc** closes a dialog.
- On a page with tabs, **Left** and **Right** move to the next tab and open it. **Home** and **End** go to the first and last tab.
- Narrator may read a heading in capitals ("CREATE") because the app draws some that way. That's fine.
- Write P (pass) or F (fail) in the Result column. Add a note for each F, quoting what Narrator said where you can.

## 1. The window (2 minutes)

| # | Do | Expect | Result |
|---|---|---|---|
| 1.1 | Click the window title, then press Tab once | "Skip to content, link" | |
| 1.2 | Keep pressing Tab through the top bar | "Search or run a command Ctrl+K", then "Activity", with the number of new problems if there are any, then the account button by its name | |
| 1.3 | Keep pressing Tab into the left rail | "Main" navigation. Each page is read as a button with its name, and the page you're on adds "current page" | |
| 1.4 | Press Shift+Tab back to "Skip to content" and press Enter | Focus moves to the page itself, not the top of the window | |

## 2. Each rail page (25 minutes)

For each page: Tab to it in the left rail and press **Enter**. Narrator should read the page's heading straight away, because focus moves to it. Then Tab to the tabs, if the page has them, and press **Right** once per tab. Each tab is read with its name, "tab", "selected" and where it sits, for example "Shortcuts Preview, tab, selected, 2 of 3". The page's level 1 heading stays the same on every tab unless a row says otherwise.

On one page, also press **Space** on the tab you're on (row 2.6.3). Focus should stay on that tab. Write what you hear.

### 2.1 Home

| # | Do | Expect | Result |
|---|---|---|---|
| 2.1.1 | Enter on "Home" in the rail | "Welcome back, *your name*, heading level 1" | |
| 2.1.2 | Tab on through the page | Tab reaches "Sign in" or "Refresh" in the status strip, then "New notebook" | |

### 2.2 Create

| # | Do | Expect | Result |
|---|---|---|---|
| 2.2.1 | Enter on "Create" in the rail | "Create, heading level 1" | |
| 2.2.2 | Tab to the first tile | Its name and its one-line description, for example "Notebook Explore, transform and write Delta tables with Python" | |

### 2.3 Workspaces

| # | Do | Expect | Result |
|---|---|---|---|
| 2.3.1 | Enter on "Workspaces" in the rail | "Workspaces, heading level 1" | |
| 2.3.2 | Tab to the tabs, then Right through them | "Workspaces views" tab list, then "Your workspaces" 1 of 5, "Fabric portal" 2 of 5, "Power BI Preview" 3 of 5, "Databricks Preview" 4 of 5, "Snowflake Preview" 5 of 5. Each is read as a tab, selected | |
| 2.3.3 | Right to "Fabric portal" | Fabric opens in a window of its own, and focus stays on "Fabric portal, tab, selected, 2 of 5" | |
| 2.3.4 | On "Databricks Preview", Tab once | "Databricks views", then the view you used last. Right through them reads "Catalog Preview" 1 of 3, "Synced folders" 2 of 3 and "Volumes on this PC Preview" 3 of 3, each as a tab, selected | |
| 2.3.5 | On "Catalog Preview", Tab into the tree and press Enter on a catalog | "main, button, expanded". Focus stays on it, and Tab moves on to its schemas | |
| 2.3.6 | Back on "Your workspaces", in the table | A row's buttons read "Show items", "Pin to the top" and "Add to favorites" | |

### 2.4 OneLake

| # | Do | Expect | Result |
|---|---|---|---|
| 2.4.1 | Enter on "OneLake" in the rail | "OneLake, heading level 1" | |
| 2.4.2 | Tab to the tabs, then Right through them | "OneLake" tab list, then "Catalog" 1 of 3, "Shortcuts Preview" 2 of 3, "Access Preview" 3 of 3. Each is read as a tab, selected | |
| 2.4.3 | On "Access Preview", press H | "Access, heading level 1" | |
| 2.4.4 | On "Catalog", Tab to the search box | "Search the catalog, edit". While items load, "Loading items from all workspaces" is read once without moving focus | |

### 2.5 Data mesh

| # | Do | Expect | Result |
|---|---|---|---|
| 2.5.1 | Enter on "Data mesh" in the rail | "Data mesh, heading level 1" | |
| 2.5.2 | Tab to the tabs, then Right through them | "Data mesh" tab list, then "Home Preview" 1 of 4, "Products Preview" 2 of 4, "Requests Preview" 3 of 4, "Domains Preview" 4 of 4. Each is read as a tab, selected | |
| 2.5.3 | On "Home Preview", Tab to the View buttons | The one shown says so, for example "My team, toggle button, pressed" | |

### 2.6 Platform

| # | Do | Expect | Result |
|---|---|---|---|
| 2.6.1 | Enter on "Platform" in the rail | "Platform Preview, heading level 1" | |
| 2.6.2 | Tab to the tabs, then Right through them | "Platform" tab list, then "Overview" 1 of 4, "Set up" 2 of 4, "Govern" 3 of 4, "Settings" 4 of 4. Each is read as a tab, selected | |
| 2.6.3 | On "Set up", press Space | Focus stays on "Set up, tab, selected" | |
| 2.6.4 | On "Overview", Tab to the Environment group | "Dev", "Test" and "Prod" read as buttons in a group called Environment | |

### 2.7 Optimize

| # | Do | Expect | Result |
|---|---|---|---|
| 2.7.1 | Enter on "Optimize" in the rail | "Optimize Preview, heading level 1" | |
| 2.7.2 | Tab to the tabs, then Right through them | "Optimize views" tab list, then "Overview" 1 of 5, "Opportunities" 2 of 5, "Assessment" 3 of 5, "Cost and savings" 4 of 5, "Settings history" 5 of 5. Each is read as a tab, selected | |
| 2.7.3 | On "Assessment", Tab once | "Assessment views", then its selected tab with its position. Right and Left read "Excellence", "Opportunities" and "Gaps", 1 to 3 of 3 | |

### 2.8 Monitor

| # | Do | Expect | Result |
|---|---|---|---|
| 2.8.1 | Enter on "Monitor" in the rail | "Monitor, heading level 1" | |
| 2.8.2 | Tab to the tabs, then Right through them | "Monitor" tab list, then "KratosForge" 1 of 4, "Fabric" 2 of 4, "Databricks" 3 of 4, "Snowflake" 4 of 4. Each is read as a tab, selected | |
| 2.8.3 | On "KratosForge", Tab past the tabs | Each button group says which button is pressed, and "Problems first" reads as a checkbox with its state | |

### 2.9 Academy

| # | Do | Expect | Result |
|---|---|---|---|
| 2.9.1 | Enter on "Academy" in the rail | "Academy Preview, heading level 1" | |
| 2.9.2 | Tab to the tabs, then Right through them, then End and Home | "Academy" tab list, then "Home" 1 of 6, "Path" 2 of 6, "Practice" 3 of 6, "Assessments" 4 of 6, "Readiness" 5 of 6, "Portfolio" 6 of 6. Each is read as a tab, selected. End reads "Portfolio" again and Home reads "Home, tab, selected, 1 of 6" | |

### 2.10 Source control

| # | Do | Expect | Result |
|---|---|---|---|
| 2.10.1 | Enter on "Source control" in the rail | "Source control Preview, heading level 1" | |
| 2.10.2 | Wait for the page to load | "Loading…" is read once, then the page's content | |

### 2.11 Settings (bottom of the rail)

| # | Do | Expect | Result |
|---|---|---|---|
| 2.11.1 | Enter on "Settings" in the rail | "Settings, heading level 1" | |
| 2.11.2 | Tab to the tabs, then Right through them | "Settings" tab list, then "General" 1 of 5, "Connections Preview" 2 of 5, "Environment Preview" 3 of 5, "Integrations Preview" 4 of 5, "Platform parity Preview" 5 of 5. Each is read as a tab, selected | |
| 2.11.3 | On "General", Tab through the settings | Each switch or box reads its own label | |
| 2.11.4 | On "Connections Preview", Tab to a row's "Check" and press Enter | "Check dev, button", then the result is read once, for example "Ready, with problems. Signed in, but two things this connection names can't be used." Focus stays on that Check button | |
| 2.11.5 | On "Platform parity Preview", Tab to a cell and press Enter | The cell by its area, level and status, for example "Notebooks and Spark, Verified runtime equivalence: Partial, toggle button, pressed". Focus stays on it, and Narrator then says "The evidence for Notebooks and Spark, Verified runtime equivalence, is open below the matrix." | |

## 3. Dialogs (6 minutes)

Every dialog should read its title first ("…, dialog"), then the control focus landed on. While it's open, Tab should stay inside it. Esc should close it and Narrator should then read the button you started from.

A dialog with a sentence under its title (3.4) reads that sentence too, as it opens or after Caps Lock+0. If Narrator reads only the title and the focused button there, write F.

| # | How to open | Expect when it opens | Then | Result |
|---|---|---|---|---|
| 3.1 | Press **?** while focus isn't in a text box | "Keyboard shortcuts, dialog", then "Close, button" | In scan mode, H reads "Anywhere", "Moving around" and so on, and the table rows read the key and what it does | |
| 3.2 | Press Ctrl+K, type `report a problem`, press Enter | "Report a problem, dialog", then "Close, button" | Tab reaches "What happened, edit" and then "Sent with it…", which reads as a text box. Press Esc | |
| 3.3 | Home › All notebooks. On any notebook, open "More actions for *name*" and choose Rename… | Opening the menu reads "menu" and its first item. The dialog reads "Rename notebook, dialog", then "Name, edit", with the current name selected | Press Esc. Nothing is renamed | |
| 3.4 | On the same notebook, choose Delete… | "Delete *name*?, dialog", then the focused button. The sentence under the title should also be read, once on open or after Caps Lock+0 | **Press Cancel.** Nothing is deleted | |
| 3.5 | Press Ctrl+K and type `mon` | "Command bar, dialog", then "Command bar, edit" | Press Down arrow twice. Each result you move to is read, for example "Monitor". Press Esc | |

## 4. Messages that appear on their own (2 minutes)

| # | Do | Expect | Result |
|---|---|---|---|
| 4.1 | Create › Notebook. Type `1+1` in the first cell and run it with Shift+Enter | "Cell 1 succeeded" is read without focus moving | |
| 4.2 | In that notebook, type `1/0` in a cell and run it | "Cell 2 failed" is read without focus moving | |
| 4.3 | Note any message you saw at the bottom of the window during the pass (a toast) | It was read when it appeared. An error is read straight away. Other messages are read at the next pause | |

Delete the test notebook afterwards from All notebooks (More actions › Delete…). It exists only on this PC.

## When you're done

Send the table back, or paste the F rows with your notes. Each F becomes an issue, labelled for EA-030 in [REMEDIATION_BACKLOG.md](../audits/REMEDIATION_BACKLOG.md). The three rows expected to fail in the last version of this list (the page change, the dialog sentence and the command bar results) have since been fixed in the code, so they're expected to pass now.
