# App Studio

App Studio is in preview. Open it from **Create > Applications > App Studio**, or search for "App Studio" with Ctrl+K. Settings can hide it with the other preview features.

App Studio builds an application from a specification: its pages, components, measures, filters and theme, kept as one `app.json` file. Design changes that file through small changes it can undo, and every project keeps its history and its versions. The design behind it is in [Fabric App Studio](architecture/app-studio.md). The plan for building and deploying Microsoft Fabric Apps from App Studio is in the [App Studio program](app-studio/program/README.md).

## Create, open and import

- **Create an app**: give it a name, choose where it will run (a Power BI report, or a KratosForge app) and pick a template. The templates read sample data, so a new app previews at once.
- **Open an app**: every project on this PC, newest change first.
- **Import…**: an App Studio export (.zip) becomes a new project. Only the project's own files are taken, and they are checked for keys and passwords first.

Projects are folders under this PC's KratosForge data (`appstudio/projects/<name>.KFApp`).

## The workspace

- **Preview** draws the page on this PC with sample numbers. It is labelled as sample data: it shows the layout and how a slicer narrows the page, not your figures.
- **Design** changes the page: titles, what each component shows, its measure and width, adding and removing components and pages.
- **Spec** shows the specification, and any problems with it.
- **History** lists the versions you saved and every change. **Restore** keeps what's there now as a new version first.
- **Undo** and **Redo** step through changes. **Save version** keeps the app as it is. **More** has Save As (with history), Clone (without) and Export to Downloads.

## Model connections

**Model connections** (on App Studio's first page) is where you add your own AI model: Anthropic, OpenAI, Azure OpenAI, Gemini, Ollama on this PC, or an OpenAI-compatible server.

- A connection keeps where your key is, never the key: a Windows Credential Manager entry (`credman:KratosForge/<name>`, a Generic credential with the key as its password) or an environment variable (`env:KRATOSFORGE_<NAME>`, or the provider's own name such as `env:ANTHROPIC_API_KEY`). Ollama needs no key.
- **What this model may be sent** is your consent. Nothing is sent until you allow app context: your descriptions, the app's pages and components, and the semantic model's names, types and descriptions, with emails, tenant and site names and ids taken out first. Never rows. Measure formulas (DAX) go only when you tick them for one request, because a formula can hold literal business values such as a customer name or a price; emails and user names in paths are taken out of them too.
- **Spend limit**: with a monthly limit and prices set, a request that would pass the limit is refused, and you're warned at 80 %.
- **Test** reads the key and lists the models it can see. It spends no tokens and sends no app or data.
- Your organization can turn connections off, limit the providers and the addresses they reach, and stop sample rows being sent (the `appstudio_*` keys in the [policy file](azure-setup.md)). A connection the policy stops says why.

## Publish

**Publish…** makes the app a Power BI report in a Fabric workspace.

- It checks first, and the check writes nothing. It reads the app's semantic model, the workspace's name and the reports in it, and stops on anything the model doesn't have (a measure or a column), and on an app that still reads sample data. Anything Power BI will show differently (visual titles and theme colours aren't carried over yet) is listed.
- You choose the workspace (the model's own by default) and the report's name, then type the workspace's name to publish. One report is made, bound to that semantic model. Nothing else in Fabric changes.
- If a report with that name is already there, you're told whether this project published it, and it's replaced only when you tick **Replace that report**.
- If the app, the workspace or a report there changed after the check, you're shown the new check and asked again.
- Each attempt goes in the app's **History** with the workspace and report ids, never the definition or a token. If a publish fails part way, History says so, and a report it left behind is found and offered for replacing next time.
- When it's done, **Open in Power BI** or **Open in Embed Studio** shows the report.

Building and previewing use no capacity; viewing the published report uses the workspace's.

## Fabric App

**Fabric App…** (top right of App Studio's first page) opens a Microsoft Fabric App project on this PC: a code project with a site, an app database, functions and sign-in, described in its `rayfin/rayfin.yml` file. Nothing here deploys.

- **Open a Fabric App**: pick the folder that has the `rayfin` folder in it, with **Browse…** or by typing its path, then **Open**. Opening it reads its settings and runs nothing. Keep the project outside OneDrive. Fabric App tools don't support OneDrive folders, and preflight says so.
- **App setup** shows what `rayfin.yml` says: who the app is for, how people sign in, the app database, functions, the site, storage and data sources.
- **Where it deploys**: a workspace on Fabric capacity or trial, or a Power BI Pro workspace. Changing it runs the checks again. Picking a workspace for the dry run sets it for you.
- **Preflight** finds the problems Fabric would otherwise report only at deploy time, such as functions, file storage or a public site in a Power BI Pro workspace, a text field with no max length, or sign-in that's off. Each one says how to fix it. Errors block deploy. Warnings and info are things to know.
- **Trust this project…**: the project's Rayfin command-line tool comes with the project, from npm, so KratosForge runs it only after you trust the folder. Trust only a project you or your team made.
- **Get the app tools…** (once per Windows user): KratosForge downloads its own Node.js from nodejs.org and the Rayfin CLI from npm, checks each against the version and checksum pinned in this KratosForge build, and keeps them in its data folder (`app-tools`, left out of backups). Package scripts don't run, and nothing updates them later. A new KratosForge build brings new pins. After that you don't need Node.js installed yourself.
- **Tools on this PC** shows Node.js, Git, this project's Rayfin CLI and whether Rayfin is signed in. **Install packages** installs exactly what the project's `package-lock.json` lists, with package scripts turned off. It won't run in a project with no lockfile, or with a package fetched with Git, because npm would run that package's own scripts. **Sign in to Rayfin…** uses Rayfin's own sign-in tool from this project, which opens Microsoft's sign-in window.
- **Deploy dry run**: choose a workspace and **Run dry run**. Rayfin reads the workspace from Fabric and says what a deploy would do. Nothing is deployed. **Everything the CLI said** shows its full answer.

Deploying from KratosForge comes later, with a preview, the workspace's name typed, and history.

## Describe an app and ask for a change

With a model connection, App Studio's first page has **Describe an app**, and the workspace has **Ask for a change**.

- **Describe an app**: write what the app should do, choose your model, the data (sample data, or a semantic model in a workspace) and where it will run, then **Make a plan**. The page says exactly what is sent: your description and the data's names, types and descriptions, never rows. Emails, tenant and site names and ids are taken out first. Measure formulas (DAX) go only if you tick them for this request, with emails and user names in paths taken out. Your model answers with a plan; KratosForge keeps only what the data and the target support and lists what it left out. Nothing is made until you press **Build it**, and you can rename the app first.
- **Ask for a change**: say what should change. Your model sees the app's pages and components and the same names, and answers with named changes. KratosForge checks them and shows the change plan, with anything it left out. **Apply** saves it as one step that Undo takes back; **Discard** drops it. Anything the request didn't name stays exactly as it was, and a change planned before the app changed is refused.
