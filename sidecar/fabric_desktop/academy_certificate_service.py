"""Academy > Portfolio > Certificates (WR-1242, Preview; mockup approved by Chris 2026-12-28).

A completion certificate shows a learner finished a KratosForge Academy path: every published hands-on
exercise passed (LOCAL VERIFIED) and one practice exam at ``EXAM_PASS`` percent or more (SIMULATED). Only a
path whose training is out of Experimental in the commercial catalog gives certificates.

Certificates are signed once by KratosForge's certificate service and then checked offline by anyone
(commercial/certificate_file.py). That service isn't set up yet, so asking for one changes nothing and says
so, without going online. Training stays free; certificates are Academy Plus in the catalog, and in
Community Preview nothing is blocked. Reads the learner's profile and exam results; never sends anything.
"""

from __future__ import annotations

import math
from pathlib import Path
from typing import Any

from . import jsonfile, known_folders, progress
from .academy import exercises, registry
from .commercial import catalog as cat
from .commercial import certificate_file as cf

METHODS = {"academy_certificates", "academy_certificate_request", "academy_certificate_check", "academy_certificate_save"}

EXAM_PASS = 70
# Which catalog capability is each path's training: its readiness decides whether the path gives certificates.
PATH_FEATURES = {"dp-700": "academy.dp700.training", "dp-600": "academy.dp600.training",
                 "pl-300": "academy.pl300.training", "dp-900": "academy.dp900.training",
                 "dbx-de-associate": "academy.databricks.de_associate"}
NOT_YET = ("concept", "experimental")


def _kept_folder() -> Path:
    from .service import data_dir  # service imports this module
    return data_dir() / "academy" / "certificates"


def kept(pack_id: str | None = None) -> list[dict[str, Any]]:
    """Certificates kept on this PC that still check out (a changed file is left out), newest first."""
    folder = _kept_folder()
    out = []
    for f in sorted(folder.glob("kfc_*.json")) if folder.is_dir() else []:
        try:
            if f.stat().st_size > cf.MAX_BYTES:
                continue
            check = cf.verify(f.read_bytes())
        except OSError:
            continue
        if check.ok and check.certificate and (pack_id is None or check.certificate["path"] == pack_id):
            out.append(check.as_dict()["certificate"])
    return sorted(out, key=lambda c: c["issued_at"], reverse=True)


def path_gives_certificates(pack_id: str) -> bool:
    feature = cat.load().feature(PATH_FEATURES.get(pack_id, ""))
    return feature is not None and feature.readiness not in NOT_YET


class AcademyCertificateMixin:

    def _certificate_progress(self, pack_id: str) -> dict[str, Any]:
        live = {e["id"] for e in exercises.exercises(pack_id) if e.get("status") == "live"}
        passed = set()
        for r in progress.included(progress.load(self._profile_path())):  # type: ignore[attr-defined]
            ref = str((r.get("ref") or {}).get("id") or "")
            if r.get("type") == "academy.exercise" and r.get("verdict") == "passed" and ref.startswith(f"{pack_id}/"):
                passed.add(ref.split("/", 1)[1])
        scores = [s.get("result", {}).get("percent") for s in self._exam_store().finished(pack_id)  # type: ignore[attr-defined]
                  if s.get("kind") == "practice"]
        raw = max((float(p) for p in scores if isinstance(p, (int, float)) and not isinstance(p, bool) and math.isfinite(p)),
                  default=None)
        # Rounded down for showing, so the shown score never passes the bar when the real one doesn't.
        best = math.floor(raw) if raw is not None else None
        done = len(passed & live)
        return {"exercises_passed": done, "exercises_total": len(live), "best_exam_percent": best, "exam_pass": EXAM_PASS,
                "exercises_done": bool(live) and done == len(live), "exam_done": raw is not None and raw >= EXAM_PASS}

    def academy_certificates(self, pack: str = "dp-700") -> dict[str, Any]:
        """The Certificates card for one path: whether it gives certificates, the two requirements and how far
        the learner is, and the certificates kept on this PC. Reads only."""
        pid = str(pack)
        registry.learner_pack(pid)
        cert = registry.certification(pid)
        req = self._certificate_progress(pid)
        return {"pack": pid, "title": str(cert.get("title") or pid), "gives_certificates": path_gives_certificates(pid),
                "requirements": req, "complete": req["exercises_done"] and req["exam_done"],
                "service": "not_set_up", "kept": kept(pid), "disclaimer": cf.DISCLAIMER}

    def academy_certificate_request(self, pack: str, name: str) -> dict[str, Any]:
        """Get certificate. Checks the name and that the path is finished, then says the certificate service
        isn't set up yet. Sends nothing and keeps nothing."""
        pid = str(pack)
        registry.learner_pack(pid)
        if cf.clean_name(name) is None:
            return {"result": "bad_name"}
        if not path_gives_certificates(pid):
            return {"result": "path_not_ready"}
        req = self._certificate_progress(pid)
        if not (req["exercises_done"] and req["exam_done"]):
            return {"result": "not_complete"}
        return {"result": "service_unavailable"}

    def academy_certificate_check(self, content: str) -> dict[str, Any]:
        """Check a certificate file someone sent: genuine, changed or not from KratosForge. Reads only."""
        return cf.verify(str(content)).as_dict()

    def academy_certificate_save(self, certificate_id: str) -> dict[str, Any]:
        """Save certificate file: a kept certificate, as signed, to a new file in Downloads (never replaces one)."""
        cid = str(certificate_id)
        if not cf.CERTIFICATE_ID.fullmatch(cid):
            raise ValueError("That isn't a certificate ID.")
        src = _kept_folder() / f"{cid}.json"
        data = src.read_bytes() if src.is_file() and src.stat().st_size <= cf.MAX_BYTES else b""
        check = cf.verify(data)
        if not check.ok or not check.certificate or check.certificate["certificate_id"] != cid:
            raise ValueError("That certificate isn't on this PC, or its file was changed.")
        folder = known_folders.export_folder()
        base = f"{check.certificate['path'].upper()} certificate {check.certificate['completed_on']}"
        with jsonfile.long_path_named(folder / f"{base}.json", "exported"):
            folder.mkdir(parents=True, exist_ok=True)
        for n in range(1, 1000):
            path = folder / (f"{base}.json" if n == 1 else f"{base} ({n}).json")
            try:
                with jsonfile.long_path_named(path, "exported"), open(path, "xb") as f:
                    f.write(data)
            except FileExistsError:
                continue
            return {"path": str(path)}
        raise ValueError("Couldn't find a free file name in Downloads for the certificate.")
