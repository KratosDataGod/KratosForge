"""UDF_Platform runs core.py and policy.py as ONE module (WR-826).

udf.function_app() joins the two files' source and execs it into a single namespace, so a
top-level name policy.py defines replaces core.py's own. On the PC the two stay separate modules,
so every other test passed while the live issue_keys failed: policy's _require_open(row) had
replaced core's _require_open(db), and issue_keys raised "'Db' object is not subscriptable".

These tests run the operations from the very source the function app carries, and refuse a name
the two files both define.
"""
from __future__ import annotations

import ast
import sqlite3
import types
from pathlib import Path

from fabric_desktop.central import udf

HERE = Path(udf.__file__).parent


def _defined(path: Path) -> set[str]:
    """The names a file binds at top level: defs, classes and plain assignments (not x[k] = ...)."""
    names: set[str] = set()
    for node in ast.parse(path.read_text(encoding="utf-8")).body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            names.add(node.name)
        elif isinstance(node, (ast.Assign, ast.AnnAssign)):
            for target in node.targets if isinstance(node, ast.Assign) else [node.target]:
                names.update(n.id for n in ast.walk(target) if isinstance(n, ast.Name)
                             and isinstance(n.ctx, ast.Store))
    return names


def test_core_and_policy_define_no_name_in_common():
    shared = _defined(HERE / "core.py") & _defined(HERE / "policy.py")
    assert not shared, f"policy.py would replace core.py's {sorted(shared)} inside UDF_Platform"


def _bundled_logic() -> types.ModuleType:
    """The platform logic exactly as the function app execs it."""
    tree = ast.parse(udf.function_app())
    source = next(ast.literal_eval(n.value) for n in tree.body if isinstance(n, ast.Assign)
                  and [ast.unparse(t) for t in n.targets] == ["_SOURCE"])
    module = types.ModuleType("platform_logic")
    exec(compile(source, "platform_logic.py", "exec"), module.__dict__)  # noqa: S102 - our own source
    return module


def test_issue_and_import_keys_work_in_the_bundled_logic():
    logic = _bundled_logic()
    db = logic.Db(sqlite3.connect(":memory:"), "sqlite")
    logic.ensure_schema(db)
    logic.claim_admin(db, "admin@contoso.com")
    logic.ensure_key_table(db, "customer", by="admin@contoso.com", business_key="customer_id")
    got = logic.issue_keys(db, "customer", ["b", "a"], by="admin@contoso.com")
    assert got["inserted"] == 2 and sorted(got["keys"]) == ["a", "b"]
    again = logic.issue_keys(db, "customer", ["a"], by="admin@contoso.com")
    assert again["keys"] == {"a": got["keys"]["a"]} and again["inserted"] == 0
    logic.import_keys(db, "product", [[7, "p7", "2026-01-01"]], by="admin@contoso.com")
    assert logic.issue_keys(db, "product", ["p7"], by="admin@contoso.com")["keys"] == {"p7": 7}


def test_the_bundled_policy_helpers_keep_their_own_shape():
    logic = _bundled_logic()
    assert logic._require_open.__code__.co_varnames[0] == "db"
    assert logic._date.__code__.co_argcount == 1 and logic._policy_date.__code__.co_argcount == 2
    assert logic._require_policy_open.__code__.co_varnames[0] == "row"
