# Academy (Preview)

**Academy** is at the bottom of the left rail, above Source control and Settings, where Learn used to
be. It prepares you for a certification, starting with DP-700 (Implementing Data Engineering Solutions
Using Microsoft Fabric), with exercises you do on this PC. Each exercise says how your work is checked
and what a pass does and doesn't prove.

Everything runs on this PC with data generated here. An exercise never reads or writes OneLake, never
starts a Fabric job and never publishes anything to Fabric.

## The tabs

**Certification**, at the top of every tab, picks the certification the whole page is about. Certifications that are still planned (DP-600, PL-300, DP-900) are listed under *Coming soon*, but you can't choose them yet.

| Tab | What it shows |
| --- | --- |
| Home | Your next exercise, each exam domain's progress, where Learn's lessons and your rank went, and what's recommended next. **Take a diagnostic** opens the diagnostic screen in Assessments. **Open the study plan** makes a week-by-week plan to an exam date, for 7 to 90 days or at your own pace, from the hours you have each week (15% is kept for review). It leaves out what you've proved, puts heavier domains and weaker objectives first, mixes topics each week and ends with a practice exam when it fits. When it doesn't fit, it says what's left over and the hours a week that would fit. The plan is kept on this PC until you plan again or remove it. Nothing is sent anywhere |
| Path | **Choose a certification** shows a card for each certification: how many objectives you've proved, its exercises and questions. **Open** makes it your path. A *Planned* certification (DP-600, PL-300, DP-900) has no exercises yet, and **See objectives** lists its objectives word for word, the skills it shares with your path and KratosForge's own hours estimate. Below the cards are your path's objectives, word for word from the study guide and listed by domain, each with the best evidence you have, its status, the Learn lessons that teach it and its exercises. A lesson opens in Learn with a button back to the objective. Lessons are practice: finishing one doesn't count as evidence. An exercise that has lessons to read first lists them under **New to this? Read first**. The Databricks Certified Data Engineer Associate is a *Draft* because its exercises are still being written. **Show only what's left** hides the objectives you've proved |
| Practice | The published exercises, and Learn's lessons and labs with your progress kept |
| Assessments | A practice exam, a domain diagnostic and objective drills, from KratosForge's own questions ([Assessments](academy/assessments.md)) |
| Readiness | A dashboard of six separate measures: knowledge, guided, independent, troubleshooting, verified on the platform, and retention. Totals and your next exercise; how many of each domain's objectives meet each measure (choose a domain to see its objectives); strengths, weaknesses and what's left. **Export report** saves it as a new Markdown file in Downloads |
| Portfolio | Completion certificates (Preview, below), the exercises you've passed and what each counts for, with a link to your rank, achievements and profile picture in Profile |

## How work is checked

| Label | Meaning |
| --- | --- |
| LOCAL VERIFIED | Your work ran on this PC and passed its checks |
| SIMULATED | Checked against a model of the service, not the service itself |
| FABRIC VERIFIED | Ran in your own Fabric workspace. Not available yet |
| KNOWLEDGE ONLY | Questions; nothing ran |

A pass on this PC never claims to be a pass in Fabric. An objective that only Fabric can show stays
**Practiced · needs Fabric** until you pass a FABRIC VERIFIED exercise for it.

## An exercise

Open an exercise from Home, Path or Practice and choose **Start the exercise**. That makes a folder for
it under this PC's KratosForge data (`academy/<certification>/<exercise>`) with the exercise's
generated data and your answer, which is saved as you type and kept after a restart.

- **Run** (Ctrl+Enter or F5) runs your SQL and shows the first rows. Changes are undone after each run.
- An answer over 1 MB isn't run or checked, and a Databricks SQL answer over 100,000 characters isn't either;
  an exercise answer is much smaller.
- **Check my work** runs the exercise's checks on a fresh copy of its data. A pass is recorded in
  Profile for the exercise's objectives, with how many hints you used.
- **Hints** go from a nudge to nearly the answer. A challenge passed with more than one hint, or after
  opening the explanation, doesn't count as independent. Neither does a quiz passed after changing an answer
  that was already checked.
- **…** has **Compare with the expected result** and **Reset the exercise**, which asks first because it
  throws your answer away. Reset keeps the hints you used, the explanation you opened and the quiz answers you
  changed, so a pass after Reset still isn't independent, until the exercise gets a new version.

The **ⓘ** in the title bar opens **How this works** for the exercise: what Run and Check my work do
for this kind of exercise, what its label means, what your answer can reach and what's recorded.

The panel beside the editor has **Task** (the scenario, requirements, how it's checked and the
lesson), **Hints** and **Check** (each check's result, what it proves and doesn't, the explanation once
you've passed, and what was recorded).

## Where your exercise code runs

Your exercise code runs on this PC in its own limited process, with time, memory and output limits, and it can
see only the exercise's folder. On Windows, exercise scripts also run in a Windows AppContainer by default (Delta and PySpark exercises use the limited process only).
To allow that, KratosForge gives its own exercise sandbox read access to the engine's Python. **Settings > Advanced
> Exercise sandbox** shows whether the AppContainer is on and how many folders hold that permission.
**Remove exercise permissions** takes the permission away after asking; it can't run while an exercise is running,
and the next exercise you run adds it back. How the sandbox works is in
[Grading sandbox](academy/grading-sandbox.md).

## Readiness is an estimate

On the Readiness dashboard, Knowledge counts as met for an objective once at least 2 of its questions are
answered with 75% of the points right. The other measures each need an exercise passed that way, and
verified on the platform counts only the objectives that need it. Strengths are proved objectives, then
those meeting the most measures. Weaknesses are objectives with under half of their question points right,
then started objectives with no exercise passed.

Readiness is KratosForge's own estimate from the evidence on this PC. It isn't Microsoft's score and it
doesn't promise a pass. Results stay tied to the version of the study guide they were earned under;
when the guide changes, earlier results are kept as they were.

Academy uses KratosForge's own exercises and questions, never real exam questions.

The plan behind Academy is in [Academy plan](academy/README.md).

## Completion certificates (Preview)

Academy > Portfolio > **Certificates** shows what you need to do for a path's completion certificate: pass
every hands-on exercise on the path (LOCAL VERIFIED) and score 70% or more on one practice exam (SIMULATED).
Only a path out of Experimental gives certificates; today that's DP-700. Training, practice and exams stay
free in every edition; certificates are planned for Academy Plus.

A certificate is signed once by KratosForge's certificate service, which isn't set up yet, so **Get
certificate** says so and sends nothing. It will receive only what the certificate prints: the name you type,
the path, the date and your score, plus an anonymous ID, never your email address. **Check a certificate**
opens a certificate file someone sent you and checks it on this PC, without going online: genuine, changed,
or not issued by KratosForge.

A certificate is a KratosForge Academy completion record. It isn't a Microsoft, Databricks or Snowflake
certification and isn't endorsed by them. It says that the exercises were checked by the app on the
learner's PC and that the practice exam wasn't proctored.
