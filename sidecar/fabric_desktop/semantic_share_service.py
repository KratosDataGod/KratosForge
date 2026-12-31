"""Engine methods that share semantic findings (OSSIE-009a) with the central Optimize lakehouse.

``model_semantic_share_preview(env, names?)`` reads the environment's semantic models from Fabric (getDefinition
as TMSL, read only), shapes their metric conflicts, duplicate measures and duplicate tables with
``semantic_share.analysis_rows``, and returns what sharing would add, the Optimize consent step's own sentence
and the ``confirm`` for exactly those rows. It writes nothing.

``model_semantic_share(env, names?, approve?, confirm?)`` writes through the same consent step
(``_optimize_share_analysis``): without ``approve`` and the matching ``confirm`` it writes nothing and says what it
would add. The rows a preview showed are kept in memory on this PC, so the confirm from that preview shares exactly
what the person saw; with any other confirm, or after the engine restarts, the models are read again and the
person is asked again.

A model that can't be read is named and left out, and the run is then partial; at most
``semantic_share.MAX_MODELS`` models are read in one check.
"""

from __future__ import annotations

import datetime as dt
import logging
from typing import Any

from . import semantic_share
from .redact import describe

_log = logging.getLogger(__name__)
SOURCE = "the semantic models check"


class SemanticShareMixin:
    _semantic_share_shown: dict[str, dict[str, Any]] | None = None

    def _semantic_share_rows(self, env: str, names: list[str] | None) -> tuple[dict[str, Any], list[str]]:
        """The check's record_analysis rows, and the names of the models that couldn't be read."""
        _project, cfg = self._ossie_workspace(env)  # type: ignore[attr-defined]
        ws = str(cfg["workspace_id"])
        found = list(self.fabric.list_semantic_models(ws))  # type: ignore[attr-defined]
        if names:
            wanted = {str(n).strip() for n in names if str(n).strip()}
            missing = sorted(wanted - {str(m.get("displayName")) for m in found})
            if missing:
                raise LookupError(f"Not in {cfg.get('workspace_name') or 'the workspace'}: {', '.join(missing)}. Choose the models again.")
            found = [m for m in found if str(m.get("displayName")) in wanted]
        if not found:
            raise LookupError(f"There are no semantic models in {cfg.get('workspace_name') or 'the workspace'} to check.")
        if len(found) > semantic_share.MAX_MODELS:
            raise ValueError(f"{cfg.get('workspace_name') or 'The workspace'} has {len(found)} semantic models, and one check "
                             f"reads at most {semantic_share.MAX_MODELS}. Choose the models to check.")
        models, unread = [], []
        for m in found:
            try:
                bim = self._model_bim(ws, m)  # type: ignore[attr-defined]
            except Exception as exc:  # noqa: BLE001 - one model that can't be read is named, the rest are checked
                _log.info("Semantic check couldn't read a model: %s", describe(exc))
                unread.append(str(m.get("displayName") or m.get("id")))
                continue
            models.append({"workspace_id": ws, "item_id": str(m["id"]), "display_name": m.get("displayName"),
                           "definition": bim})
        if not models:
            raise RuntimeError("None of the semantic models could be read. Try again.")
        checked_at = dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")
        return semantic_share.analysis_rows(models, checked_at=checked_at, unread=unread), unread

    def model_semantic_share_preview(self, env: str = "test", names: list[str] | None = None) -> dict[str, Any]:
        """What sharing this check would add (findings, recommendations, items, workspaces), the consent step's own
        sentence (``text``), the ``confirm`` that shares exactly those rows, the lakehouse and this PC's access to
        it, the count per rule, and the models that couldn't be read (``unread``). Writes nothing."""
        rows, unread = self._semantic_share_rows(env, names)
        active = self.optimize_registry.active() or {}  # type: ignore[attr-defined]
        rules = {r: sum(f["rule_id"] == r for f in rows["findings"]) for r in
                 (semantic_share.RULE_CONFLICT, semantic_share.RULE_DUPLICATE_MEASURE, semantic_share.RULE_DUPLICATE_TABLE)}
        where = {"lakehouse": active.get("lakehouse_name") or "", "connected": bool(self.central_lakehouse()),  # type: ignore[attr-defined]
                 "access": active.get("access") or "", "rules": rules, "unread": unread}
        try:
            out = self._optimize_share_analysis(rows, SOURCE)  # type: ignore[attr-defined]
        except PermissionError as ask:
            would = getattr(ask, "would", None)
            if would is None:
                raise
            self._semantic_share_shown = {str(would["confirm"]): rows}  # only the latest preview
            return dict(would) | where | {"text": str(getattr(ask, "what", "") or ask)}
        return out | where | {"text": ""}

    def model_semantic_share(self, env: str = "test", names: list[str] | None = None, approve: bool = False,
                             confirm: str = "") -> dict[str, Any]:
        """Add the check's findings to the central Optimize lakehouse, so they show in Optimize > Opportunities.
        Without ``approve`` and the matching ``confirm`` it writes nothing and asks first; the rows carry no saving
        and no expression text."""
        rows = (self._semantic_share_shown or {}).get(confirm) if approve and confirm else None
        if rows is None:
            rows, _unread = self._semantic_share_rows(env, names)
        out = self._optimize_share_analysis(rows, SOURCE, approve=approve, confirm=confirm)  # type: ignore[attr-defined]
        self._semantic_share_shown = None
        return out
