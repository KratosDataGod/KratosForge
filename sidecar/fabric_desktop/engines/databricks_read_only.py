"""Which Databricks SQL statements a read-only caller may send (WR-1090, Preview).

The Databricks SQL engine (engines/databricks_sql.py) runs whatever a notebook cell holds, writes
included, as Databricks notebooks do. A caller that promises to only read (the SQL page's "Runs on"
picker for a Databricks SQL warehouse) opens its session with ``options={"read_only": True}``, and
then every statement of a cell, and the one a Plan explains, is checked here before anything is sent.

The check reads each statement with sqlglot (Databricks dialect) and judges the parsed root, never the
first word, because Databricks takes ``WITH ... INSERT INTO`` as an INSERT. It lets through:

    queries      SELECT, WITH ... SELECT, FROM ... SELECT, set operations (UNION, ...), VALUES
    SHOW         any SHOW (they only list)
    DESCRIBE     DESCRIBE / DESC, including DESCRIBE HISTORY and DESCRIBE DETAIL
    EXPLAIN      EXPLAIN [EXTENDED | FORMATTED | ...] statement: Databricks plans it without running it

and refuses everything else by name: INSERT, UPDATE, DELETE, MERGE, COPY INTO, CREATE, DROP, ALTER,
CALL, EXECUTE IMMEDIATE, OPTIMIZE, VACUUM, REFRESH, CACHE, ANALYZE, SET, USE, DECLARE and the rest. A
query that holds a write anywhere inside it, SELECT ... INTO, SELECT ... FOR UPDATE, and a query that
calls ``http_request`` (it sends a request through a Unity Catalog connection) are refused too. SQL
sqlglot can't read is refused rather than guessed read-only.

The check reads the SQL only. What the sign-in may do on the warehouse is still up to Databricks: a
token that can write keeps that right outside KratosForge.
"""

from __future__ import annotations

import logging
import re

from .contract import Unsupported

# sqlglot warns, quoting the statement, when it reads one as a bare command (SHOW, OPTIMIZE ...). With
# no handler of its own that reached stderr, which the shell keeps in sidecar.log (as sql.py does).
_sqlglot_log = logging.getLogger("sqlglot")
if not _sqlglot_log.handlers:
    _sqlglot_log.addHandler(logging.NullHandler())

READ_ONLY = "SELECT, WITH, SHOW, DESCRIBE and EXPLAIN"
# Commands sqlglot keeps as text (exp.Command) that only list or plan. EXPLAIN plans its statement
# without running it, so its tail isn't checked.
_READING_COMMANDS = ("SHOW", "EXPLAIN")
# Functions a query can't call here: http_request reaches outside the warehouse, and reflect, java_method
# and try_reflect call Java methods, which can do anything a write can.
_OUTSIDE_FUNCTIONS = {"HTTP_REQUEST": "sends a request outside the warehouse",
                      "REFLECT": "calls a Java method", "JAVA_METHOD": "calls a Java method",
                      "TRY_REFLECT": "calls a Java method"}


def _first_word(text: str) -> str:
    word = re.match(r"\s*([A-Za-z_]+)", text)
    return word.group(1).upper() if word else "This statement"


def _refused(name: str) -> Unsupported:
    return Unsupported(f"{name} isn't a read, and KratosForge sends only queries that read here ({READ_ONLY}). "
                       "Run it in Databricks, or in a notebook on this warehouse.")


def _locks_refused(name: str) -> Unsupported:
    """A row lock reads too, so it isn't called a write: it's refused because it locks what it reads."""
    return Unsupported(f"{name} locks the rows it reads, so it isn't a plain read. KratosForge sends only queries "
                       f"that just read here ({READ_ONLY}). Run it in Databricks, or in a notebook on this warehouse.")


def _writes() -> tuple[type, ...]:
    from sqlglot import exp
    return tuple(getattr(exp, n) for n in ("Insert", "Update", "Delete", "Merge", "Copy", "Create", "Drop",
                                           "Alter", "Command", "Set", "Use", "Cache", "Uncache", "Refresh",
                                           "Analyze", "Declare", "TruncateTable", "LoadData") if hasattr(exp, n))


def check_statement(text: str) -> None:
    """Raises Unsupported, naming the statement, unless ``text`` (one statement) only reads."""
    import sqlglot
    from sqlglot import exp
    from sqlglot.errors import ErrorLevel

    try:
        tree = sqlglot.parse_one(text, read="databricks", error_level=ErrorLevel.RAISE)
    except Exception:  # noqa: BLE001 - unreadable SQL is refused, never guessed read-only
        raise Unsupported("KratosForge sends only statements it can tell are reads here, and it couldn't read "
                          f"this one ({text.strip()[:60]}). Check its syntax.") from None
    if tree is None:
        raise Unsupported("The statement has no SQL to run.")
    if isinstance(tree, exp.Command):
        word = str(tree.this).upper()
        if word in _READING_COMMANDS:
            return
        if word == "EXECUTE":
            word = "EXECUTE IMMEDIATE"
        raise _refused(word or _first_word(text))
    if isinstance(tree, exp.Describe):
        return
    if not isinstance(tree, (exp.Query, exp.Values)):
        name = _first_word(text)
        raise _refused(type(tree).__name__.upper() if name in ("WITH", "FROM", "This statement") else name)
    if isinstance(tree, exp.Select) and tree.args.get("into"):
        raise _refused("SELECT ... INTO")
    locks = tree.args.get("locks")
    if locks:
        raise _locks_refused("SELECT ... FOR UPDATE" if any(lock.args.get("update") for lock in locks)
                       else "SELECT ... FOR SHARE")
    inner = tree.find(*_writes())
    if inner is not None:
        raise _refused(f"A query holding {type(inner).__name__.upper()}")
    for f in tree.find_all(exp.Anonymous):
        name = str(f.name).upper()
        if name == "SECRET":  # a sqlglot without exp.Secret reads secret() as an unknown function
            raise _secret_refused()
        does = _OUTSIDE_FUNCTIONS.get(name)
        if does:
            raise Unsupported(f"{str(f.name).lower()} {does}, so KratosForge doesn't send it from here. "
                              "Run it in Databricks.")
    secret = getattr(exp, "Secret", None)
    if secret is not None and tree.find(secret) is not None:
        raise _secret_refused()


def _secret_refused() -> Unsupported:
    return Unsupported("secret puts a secret's value in the result, so KratosForge doesn't send it from here. "
                       "Run it in Databricks.")


def read_only_statements(code: str) -> list[str]:
    """``code``'s statements as written, each checked with check_statement before any is sent."""
    from .databricks_sql import split_statements

    statements = split_statements(code)
    for text in statements:
        check_statement(text)
    return statements
