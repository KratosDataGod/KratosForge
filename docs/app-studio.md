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

**Model connections** (on App Studio's first page) is where you add your own AI model: Anthropic, OpenAI, Azure OpenAI, Gemini, Mistral, Ollama on this PC, or an OpenAI-compatible server.

### Connect an AI (Preview)

Click the AI you use. There's nothing to type:

| Tile | How it signs in | What KratosForge keeps |
|---|---|---|
| Claude, ChatGPT, Gemini, Mistral | The provider's own key page opens in a KratosForge window. Sign in, create a key, and click the page's **Copy**. KratosForge picks up the key, checks it with the provider (no tokens spent) and closes the window. For Mistral, click **Use the key I copied**. | The key, in Windows Credential Manager as `KratosForge/appstudio-<tile>`. The page shows only its last four characters. |
| Microsoft Copilot models | The Microsoft account you signed in to KratosForge with. KratosForge lists the Azure OpenAI and Azure AI Foundry model deployments your account can see. You need the Cognitive Services OpenAI User role on the resource. | No key. The address and deployment only. |
| On this PC | Ollama, found on this PC. | Nothing secret. |

Then pick a model and click **Connect and test**. Nothing is sent to the model until you allow app context for the connection.

- Anthropic doesn't let other apps sign in with a Claude subscription, so Claude uses a Console key, which Anthropic bills. ChatGPT uses an OpenAI platform key until OpenAI admits KratosForge to Sign in with ChatGPT.
- The sign-in window shows only that provider's pages and its sign-in pages. It can't reach KratosForge's commands, open other windows or download files, and it keeps its own sign-in apart from KratosForge's.
- KratosForge reads the clipboard only while that window is open, and only acts on text that is wholly that provider's key. It clears the clipboard after saving, unless you copied something newer. Windows clipboard history (Win+V) may still hold the key. Clear it there if you use clipboard history.
- If your organization stops a provider, its tile says so and can't be clicked.
- **Add a connection by hand** is still there, for a server of your own or a key kept in an environment variable.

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
- **Get the app tools…** (once per Windows user): KratosForge downloads its own Node.js from nodejs.org and the Rayfin CLI from npm, checks each against the version and checksum pinned in this KratosForge build, and keeps them in its data folder (`app-tools`, left out of backups). Package scripts don't run, and nothing updates them later. A new KratosForge build brings new pins. After that you don't need Node.js installed yourself. When KratosForge runs a project's Rayfin CLI, its own Node.js folder comes first on that run's PATH, so the `node` and `npm` the CLI's build steps call are KratosForge's copies, not ones installed on the PC.
- **Tools on this PC** shows Node.js, Git, this project's Rayfin CLI and whether Rayfin is signed in. **Install packages** installs exactly what the project's `package-lock.json` lists, with package scripts turned off. It won't run in a project with no lockfile, or with a package fetched with Git, because npm would run that package's own scripts. **Sign in to Rayfin…** uses Rayfin's own sign-in tool from this project, which opens Microsoft's sign-in window.
- **Deploy**: choose a workspace and **Run dry run**. Rayfin reads the workspace from Fabric and says what a deploy would do. Nothing is deployed. **Everything the CLI said** shows its full answer.
- **Deploy to <workspace>…** (after a dry run of the same app and workspace in the last 30 minutes): type the workspace's name to confirm. In this Preview, App Studio deploys only to the test workspace `kf_tenant_test`. Every other workspace is refused before anything runs, because KratosForge can't tell whether a workspace that isn't marked Prod is safe to deploy to. The project's Rayfin CLI builds the app and deploys it (`rayfin up`) with its pages, data tables and sign-in. A schema change that would lose data stops instead of running, and App Studio never lets the CLI take over an app that runs as someone else. A workspace marked Prod is refused. Deploy to Prod through your release process. With the Rayfin CLI 2.1.0 that KratosForge pins, `--yes` only accepts its confirmation prompts. Its `up --help` says `--force` is what allows destructive data schema changes and that `--yes` does not authorize taking over an app's identity (`--allow-takeover`). KratosForge passes neither, and a new CLI pin checks this again. When the CLI names the app's Fabric page, **Open it in Fabric** opens it in KratosForge's Fabric view.
- **Ask for a change** (a trusted project, with a model connection): describe a change and **Propose a change**. First you see which files would be sent: the text of up to 12 of the app's files under `src` and `rayfin/data`, never data rows, `.env` files or the app's config. Nothing is sent until you choose **Send and propose**, each time. Your model's answer is checked here. Only files under `src` (pages and styles) and `.ts` files under `rayfin/data` (the data model) can change. `package.json`, `rayfin.yml`, lockfiles, `.npmrc`, `index.html`, `.env` files, build tool config files (`vite.config.*`, `tailwind.config.*`, `postcss.config.*` and other `*.config.*` files) and hidden files can't change, in any folder. A CSS change can't add an `@plugin`, `@config`, or an `@import` of anything but CSS, because those make the build run code. An edit that holds what looks like a key or password, or that is too large to show, is left out, and the message says why. **Show the changes** lists every line. Files under `rayfin/data` are marked "Runs on this PC at deploy and changes the app's Fabric tables", because the Rayfin CLI runs them when it builds the app. **Apply** saves exactly what was shown. Nothing builds or deploys, and the next deploy needs a new dry run. **Undo last change** first lists the files it puts back, and won't overwrite a file that changed after the change. Undo's records are kept in KratosForge's data folder, not in the project.


## Describe an app and ask for a change

With a model connection, App Studio's first page has **Describe an app**, and the workspace has **Ask for a change**.

- **Describe an app**: write what the app should do, choose your model, the data (sample data, or a semantic model in a workspace) and where it will run, then **Make a plan**. The page says exactly what is sent: your description and the data's names, types and descriptions, never rows. Emails, tenant and site names and ids are taken out first. Measure formulas (DAX) go only if you tick them for this request, with emails and user names in paths taken out. Your model answers with a plan; KratosForge keeps only what the data and the target support and lists what it left out. Nothing is made until you press **Build it**, and you can rename the app first.
- **Ask for a change**: say what should change. Your model sees the app's pages and components and the same names, and answers with named changes. KratosForge checks them and shows the change plan, with anything it left out. **Apply** saves it as one step that Undo takes back; **Discard** drops it. Anything the request didn't name stays exactly as it was, and a change planned before the app changed is refused.
