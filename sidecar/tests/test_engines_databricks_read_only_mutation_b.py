"""Mutation tests for engines/databricks_read_only.py (WR-1090), from docs/quality/mutation/batch-868.md.

A refused statement is named by its first word as written, a statement sqlglot can't read is quoted to its
first 60 characters, and the module keeps sqlglot's warnings (which quote the statement) off stderr even when
nothing else has set up sqlglot's logger."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest

from fabric_desktop.engines import databricks_read_only as ro
from fabric_desktop.engines.contract import Unsupported

SIDECAR = Path(__file__).resolve().parents[1]


def refusal(sql: str) -> str:
    with pytest.raises(Unsupported) as err:
        ro.check_statement(sql)
    return str(err.value)


@pytest.mark.parametrize(("sql", "name"), [("TRUNCATE TABLE t", "TRUNCATE"),
                                           ("LOAD DATA INPATH '/Volumes/x' INTO TABLE t", "LOAD")])
def test_a_refusal_names_the_first_word_not_sqlglots_class(sql, name):
    # sqlglot reads these as TruncateTable and LoadData; the message names the word the person wrote.
    assert refusal(sql).startswith(f"{name} isn't a read, and KratosForge sends only queries that read here")


def test_the_first_word_is_named_without_the_space_before_it():
    assert refusal("\n   GRANT SELECT ON TABLE t TO `someone`").startswith("GRANT isn't a read,")


def test_unreadable_sql_is_quoted_to_its_first_60_characters():
    sql = "  SELECT FROM WHERE ( " + "x" * 80
    quoted = sql.strip()[:60]
    assert len(quoted) == 60
    assert refusal(sql) == ("KratosForge sends only statements it can tell are reads here, and it couldn't read "
                            f"this one ({quoted}). Check its syntax.")


def test_importing_the_check_alone_keeps_sqlglot_warnings_off_stderr():
    # In a fresh interpreter nothing else has given sqlglot's logger a handler, so without the module's own
    # NullHandler, Python's last-resort handler would print sqlglot's warning, statement and all, to stderr.
    script = ("from fabric_desktop.engines import databricks_read_only as ro\n"
              "ro.check_statement(\"SHOW TABLES LIKE 'abc123'\")\n"
              "try:\n"
              "    ro.check_statement(\"OPTIMIZE t WHERE token = 'abc123'\")\n"
              "except ro.Unsupported:\n"
              "    print('refused')\n")
    env = dict(os.environ)
    env["PYTHONPATH"] = os.pathsep.join(p for p in (str(SIDECAR), env.get("PYTHONPATH", "")) if p)
    done = subprocess.run([sys.executable, "-c", script], cwd=SIDECAR, env=env, capture_output=True, text=True,
                          timeout=120, stdin=subprocess.DEVNULL)
    assert done.returncode == 0, done.stderr
    assert done.stdout.strip() == "refused"
    assert "abc123" not in done.stderr
