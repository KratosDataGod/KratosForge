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
from .academy import appcontainer, exam, exercises, lab, review, reviewstore, quizlab, readiness, registry, sandbox
from .learn import content as learn_content
from .redact import describe

_log = logging.getLogger(__name__)

METHODS = {"academy_catalog", "academy_exercise", "academy_start", "academy_save", "academy_run", "academy_validate",
           "academy_hint", "academy_explanation", "academy_reset", "academy_readiness", "academy_readiness_export",
           "academy_sandbox_status", "academy_review", "academy_review_answer",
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
        return {"packs": out}

    def academy_exercise(self, pack_id: str, exercise_id: str) -> dict[str, Any]:
        """One exercise as the learner sees it: scenario, requirements, lesson, resources, how it's checked,
        the hint count and its workspace on this PC. Never the reference solution or the explanation
        (academy_explanation gives that, and notes it was opened)."""
        pid, eid = str(pack_id), str(exercise_id)
        ex = exercises.get(pid, eid)
        lesson = ""
        if ex.get("lesson"):
            lesson = exercises.file_text(pid, eid, ex["lesson"])
        elif ex.get("uses"):
            module = learn_content.get(ex["uses"].split("/", 1)[0])
            lesson = learn_content.file_text(module["id"], module["lesson"])
        return {**_summary(ex), "objective_text": ex["objective_text"], "scenario": ex["scenario"],
                "prerequisites": list(ex.get("prerequisites") or []), "expected": ex.get("expected") or {},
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

    def _academy_review_view(self, pid: str, state: dict[str, Any], bank: dict[str, Any], today: str) -> dict[str, Any]:
        tomorrow = (dt.date.fromisoformat(today) + dt.timedelta(days=1)).isoformat()
        due = reviewstore.due_questions(state, pid, bank, today)
        summ = review.summary(state, today)
        mine = {k.split(":", 1)[1]: v for k, v in summ["objectives"].items() if k.startswith(f"{pid}:")}
        kinds: dict[str, dict[str, int]] = {}
        for v in state["items"].values():
            if v["objective"].startswith(f"{pid}:"):
                k = kinds.setdefault(v["objective"].split(":", 1)[1], {"question": 0, "exercise": 0})
                k[v["kind"]] += 1
        cert = registry.certification(pid)
        texts = {o["id"]: o.get("text") for o in registry.objectives(cert)}
        return {"pack": pid, "today": today, "due": due[:reviewstore.DUE_SHOWN], "due_count": len(due),
                "tomorrow": len(reviewstore.due_questions(state, pid, bank, tomorrow)) - len(due),
                "boxes": reviewstore.boxes(state, pid), "items": sum(b["items"] for b in reviewstore.boxes(state, pid)),
                "objectives": [{"id": oid, "text": texts.get(oid), **v, "questions": kinds.get(oid, {}).get("question", 0),
                                "exercises": kinds.get(oid, {}).get("exercise", 0)} for oid, v in sorted(mine.items())],
                "weak": [{"objective": w["objective"].split(":", 1)[1], "text": texts.get(w["objective"].split(":", 1)[1]),
                          "wrong": w["wrong"]} for w in summ["weak"] if w["objective"].startswith(f"{pid}:")],
                "notice": bank.get("notice")}

    def academy_review(self, pack_id: str = "dp-700") -> dict[str, Any]:
        """Assessments > Review: the questions due today (never which option is right), where the pack's items
        sit, recognized and did it by objective and the weak objectives. Questions from finished exams that
        aren't in review yet are added first (the one write; this PC only)."""
        pid = str(registry.learner_pack(str(pack_id))["id"])
        today = dt.date.today().isoformat()
        bank = exam.load_bank(pid)
        root = self.root  # type: ignore[attr-defined]
        try:
            state, can_save = reviewstore.load_for_save(root), True
        except OSError as exc:           # out of reach: shown from what can be read, nothing saved
            _log.warning("Spaced review can't save right now: %s", describe(exc))
            state, can_save = reviewstore.load(root), False
        synced, changed = reviewstore.sync(state, pid, reviewstore.exam_store(root).finished(pid), bank)
        if changed and can_save:
            try:
                reviewstore.save(root, synced)
            except OSError as exc:       # shown anyway; added again next time
                _log.warning("Spaced review couldn't be saved: %s", describe(exc))
        return self._academy_review_view(pid, synced, bank, today)

    def academy_review_answer(self, pack_id: str, item: str, choice: list[str], confidence: str) -> dict[str, Any]:
        """Check one review answer against the shipped bank, record it with its confidence and keep the history
        on this PC. Only a right answer you were sure of moves the question to a longer gap."""
        pid = str(registry.learner_pack(str(pack_id))["id"])
        today = dt.date.today().isoformat()
        bank = exam.load_bank(pid)
        state = reviewstore.load_for_save(self.root)  # type: ignore[attr-defined]
        state, result = reviewstore.answer(state, pid, item, choice, confidence, bank, today)
        reviewstore.save(self.root, state)  # type: ignore[attr-defined]
        return result
