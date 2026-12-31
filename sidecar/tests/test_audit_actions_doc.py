"""Every action the audit trail can name has its line in docs/audit-actions.md (WR-458).

An action is either an engine call the app window makes that isn't a read (``audit.audited``), or a
name the engine, the command line or the agent writes itself. The second kind is found by reading the
code for audit writes given a literal name, so a new one fails here until it is described in
.github/scripts/audit_actions.py and the page is generated again:

    cd sidecar && python ../.github/scripts/audit_actions.py > ../docs/audit-actions.md
"""

import ast
import importlib.util
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
PKG = ROOT / "sidecar" / "fabric_desktop"
DOC = ROOT / "docs" / "audit-actions.md"
_spec = importlib.util.spec_from_file_location("audit_actions", ROOT / ".github" / "scripts" / "audit_actions.py")
audit_actions = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(audit_actions)

# Calls that write an audit line. ``record`` on the audit log (``self.audit``, ``log``, ``audit``,
# ``AuditLog(folder)``) anywhere; and the helpers that take the action as their first argument and pass
# it on to that log, by the file they are called in. ``record`` alone is too common (versions.record,
# ev.record, usage.record) to count on any other receiver.
_RECEIVERS = ("audit", "log", "AuditLog")
_HELPERS = {"cli.py": {"note"}, "sql_exec.py": {"_audit"}, "editor_service.py": {"_editor_audit"},
            "pipeline_service.py": {"finished"}, "cloud_service.py": {"_audit_finished"},
            "service.py": {"_audit_sql_run", "_audit_finished"}, "retention.py": {"record"}}
_OUTCOMES = {"ok", "error", "started"}  # cli.py's backup note() takes the outcome first, not an action


def _receiver(func: ast.expr) -> str:
    node = func.value if isinstance(func, ast.Attribute) else None
    while isinstance(node, ast.Attribute):
        if node.attr in ("audit", "log"):
            return node.attr
        node = node.value
    if isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
        return node.func.id
    return node.id if isinstance(node, ast.Name) else ""


def _names(node: ast.expr, consts: dict[str, str]) -> set[str]:
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return {node.value}
    if isinstance(node, ast.IfExp):
        return _names(node.body, consts) | _names(node.orelse, consts)
    if isinstance(node, ast.Name) and node.id in consts:
        return {consts[node.id]}
    return set()


def written_by_name() -> set[str]:
    found: set[str] = set()
    for path in PKG.rglob("*.py"):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        consts = {t.id: n.value.value for n in tree.body if isinstance(n, ast.Assign)
                  and isinstance(n.value, ast.Constant) and isinstance(n.value.value, str)
                  for t in n.targets if isinstance(t, ast.Name)}
        for call in ast.walk(tree):
            if not isinstance(call, ast.Call) or not call.args:
                continue
            func = call.func
            name = func.attr if isinstance(func, ast.Attribute) else func.id if isinstance(func, ast.Name) else ""
            helper = name in _HELPERS.get(path.name, ()) and not (name == "record" and isinstance(func, ast.Attribute))
            on_log = name == "record" and isinstance(func, ast.Attribute) and any(w in _receiver(func) for w in _RECEIVERS)
            if helper or on_log:
                found |= _names(call.args[0], consts) - _OUTCOMES
    return found


def _rows() -> dict[str, int]:
    rows: dict[str, int] = {}
    text = DOC.read_text(encoding="utf-8")
    for line in text[text.index("## Actions written by name"):].splitlines():
        m = re.match(r"\| `([a-z][a-z0-9_]*)` \|", line)
        if m:
            rows[m.group(1)] = rows.get(m.group(1), 0) + 1
    return rows


def test_the_scan_finds_the_known_named_actions():
    """The scan itself works: it finds names written through each kind of call."""
    found = written_by_name()
    for name in ("agent_job", "audit_pruned", "editor_write_denied", "fabric_run_finished", "notice_not_delivered",
                 "pipeline_run_finished", "policy_file_changed", "policy_file_seen", "sql_execution", "run_schedule"):
        assert name in found, name


def test_every_action_written_by_name_is_described():
    missing = sorted(written_by_name() - set(audit_actions.ACTIONS))
    assert missing == [], f"describe these in ACTIONS in .github/scripts/audit_actions.py: {missing}"


def test_no_description_is_left_for_an_action_no_longer_written():
    stale = sorted(set(audit_actions.ACTIONS) - written_by_name())
    assert stale == [], f"no code writes these any more; take them out of ACTIONS: {stale}"


def test_every_action_has_its_line_on_the_page():
    rows = _rows()
    wanted = set(audit_actions.ACTIONS) | set(audit_actions.engine_actions())
    missing = sorted(wanted - set(rows))
    stale = sorted(set(rows) - wanted)
    assert missing == [] and stale == [], (
        f"docs/audit-actions.md is out of date (missing {missing}, no longer written {stale}); run "
        "python ../.github/scripts/audit_actions.py > ../docs/audit-actions.md from sidecar/")


def test_list_calls_and_reads_have_no_line():
    rows = _rows()
    assert not [r for r in rows if r.startswith("list_") and r not in audit_actions.ACTIONS]
    from fabric_desktop import audit
    assert not set(rows) & (audit.READ_ONLY - set(audit_actions.ACTIONS))


def test_the_page_is_what_the_generator_writes_now():
    """Every column, not just the names: a changed description, parameter or started rule shows here."""
    import contextlib
    import io

    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        audit_actions.main()
    assert out.getvalue() == DOC.read_text(encoding="utf-8"), (
        "docs/audit-actions.md is out of date; run "
        "python ../.github/scripts/audit_actions.py > ../docs/audit-actions.md from sidecar/")
