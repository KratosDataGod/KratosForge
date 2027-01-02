"""Academy (ACD-006/008 engine): certification packs, exercises, the learner's DuckDB workspaces and
readiness, for the Academy screens (Preview; the screens wait on their mockup).

Everything reads bundled content (academy/registry.py, academy/exercises.py) or works in a workspace
under ``<data>/academy`` (academy/lab.py). Nothing reads or writes OneLake, starts a Fabric job or sends
anything anywhere. A learner view never carries the reference solution or the planted wrong answers. An
exercise that passes is recorded in Profile as evidence for its exam objectives (progress.from_academy);
recording never changes the result.
"""

from __future__ import annotations

import datetime as dt
import logging
from typing import Any

from . import jsonfile, known_folders, progress
from .academy import appcontainer, catalog, exercises, lab, planstore, quizlab, readiness, registry, sandbox
from .learn import content as learn_content
from .redact import describe

_log = logging.getLogger(__name__)

METHODS = {"academy_catalog", "academy_exercise", "academy_start", "academy_save", "academy_run", "academy_validate",
           "academy_hint", "academy_explanation", "academy_reset", "academy_readiness", "academy_readiness_export",
           "academy_sandbox_status", "academy_plan", "academy_plan_make", "academy_plan_remove",
           "academy_certifications", "academy_certification",
           "academy_sandbox_remove_grants"}

_SUMMARY = ("id", "title", "objectives", "minutes", "mode", "class", "adapter", "status", "version")


def _summary(ex: dict[str, Any]) -> dict[str, Any]:
    return {k: ex.get(k) for k in _SUMMARY}


class AcademyMixin:

    def academy_catalog(self) -> dict[str, Any]:
        """Every certification pack: its published objectives (word for word, with weights and gap
        records), coverage counts and its exercises (summaries; drafts say so)."""
        out = []
        for pid in registry.learner_pack_ids():   # planned packs (objectives only) stay out of sight
            cert = registry.certification(pid)
            out.append({"pack": registry.pack(pid), "certification": cert, "coverage": registry.coverage(cert),
                        "exercises": [_summary(e) for e in exercises.exercises(pid)]})
        # Planned packs by name only, so the header's picker can list them as coming (they never open).
        planned = [{"id": pid, "title": str(registry.certification(pid).get("title") or pid)}
                   for pid in registry.pack_ids() if pid not in registry.learner_pack_ids()]
        return {"packs": out, "planned": planned, "lessons": self._academy_lessons()}

    def _academy_lessons(self) -> dict[str, dict[str, Any]]:
        """Learn's live lessons and labs by id, for the Lessons column on Path and Read first on an exercise
        (board 16, WR-762): title, kind, minutes and whether this PC has finished it (a module.complete row).
        Drafts stay on Learn. Finishing one is practice; it never counts as evidence for an objective."""
        done = {(r.get("ref") or {}).get("id") for r in progress.load(self._profile_path())["evidence"]  # type: ignore[attr-defined]
                if r.get("type") == "module.complete"}
        return {m["id"]: {"title": str(m.get("title") or ""), "kind": m.get("kind") or "module",
                          "minutes": m.get("minutes"), "done": m["id"] in done}
                for m in learn_content.modules(include_drafts=False)}

    def academy_exercise(self, pack_id: str, exercise_id: str) -> dict[str, Any]:
        """One exercise as the learner sees it: scenario, requirements, lesson, resources, how it's checked,
        the hint count and its workspace on this PC. Never the reference solution or the explanation
        (academy_explanation gives that, and notes it was opened)."""
        pid, eid = str(pack_id), str(exercise_id)
        ex = exercises.get(pid, eid)
        les = self._academy_lessons()
        lesson = ""
        if ex.get("lesson"):
            lesson = exercises.file_text(pid, eid, ex["lesson"])
        elif ex.get("uses"):
            module = learn_content.get(ex["uses"].split("/", 1)[0])
            lesson = learn_content.file_text(module["id"], module["lesson"])
        return {**_summary(ex), "objective_text": ex["objective_text"], "scenario": ex["scenario"],
                "prerequisites": list(ex.get("prerequisites") or []), "expected": ex.get("expected") or {},
                "read_first": [{"id": m, **les[m]} for m in ex.get("prerequisites") or [] if m in les],
                "lesson": lesson, "remediation": list(ex.get("remediation") or []), "reset": ex["reset"],
                "verification": exercises.label(ex), "hints": len(ex.get("hints") or []),
                "checks": [c["kind"] for c in ex["validation"]],
                "quiz": quizlab.view(quizlab.load(lab._grading_folder(pid, eid))) if ex["adapter"] == quizlab.ADAPTER else None,
                "workspace": lab.state(self.root, pid, eid) if ex["adapter"] in lab.LAB_ADAPTERS else None}  # type: ignore[attr-defined]

    def academy_start(self, pack_id: str, exercise_id: str) -> dict[str, Any]:
        """Make the exercise's workspace on this PC if it isn't there yet (kept across restarts)."""
        return lab.start(self.root, str(pack_id), str(exercise_id))  # type: ignore[attr-defined]

    def academy_save(self, pack_id: str, exercise_id: str, text: str) -> dict[str, Any]:
        lab.save(self.root, str(pack_id), str(exercise_id), str(text))  # type: ignore[attr-defined]
        return {"saved": True}

    def academy_run(self, pack_id: str, exercise_id: str, sql: str) -> dict[str, Any]:
        """The first rows of the learner's SQL, run in the workspace and rolled back; for a Python exercise,
        the script's status and output from the learner process (no sign-in, time and memory limits)."""
        return lab.run(self.root, str(pack_id), str(exercise_id), str(sql))  # type: ignore[attr-defined]

    def academy_validate(self, pack_id: str, exercise_id: str, answer: str | None = None) -> dict[str, Any]:
        """Run the exercise's validation. A pass of a published exercise is recorded in Profile against
        its objectives (``recorded``); recording never changes the result."""
        pid, eid = str(pack_id), str(exercise_id)
        result = lab.validate(self.root, pid, eid, None if answer is None else str(answer))  # type: ignore[attr-defined]
        result["recorded"] = False
        if result["passed"]:
            try:
                row = progress.from_academy(result, exercises.get(pid, eid), registry.certification(pid),
                                            hints_used=result["hints_used"], explanation_seen=result["explanation_seen"],
                                            answers_changed=result.get("answers_changed", False))
                self._progress_record(row)  # type: ignore[attr-defined]
                result["recorded"] = row is not None
            except Exception as exc:  # noqa: BLE001 - the profile must never change the validation's result
                _log.warning("Could not record the Academy exercise in Profile: %s", describe(exc))
        return result

    def academy_hint(self, pack_id: str, exercise_id: str, level: int = 1) -> dict[str, Any]:
        return lab.hint(self.root, str(pack_id), str(exercise_id), int(level))  # type: ignore[attr-defined]

    def academy_explanation(self, pack_id: str, exercise_id: str) -> dict[str, Any]:
        return lab.explanation(self.root, str(pack_id), str(exercise_id))  # type: ignore[attr-defined]

    def academy_reset(self, pack_id: str, exercise_id: str) -> dict[str, Any]:
        """Throw the workspace away, answer included, and make it again."""
        return lab.reset(self.root, str(pack_id), str(exercise_id))  # type: ignore[attr-defined]

    def academy_readiness(self, pack_id: str = "dp-700") -> dict[str, Any]:
        """Readiness by objective from this account's evidence: a labelled KratosForge estimate, never the
        vendor's score."""
        registry.learner_pack(str(pack_id))                 # a planned pack has nothing to be ready for yet
        return readiness.readiness(progress.load(self._profile_path()), str(pack_id))  # type: ignore[attr-defined]

    def academy_readiness_export(self, pack_id: str = "dp-700") -> dict[str, Any]:
        """Readiness > Export report: the readiness estimate as a new Markdown file in Downloads (never replaces
        one). Only what the Readiness tab shows; nothing is sent anywhere."""
        pid = str(pack_id)
        registry.learner_pack(pid)                          # before anything is written
        r = readiness.readiness(progress.load(self._profile_path()), pid)  # type: ignore[attr-defined]
        cert = registry.certification(pid)
        today = dt.date.today().isoformat()
        text = readiness.report(r, str(cert.get("title") or pid), today)
        folder = known_folders.export_folder()
        base = f"{pid.upper()} readiness {today}"
        with jsonfile.long_path_named(folder / f"{base}.md", "exported"):
            folder.mkdir(parents=True, exist_ok=True)
        for n in range(1, 1000):
            path = folder / (f"{base}.md" if n == 1 else f"{base} ({n}).md")
            try:
                with jsonfile.long_path_named(path, "exported"), open(path, "x", encoding="utf-8", newline="\n") as f:
                    f.write(text)
            except FileExistsError:
                continue
            return {"path": str(path)}
        raise ValueError("Couldn't find a free file name in Downloads for the report.")

    def academy_sandbox_status(self) -> dict[str, Any]:
        """For Settings: whether exercise scripts can and do run in an AppContainer on this PC (if not,
        why), and how many paths hold the runtime grant. Reads only."""
        return {**appcontainer.status(), "enabled": sandbox.USE_APPCONTAINER,
                "granted": appcontainer.granted_count(self.root)}  # type: ignore[attr-defined]

    def academy_sandbox_remove_grants(self) -> dict[str, Any]:
        """Settings > Advanced > Exercise sandbox: take the AppContainer's read permission off
        KratosForge's Python. ``{removed, failed}``; a folder Windows wouldn't change is listed, and
        the next exercise run grants it again. Audited (it changes permissions on this PC)."""
        return appcontainer.revoke_runtime(self.root)  # type: ignore[attr-defined]

    def _academy_plan_view(self, pid: str, profile: dict[str, Any] | None = None) -> dict[str, Any]:
        profile = progress.load(self._profile_path()) if profile is None else profile  # type: ignore[attr-defined]
        r = readiness.readiness(profile, pid)
        passed = sorted({e.split("/", 1)[-1] for o in r["objectives"] for m, v in o["measures"].items()
                         if m != "knowledge" for e in v})
        return {"plan": planstore.load(self.root, pid), "passed": passed,  # type: ignore[attr-defined]
                "today": dt.date.today().isoformat()}

    def academy_plan(self, pack_id: str = "dp-700") -> dict[str, Any]:
        """Home > Study plan: the learner's plan for a pack (None when there's none), the exercises already
        passed (ticked off in the week view) and today. Reads only."""
        return self._academy_plan_view(str(registry.learner_pack(str(pack_id))["id"]))

    def academy_plan_make(self, pack_id: str = "dp-700", hours_per_week: Any = 6, exam_date: Any = None,
                          template: Any = None) -> dict[str, Any]:
        """Make a study plan from today (planner.py, deterministic) with the pack's published exercises and
        this account's evidence, and keep it on this PC (replacing the pack's plan). Nothing is sent anywhere.
        ``exam_date`` (kept as the plan's ``target``) is a date, not an environment, so it isn't named target here."""
        pid = str(registry.learner_pack(str(pack_id))["id"])
        profile = progress.load(self._profile_path())  # type: ignore[attr-defined]
        doc = planstore.make(readiness.readiness(profile, pid), pid, today=dt.date.today().isoformat(),
                             hours_per_week=hours_per_week, target=exam_date, template=template)
        planstore.save(self.root, doc)  # type: ignore[attr-defined]
        return self._academy_plan_view(pid, profile)

    def academy_plan_remove(self, pack_id: str = "dp-700") -> dict[str, Any]:
        """Remove the pack's study plan from this PC. Evidence and exercises are untouched."""
        pid = str(registry.learner_pack(str(pack_id))["id"])
        return {"removed": planstore.remove(self.root, pid)}  # type: ignore[attr-defined]

    def _academy_proved(self) -> dict[str, set[str]]:
        """Objectives proved in each pack a learner can open, from Profile's evidence; a pack whose readiness
        can't be worked out counts nothing proved, and the catalog still shows."""
        profile = progress.load(self._profile_path())  # type: ignore[attr-defined]
        out: dict[str, set[str]] = {}
        for pid in registry.learner_pack_ids():
            try:
                out[pid] = {o["id"] for o in readiness.readiness(profile, pid)["objectives"] if o["state"] == "shown"}
            except Exception as exc:  # noqa: BLE001 - one pack's evidence never hides the catalog
                _log.warning("The certification catalog couldn't read %s's readiness: %s", pid, describe(exc))
        return out

    def academy_certifications(self) -> dict[str, Any]:
        """Path > Choose a certification: one card per pack, planned ones included (shown, never opened),
        with objectives proved, live exercises, questions and skills shared with other packs. Reads only."""
        return {"certifications": catalog.certifications(self._academy_proved())}

    def academy_certification(self, pack_id: str) -> dict[str, Any]:
        """One pack's skills measured word for word, the skills it shares with other packs (and whether you
        proved them there) and Academy's hours estimate. Works for a planned pack; reads only."""
        return catalog.detail(str(pack_id), self._academy_proved())
