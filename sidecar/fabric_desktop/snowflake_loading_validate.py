"""Snowflake stages, file formats and COPY INTO, written and checked on this PC (SF-009, Preview).

``validate(sql)`` reads CREATE STAGE, CREATE FILE FORMAT, COPY INTO <table> (loading), COPY INTO
<location> (unloading), PUT and GET statements and returns, for each, its kind, its name, the
properties it sets and what's wrong with it. Nothing is sent anywhere and nothing runs: this is a local
check of the documented syntax and rules, not Snowflake's own, and every result says so (``LABEL``,
shared with the SF-008 check in ``snowflake_objects_validate``). Running the statements comes later,
through the SF-003 engine after a confirm.

It is a sibling of ``snowflake_objects_validate`` and reuses its token cursor, its name rules, its
statement splitter and its ``Result``. sqlglot (Snowflake dialect) tokenizes everything, and a small
strict parser walks the clauses: a clause or an option it doesn't know is an error that names it,
never skipped. A COPY transform's SELECT and an unload's query are parsed as Snowflake SQL with sqlglot.

The rules come from Snowflake's documentation, read on 2026-11-23: CREATE STAGE, CREATE FILE FORMAT,
COPY INTO <table>, COPY INTO <location>, PUT, GET, and the SQL API's introduction, which lists PUT and
GET as commands the SQL API doesn't support. Across statements, a COPY, a PUT or a GET that names a
stage, and a COPY or a stage that names a file format, resolve to one created in the same set, or the
name is reported as one that must already exist on Snowflake.

Secrets: an inline AWS_KEY_ID, AWS_SECRET_KEY, AWS_TOKEN, AZURE_SAS_TOKEN or MASTER_KEY, and a query
string on a storage address (where a SAS token travels), never appear in a result. Their values are
replaced with ``[removed]`` in the statement text, the properties and the findings, and everything a
result holds is also run through the app's redactor (``redact.secrets``). Inline keys are an error that
recommends a storage integration.

Messages are plain sentences that say what to do next.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

from sqlglot import exp
from sqlglot.dialects.snowflake import Snowflake
from sqlglot.errors import TokenError
from sqlglot.tokens import Token, TokenType

from . import redact
from .snowflake_objects_validate import (
    _STRINGS,
    ERROR,
    LABEL,
    WARNING,
    Finding,
    Result,
    _Cursor,
    _is_property,
    _Name,
    _name,
    _parse,
    _properties_into,
    _split,
    _Stop,
    _tags,
    _Val,
)

__all__ = ["ERROR", "LABEL", "REMOVED", "WARNING", "Finding", "Result", "validate"]

REMOVED = redact.REMOVED
MAX_FILES = 1000
MAX_UNLOAD_FILE_SIZE = 5_368_709_120  # 5 GB
MAX_DELIMITER = 20
# Credentials whose value is a secret. AWS_ROLE (an ARN) and KMS_KEY_ID (a key's id) aren't.
SECRET_KEYS = ("AWS_KEY_ID", "AWS_SECRET_KEY", "AWS_TOKEN", "AZURE_SAS_TOKEN", "MASTER_KEY")
ACCESS_KEYS = frozenset(SECRET_KEYS) - {"MASTER_KEY"}
# URL scheme to the cloud whose rules apply.
SCHEMES = {"s3": "s3", "s3gov": "s3", "s3china": "s3", "gcs": "gcs", "azure": "azure", "s3compat": "s3compat"}
CLOUD_LABEL = {"s3": "Amazon S3", "gcs": "Google Cloud Storage", "azure": "Microsoft Azure",
               "s3compat": "S3-compatible", None: "an internal"}
CREDENTIALS_BY_CLOUD = {"s3": {"AWS_KEY_ID", "AWS_SECRET_KEY", "AWS_TOKEN", "AWS_ROLE"}, "azure": {"AZURE_SAS_TOKEN"},
                        "s3compat": {"AWS_KEY_ID", "AWS_SECRET_KEY"}, "gcs": set()}
ENCRYPTION_BY_CLOUD = {None: ("SNOWFLAKE_FULL", "SNOWFLAKE_SSE"), "s3": ("AWS_CSE", "AWS_SSE_S3", "AWS_SSE_KMS", "NONE"),
                       "gcs": ("GCS_SSE_KMS", "NONE"), "azure": ("AZURE_CSE", "NONE"), "s3compat": ()}
DIRECTORY_BY_CLOUD = {None: {"ENABLE", "AUTO_REFRESH"},
                      "s3": {"ENABLE", "REFRESH_ON_CREATE", "AUTO_REFRESH", "AWS_SNS_TOPIC"},
                      "gcs": {"ENABLE", "REFRESH_ON_CREATE", "AUTO_REFRESH", "NOTIFICATION_INTEGRATION"},
                      "azure": {"ENABLE", "REFRESH_ON_CREATE", "AUTO_REFRESH", "NOTIFICATION_INTEGRATION"},
                      "s3compat": {"ENABLE", "REFRESH_ON_CREATE", "AUTO_REFRESH"}}
STAGE_GROUPS = frozenset({"CREDENTIALS", "ENCRYPTION", "DIRECTORY", "FILE_FORMAT", "COPY_OPTIONS"})
STAGE_PROPERTIES = frozenset({"STORAGE_INTEGRATION", "AWS_ACCESS_POINT_ARN", "USE_PRIVATELINK_ENDPOINT", "ENDPOINT",
                              "STAGE_UNDROP_RETENTION_TIME_IN_DAYS", "COMMENT"})
FORMAT_TYPES = ("CSV", "JSON", "AVRO", "ORC", "PARQUET", "XML")
UNLOAD_TYPES = ("CSV", "JSON", "PARQUET")

# File format options by TYPE (CREATE FILE FORMAT's formatTypeOptions): option -> (value kind, uses), where
# the kind is bool, int, list (NULL_IF), str (a quoted string, or one of the named words), or a tuple of the
# words it takes; uses holds L for loading and U for unloading, as the reference's "Use" lines say.
_COMPRESSIONS = ("AUTO", "GZIP", "BZ2", "BROTLI", "ZSTD", "DEFLATE", "RAW_DEFLATE", "NONE")
_BINARY = ("HEX", "BASE64", "UTF8")
_ENCODINGS = ("BIG5", "EUCJP", "EUCKR", "GB18030", "IBM420", "IBM424", "IBM949", "ISO2022CN", "ISO2022JP",
              "ISO2022KR", "ISO88591", "ISO88592", "ISO88595", "ISO88596", "ISO88597", "ISO88598", "ISO88599",
              "ISO885915", "KOI8R", "SHIFTJIS", "UTF8", "UTF16", "UTF16BE", "UTF16LE", "UTF32", "UTF32BE",
              "UTF32LE", "WINDOWS874", "WINDOWS949", "WINDOWS1250", "WINDOWS1251", "WINDOWS1252", "WINDOWS1253",
              "WINDOWS1254", "WINDOWS1255", "WINDOWS1256")
_Spec = tuple[Any, str]
_STR_NONE: tuple[str, ...] = ("str", "NONE")
_STR_AUTO: tuple[str, ...] = ("str", "AUTO")
FORMAT_OPTIONS: dict[str, dict[str, _Spec]] = {
    "CSV": {
        "COMPRESSION": (_COMPRESSIONS, "LU"), "RECORD_DELIMITER": (_STR_NONE, "LU"), "FIELD_DELIMITER": (_STR_NONE, "LU"),
        "MULTI_LINE": ("bool", "L"), "FILE_EXTENSION": (_STR_NONE, "U"), "PARSE_HEADER": ("bool", "L"),
        "SKIP_HEADER": ("int", "L"), "SKIP_BLANK_LINES": ("bool", "L"), "DATE_FORMAT": (_STR_AUTO, "LU"),
        "TIME_FORMAT": (_STR_AUTO, "LU"), "TIMESTAMP_FORMAT": (_STR_AUTO, "LU"), "BINARY_FORMAT": (_BINARY, "LU"),
        "ESCAPE": (_STR_NONE, "LU"), "ESCAPE_UNENCLOSED_FIELD": (_STR_NONE, "LU"), "TRIM_SPACE": ("bool", "L"),
        "FIELD_OPTIONALLY_ENCLOSED_BY": (_STR_NONE, "LU"), "NULL_IF": ("list", "LU"),
        "ERROR_ON_COLUMN_COUNT_MISMATCH": ("bool", "L"), "REPLACE_INVALID_CHARACTERS": ("bool", "L"),
        "EMPTY_FIELD_AS_NULL": ("bool", "LU"), "SKIP_BYTE_ORDER_MARK": ("bool", "L"), "ENCODING": (_ENCODINGS, "L"),
    },
    "JSON": {
        "COMPRESSION": (_COMPRESSIONS, "LU"), "DATE_FORMAT": (_STR_AUTO, "L"), "TIME_FORMAT": (_STR_AUTO, "L"),
        "TIMESTAMP_FORMAT": (_STR_AUTO, "L"), "BINARY_FORMAT": (_BINARY, "L"), "TRIM_SPACE": ("bool", "L"),
        "MULTI_LINE": ("bool", "L"), "NULL_IF": ("list", "L"), "FILE_EXTENSION": (_STR_NONE, "U"),
        "ENABLE_OCTAL": ("bool", "L"), "ALLOW_DUPLICATE": ("bool", "L"), "STRIP_OUTER_ARRAY": ("bool", "L"),
        "STRIP_NULL_VALUES": ("bool", "L"), "REPLACE_INVALID_CHARACTERS": ("bool", "L"),
        "IGNORE_UTF8_ERRORS": ("bool", "L"), "SKIP_BYTE_ORDER_MARK": ("bool", "L"),
    },
    "AVRO": {
        "COMPRESSION": (tuple(c for c in _COMPRESSIONS if c != "BZ2"), "L"), "TRIM_SPACE": ("bool", "L"),
        "REPLACE_INVALID_CHARACTERS": ("bool", "L"), "NULL_IF": ("list", "L"),
    },
    "ORC": {"TRIM_SPACE": ("bool", "L"), "REPLACE_INVALID_CHARACTERS": ("bool", "L"), "NULL_IF": ("list", "L")},
    "PARQUET": {
        "COMPRESSION": (("AUTO", "LZO", "SNAPPY", "NONE"), "U"), "SNAPPY_COMPRESSION": ("bool", "U"),
        "BINARY_AS_TEXT": ("bool", "L"), "USE_LOGICAL_TYPE": ("bool", "L"), "TRIM_SPACE": ("bool", "L"),
        "USE_VECTORIZED_SCANNER": ("bool", "L"), "REPLACE_INVALID_CHARACTERS": ("bool", "L"), "NULL_IF": ("list", "L"),
    },
    "XML": {
        "COMPRESSION": (_COMPRESSIONS, "L"), "IGNORE_UTF8_ERRORS": ("bool", "L"), "PRESERVE_SPACE": ("bool", "L"),
        "STRIP_OUTER_ELEMENT": ("bool", "L"), "DISABLE_AUTO_CONVERT": ("bool", "L"),
        "REPLACE_INVALID_CHARACTERS": ("bool", "L"), "SKIP_BYTE_ORDER_MARK": ("bool", "L"),
    },
}
ALL_FORMAT_OPTIONS = frozenset(k for opts in FORMAT_OPTIONS.values() for k in opts)
# Copy options: COPY INTO <table> (loading) and COPY INTO <location> (unloading).
LOAD_BOOLS = frozenset({"PURGE", "RETURN_FAILED_ONLY", "ENFORCE_LENGTH", "TRUNCATECOLUMNS", "FORCE",
                        "LOAD_UNCERTAIN_FILES", "INFER_NESTED_TYPES", "CLUSTER_AT_INGEST_TIME"})
LOAD_OPTIONS = LOAD_BOOLS | {"ON_ERROR", "SIZE_LIMIT", "MATCH_BY_COLUMN_NAME", "LOAD_MODE", "PATTERN"}
LOAD_GROUPS = frozenset({"FILES", "INCLUDE_METADATA", "FILE_PROCESSOR"})
UNLOAD_BOOLS = frozenset({"OVERWRITE", "SINGLE", "INCLUDE_QUERY_ID", "DETAILED_OUTPUT", "HEADER"})
UNLOAD_OPTIONS = UNLOAD_BOOLS | {"MAX_FILE_SIZE"}
COPY_SHARED = frozenset({"VALIDATION_MODE", "STORAGE_INTEGRATION"})
COPY_GROUPS = frozenset({"FILE_FORMAT", "CREDENTIALS", "ENCRYPTION"}) | LOAD_GROUPS
MATCH_BY = ("CASE_SENSITIVE", "CASE_INSENSITIVE", "NONE")
MATCH_BY_TYPES = ("CSV", "JSON", "AVRO", "ORC", "PARQUET")
LOAD_MODES = ("FULL_INGEST", "ADD_FILES_COPY")
PUT_OPTIONS = {"PARALLEL": "int", "AUTO_COMPRESS": "bool", "OVERWRITE": "bool",
               "SOURCE_COMPRESSION": ("AUTO_DETECT", "GZIP", "BZ2", "BROTLI", "ZSTD", "DEFLATE", "RAW_DEFLATE", "NONE")}
GET_OPTIONS: dict[str, Any] = {"PARALLEL": "int", "PATTERN": "str"}

_KIND_LABEL = {"stage": "stage", "file_format": "file format"}
_SAFE = re.compile(r"[A-Za-z0-9_$%.+-]{1,64}")
_ON_ERROR = re.compile(r"(?i)(CONTINUE|SKIP_FILE|ABORT_STATEMENT)|SKIP_FILE_(\d+)|SKIP_FILE_(\d+(?:\.\d+)?)%")
# A secret's name in raw SQL text, bare or quoted, for SQL the tokenizer can't read.
_SECRET_NAME = re.compile(r'(?i)(?<![A-Za-z0-9_$])"?(' + "|".join(SECRET_KEYS) + r')"?(?![A-Za-z0-9_$])')
# A storage address: its scheme, then the rest up to a quote or a space. Greedy and non-overlapping, so linear;
# the query string (where an Azure SAS token travels) is split off after the first "?".
_URL = re.compile(r"(?i)((?:s3|s3gov|s3china|gcs|azure|s3compat)://)([^'\s]*)")
# Between a secret's name and its value: "=", "=>", and a stray ">" (comments are skipped by the tokenizer).
_SEPARATORS = frozenset({"=", ">", "=>", ":="})
# After the separator, what ends the option with no value to hide.
_NO_VALUE = frozenset({TokenType.R_PAREN, TokenType.COMMA, TokenType.SEMICOLON})
_NAME_CHAR = re.compile(r"[A-Za-z0-9_]")  # what continues a name past a secret's name, so it's another name
MAX_SQL = 1_000_000  # characters of SQL one check reads
MAX_SECRETS = 50  # secret names in one statement this check reads; past it, the statement isn't read


@dataclass
class _Info:
    """What a statement refers to, for the checks across statements."""
    stage: _StageRef | None = None
    format_name: _Name | None = None
    format_type: str = ""
    format_opts: dict[str, _Val] = field(default_factory=dict)
    copy_opts: dict[str, _Val] = field(default_factory=dict)
    transform: bool = False
    external: bool = False


@dataclass(frozen=True)
class _StageRef:
    kind: str  # named, user (@~) or table (@%name)
    name: _Name | None
    path: str

    def __str__(self) -> str:
        head = {"user": "~", "table": "%" + str(self.name)}.get(self.kind, str(self.name))
        return "@" + head + self.path


class _NotOurs(Exception):
    """Not a statement this check reads."""


# ---------------------------------------------------------------------------- secrets


def _hide(text: str) -> tuple[str, list[str], set[str]]:
    """``text`` with secret values replaced, the values it took out, and the secret names it found.

    Values are found from the tokenizer's tokens, so a comment between a name and its value, a quoted name or
    a stray ">" doesn't hide them. It fails closed: a secret's name followed by something that isn't one value
    hides the rest of the statement, and so does any secret's name in SQL the tokenizer can't read."""
    values: list[str] = []
    names: set[str] = set()
    spans: list[tuple[int, int]] = []
    try:
        tokens = Snowflake().tokenize(text)
    except TokenError:
        found = _SECRET_NAME.search(text)
        if found:
            names.update(m.group(1).upper() for m in _SECRET_NAME.finditer(text))
            values.append(text[found.end():])
            spans.append((found.end(), len(text)))
        tokens = []
    i = 0
    while i < len(tokens):
        tok = tokens[i]
        i += 1
        if tok.token_type not in (TokenType.VAR, TokenType.IDENTIFIER):
            continue
        word = tok.text.upper()
        if word not in SECRET_KEYS:
            # A name run into its value ("AWS_KEY_ID""key", or a dollar-quoted value right after it, is one name):
            # hide it and the rest. A longer name (master_key_audit, aws_token_cache) is an ordinary name.
            run_in = next((k for k in SECRET_KEYS if word.startswith(k) and not _NAME_CHAR.match(word, len(k))), None)
            if run_in is not None:
                names.add(run_in)
                values.append(tok.text[len(run_in):])
                spans.append((tok.start, len(text)))
                break
            continue
        names.add(word)
        separated = False
        while i < len(tokens) and tokens[i].text in _SEPARATORS:
            separated, i = True, i + 1
        if i >= len(tokens) or tokens[i].token_type in _NO_VALUE:
            continue
        value = tokens[i]
        after = tokens[i + 1] if i + 1 < len(tokens) else None
        then = tokens[i + 2] if i + 2 < len(tokens) else None
        # One value: a string, or after a separator a bare word or number, then the option's end, or the next
        # option's NAME followed by its separator. Anything else (1AKIA..., a stray word) fails closed.
        ends = after is None or after.token_type in _NO_VALUE or (
            after.token_type in (TokenType.VAR, TokenType.IDENTIFIER) and then is not None and then.text in _SEPARATORS)
        if ends and (value.token_type in _STRINGS or (separated and value.token_type in (
                TokenType.VAR, TokenType.IDENTIFIER, TokenType.NUMBER))):
            values.append(value.text)
            spans.append((value.start, value.end + 1))
            i += 1
        else:  # not one value: hide everything after the name, and each value-like token in it from the findings
            values.append(text[tok.end + 1:])
            rest = tokens[i:]
            values.extend(t.text for k, t in enumerate(rest) if (t.token_type in _STRINGS or t.token_type in (
                TokenType.IDENTIFIER, TokenType.VAR, TokenType.NUMBER)) and t.text.upper() not in SECRET_KEYS
                and not (k + 1 < len(rest) and rest[k + 1].text in _SEPARATORS))  # an option's name stays
            spans.append((tok.end + 1, len(text)))
            break
    parts, at = [], 0
    for a, b in spans:  # in order and apart, so the text is rebuilt once
        gap = " " if b == len(text) and a and not text[a - 1].isspace() else ""
        parts += [text[at:a], f"{gap}'{REMOVED}'"]
        at = b
    text = "".join(parts) + text[at:]
    values = list(dict.fromkeys(values))

    def address(m: re.Match[str]) -> str:
        where, query = m.group(2).partition("?")[0], m.group(2).partition("?")[2]
        if not query:
            return m.group(0)
        values.append(query)
        names.add("URL query")
        return f"{m.group(1)}{where}?{REMOVED}"

    return _URL.sub(address, text), values, names


def _scrub(value: Any, secrets: list[str]) -> Any:
    """``value`` (text, or lists and dicts of it) with each secret replaced, then through the app's redactor."""
    if isinstance(value, str):
        for s in sorted((s for s in secrets if len(s) >= 4), key=len, reverse=True):
            value = value.replace(s, REMOVED)
        return redact.secrets(value)
    if isinstance(value, dict):
        return {k: _scrub(v, secrets) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_scrub(v, secrets) for v in value]
    return value


def _either(values: list[str], word: str = "or") -> str:
    """A, B or C (and with ``word`` "and"), and just A for one value."""
    return values[0] if len(values) == 1 else ", ".join(values[:-1]) + f" {word} " + values[-1]


def _safe(val: _Val | str) -> str:
    """A value shown in a message only when it is a plain word or number, so no message repeats an
    address, a pattern or anything with punctuation in it."""
    text = val.text if isinstance(val, _Val) else val
    return text if _SAFE.fullmatch(text) else "this value"


# ---------------------------------------------------------------------------- reading


def _stage_ref(cur: _Cursor, what: str) -> _StageRef:
    """@name[/path], @~[/path] or @%table[/path], or the same in single quotes."""
    tok = cur.peek()
    if tok is not None and tok.token_type in _STRINGS and tok.text.startswith("@"):
        cur.take()
        try:
            inner = _Cursor(tok.text, Snowflake().tokenize(tok.text))
        except TokenError:
            raise _Stop(f"{what} in quotes can't be read. Check the stage name and the path.") from None
        return _stage_ref_tokens(inner, what, whole=True)
    return _stage_ref_tokens(cur, what, whole=False)


def _stage_ref_tokens(cur: _Cursor, what: str, whole: bool) -> _StageRef:
    at = cur.peek()
    if at is None or at.token_type != TokenType.PARAMETER or at.text != "@":
        raise _Stop(f"{what} needs a stage, written as @ and its name. Add it.")
    cur.take()
    nxt = cur.peek()
    last: Token = at
    if nxt is not None and nxt.start == at.end + 1 and nxt.token_type == TokenType.TILDE:
        kind, name = "user", None
        last = cur.take()
    else:
        kind = "named"
        if nxt is not None and nxt.start == at.end + 1 and nxt.token_type == TokenType.MOD:
            kind = "table"
            cur.take()
        name, last = _ref_name(cur, what)
    after = cur.peek()
    if after is None or (not whole and after.start != last.end + 1):
        return _StageRef(kind, name, "")
    if after.token_type != TokenType.SLASH:
        raise _Stop(f"{what} isn't a stage reference Snowflake reads. Write @ and the stage's name, then a path "
                    "starting with a slash if you need one.")
    end = after
    while not cur.done():
        tok = cur.peek()
        if tok is None or (not whole and tok.start != end.end + 1 and tok is not after):
            break
        end = cur.take()
    return _StageRef(kind, name, cur.text[after.start:end.end + 1])


def _ref_name(cur: _Cursor, what: str) -> tuple[_Name, Token]:
    """A stage's name after @, which a path may follow with no space."""
    parts: list[str] = []
    quoted: list[bool] = []
    while True:
        tok = cur.peek()
        if tok is not None and tok.token_type == TokenType.IDENTIFIER and tok.text:
            parts.append(tok.text)
            quoted.append(True)
        elif tok is not None and cur.word():
            parts.append(tok.text)
            quoted.append(False)
        else:
            raise _Stop(f"{what} has a stage name that isn't a valid Snowflake identifier. Start an unquoted name "
                        "with a letter or an underscore, or put the name in double quotes.")
        cur.take()
        nxt = cur.peek()
        if nxt is not None and nxt.token_type == TokenType.DOT and nxt.start == tok.end + 1 and len(parts) < 3:
            cur.take()
            continue
        return _Name(tuple(parts), tuple(quoted)), tok


def _name_in(text: str, what: str) -> _Name:
    """A name written inside a string, as FORMAT_NAME = 'db.schema.format' is."""
    try:
        cur = _Cursor(text, Snowflake().tokenize(text))
    except TokenError:
        raise _Stop(f"{what} can't be read as a name. Write the name, with double quotes around any part that "
                    "needs them.") from None
    name = _name(cur, what)
    if not cur.done():
        raise _Stop(f"{what} isn't a valid Snowflake name. Use at most database.schema.name.")
    return name


def _options(cur: _Cursor, what: str) -> dict[str, _Val]:
    """``( NAME = value [ , ] ... )`` at the cursor."""
    if not cur.at(TokenType.L_PAREN):
        raise _Stop(f"{what} takes its options in parentheses. Add them.")
    cur.take()
    out: dict[str, _Val] = {}
    while not cur.done():
        if cur.at(TokenType.R_PAREN):
            cur.take()
            return out
        if cur.at(TokenType.COMMA):
            cur.take()
            continue
        if not _is_property(cur):
            tok = cur.take()
            raise _Stop(f"{what} holds {_safe(tok.text)}, which isn't an option written as NAME = value. Write "
                        "each option as its name, an equals sign and its value.")
        _percent_needs_quotes(cur)
        _properties_into(cur, out)
    raise _Stop(f"{what} opens a parenthesis that isn't closed. Close it.")


def _percent_needs_quotes(cur: _Cursor) -> None:
    value, pct = cur.peek(2), cur.peek(3)
    if cur.word() == "ON_ERROR" and value is not None and pct is not None and pct.token_type == TokenType.MOD \
            and pct.start == value.end + 1:
        raise _Stop("ON_ERROR with a percentage needs single quotes, as in ON_ERROR = 'SKIP_FILE_10%'. Add them.")


def _strings(cur: _Cursor, what: str) -> list[str]:
    """``( 'a' , 'b' ... )``."""
    if not cur.at(TokenType.L_PAREN):
        raise _Stop(f"{what} takes a list in parentheses. Add the parentheses.")
    cur.take()
    out: list[str] = []
    while not cur.done():
        tok = cur.take()
        if tok.token_type == TokenType.R_PAREN:
            return out
        if tok.token_type == TokenType.COMMA:
            continue
        if tok.token_type not in _STRINGS:
            raise _Stop(f"{what} takes names in single quotes, separated by commas. Quote each one.")
        out.append(tok.text)
    raise _Stop(f"{what} opens a parenthesis that isn't closed. Close it.")


def _group_or_rest(cur: _Cursor) -> str:
    """A parenthesized group, or the tokens up to the next NAME = value."""
    if cur.at(TokenType.L_PAREN):
        return cur.group("PARTITION BY")
    taken: list[Token] = []
    while not cur.done() and not _is_property(cur) and not cur.at(TokenType.PARTITION_BY) \
            and not (cur.word() == "PARTITION" and cur.word(1) == "BY") and cur.word() != "HEADER":
        taken.append(cur.take())
    if not taken:
        raise _Stop("PARTITION BY has no expression. Add one that gives a string, or remove PARTITION BY.")
    return cur.text[taken[0].start:taken[-1].end + 1].strip()


# ---------------------------------------------------------------------------- statements


def validate(sql: str) -> list[Result]:
    """Each statement in ``sql`` checked on its own, then the stages and file formats they name resolved
    across the set. Secret values never appear in what comes back. SQL longer than MAX_SQL characters isn't
    read, and comes back as one error without its text."""
    if len(sql) > MAX_SQL:
        return [Result("other", "", "", [Finding(ERROR, f"This SQL is longer than {MAX_SQL:,} characters, more than "
                                                        "this check reads. Check it in smaller parts.")])]
    try:
        texts = _split(sql)
    except TokenError:
        hidden, secrets, names = _hide(sql.strip())
        result = Result("other", "", hidden, [Finding(ERROR, "This SQL can't be read, often because of an unclosed "
                                                             "quote or comment. Close it and check again.")])
        _secret_findings(result, names, "s3compat://" in sql.lower())
        return [_scrubbed(result, secrets)]
    parsed = [_checked(text) for text in texts]
    _resolve(parsed)
    return [_scrubbed(result, secrets) for result, _info, secrets in parsed]


_TOO_NESTED = ("This statement is nested too deeply for this check to read, with brackets inside one another. "
               "Simplify it, or check it in a Snowflake worksheet.")


def _checked(text: str) -> tuple[Result, _Info, list[str]]:
    """``_statement``, with a statement too deeply nested to read reported on it rather than raised. Its
    secret values are hidden the same way."""
    try:
        return _statement(text)
    except RecursionError:
        hidden, secrets, names = _hide(text)
        result = Result("other", "", hidden, [Finding(ERROR, _TOO_NESTED)])
        _secret_findings(result, names, "s3compat://" in text.lower())
        return result, _Info(), secrets


def _scrubbed(result: Result, secrets: list[str]) -> Result:
    result.text, result.name = _scrub(result.text, secrets), _scrub(result.name, secrets)
    result.findings = [Finding(f.severity, _scrub(f.message, secrets)) for f in result.findings]
    result.properties = _scrub(result.properties, secrets)
    return result


def _secret_findings(result: Result, names: set[str], s3compat: bool) -> None:
    access = sorted(names & ACCESS_KEYS)
    if access:
        listed = _either(access, "and")
        if s3compat:
            result.warn(f"This statement holds {listed} in plain text, and Snowflake keeps statements in query history. "
                        "Snowflake documents no storage integration for S3-compatible storage, so keep this SQL out of "
                        "shared files and rotate the keys if it leaks.")
        else:
            result.error(f"This statement holds {listed} in plain text, where they are kept with the object and in "
                         "query history. Create a storage integration, name it with STORAGE_INTEGRATION and remove "
                         "CREDENTIALS.")
    if "MASTER_KEY" in names:
        result.warn("This statement holds a client-side MASTER_KEY in plain text, and Snowflake keeps statements in "
                    "query history. Keep this SQL out of shared files, and use server-side encryption where your "
                    "storage offers it.")
    if "URL query" in names:
        result.error("A storage address here carries a query string, which can hold a SAS token. Remove the query "
                     "string and give access through a storage integration instead.")


def _statement(text: str) -> tuple[Result, _Info, list[str]]:
    named = list(_SECRET_NAME.finditer(text))
    if len(named) > MAX_SECRETS:  # not read: everything after the first secret's name is hidden
        result = Result("other", "", f"{text[:named[0].end()]} '{REMOVED}'", [Finding(
            ERROR, f"This statement names more than {MAX_SECRETS} credentials, more than this check reads. "
                   "Check it in smaller parts.")])
        _secret_findings(result, {m.group(1).upper() for m in named}, "s3compat://" in text.lower())
        return result, _Info(), []
    hidden, secrets, names = _hide(text)
    result = Result("other", "", hidden)
    info = _Info()
    _secret_findings(result, names, "s3compat://" in text.lower())
    try:
        cur = _Cursor(text, Snowflake().tokenize(text))
        _read(result, info, cur)
    except TokenError:
        result.error("This statement can't be read, often because of an unclosed quote or comment. Close it and "
                     "check again.")
    except _NotOurs:
        result.error("This check reads CREATE STAGE, CREATE FILE FORMAT, COPY INTO, PUT and GET statements only. "
                     "Check other statements in a SQL worksheet, or remove this one from the set.")
    except _Stop as stop:
        result.error(str(stop))
    return result, info, secrets


def _read(result: Result, info: _Info, cur: _Cursor) -> None:
    word = cur.word()
    if word == "PUT" or word == "GET":
        cur.take()
        result.kind = word.lower()
        _put_get(result, info, cur, word)
        return
    if cur.accept("COPY", "INTO"):
        _copy(result, info, cur)
        return
    if word != "CREATE":
        raise _NotOurs
    cur.take()
    flags: set[str] = set()
    if cur.accept("OR", "REPLACE"):
        flags.add("OR REPLACE")
    elif cur.accept("OR", "ALTER"):
        flags.add("OR ALTER")
    for w in ("TEMP", "TEMPORARY", "VOLATILE"):
        if cur.accept(w):
            flags.add("TEMPORARY" if w == "TEMP" else w)
    if cur.accept("STAGE"):
        result.kind = "stage"
    elif cur.at(TokenType.FILE_FORMAT) or cur.accept("FILE", "FORMAT"):
        if cur.at(TokenType.FILE_FORMAT):
            cur.take()
        result.kind = "file_format"
    else:
        raise _NotOurs
    if cur.accept("IF", "NOT", "EXISTS"):
        flags.add("IF NOT EXISTS")
    if "VOLATILE" in flags and result.kind == "stage":
        raise _Stop("VOLATILE applies to file formats, not to a stage. Use TEMPORARY for a stage that lasts the session.")
    name = _name(cur, f"The {_KIND_LABEL[result.kind]} name")
    result.name = str(name)
    result.properties.update({"name_key": name.key, "flags": sorted(flags)})
    if {"OR REPLACE", "IF NOT EXISTS"} <= flags:
        result.error("OR REPLACE and IF NOT EXISTS can't be used together. Keep one of them.")
    if result.kind == "stage":
        _stage(result, info, cur, flags)
    else:
        _file_format(result, cur)


# ---------------------------------------------------------------------------- CREATE STAGE


def _stage(result: Result, info: _Info, cur: _Cursor, flags: set[str]) -> None:
    props: dict[str, _Val] = {}
    groups: dict[str, dict[str, _Val]] = {}
    clauses: dict[str, str] = {}
    url: str | None = None
    while not cur.done():
        if _tags(cur, clauses):
            continue
        if not _is_property(cur):
            tok = cur.take()
            raise _Stop(f"{_safe(tok.text)} isn't a clause CREATE STAGE takes here. Check its spelling and its place "
                        "against Snowflake's CREATE STAGE reference.")
        key = cur.word()
        if key == "URL":
            cur.i += 2
            value = cur.peek()
            if url is not None:
                raise _Stop("URL is given twice. Keep one.")
            if value is None or value.token_type not in _STRINGS:
                raise _Stop("URL takes a storage address in single quotes. Put it in quotes, which Snowflake asks for.")
            url = cur.take().text
        elif key in STAGE_GROUPS:
            cur.i += 2
            if key in groups:
                raise _Stop(f"{key} is given twice. Keep one.")
            groups[key] = _options(cur, key)
        elif key in STAGE_PROPERTIES:
            _properties_into(cur, props)
        else:
            raise _Stop(f"{key} isn't a CREATE STAGE parameter. Check its spelling against Snowflake's CREATE STAGE "
                        "reference.")
    cloud = _url(result, url, "URL") if url is not None else None
    external = url is not None
    info.external = external
    result.properties.update({"stage_type": "external" if external else "internal"} | clauses
                             | {k: v.text for k, v in props.items()})
    if url is not None:
        result.properties["URL"] = url
        result.properties["cloud"] = cloud
    if "TEMPORARY" in flags:
        result.warn("A temporary stage is dropped when the session ends, and an internal one takes its files with it. "
                    "Snowflake's SQL API also runs CREATE TEMPORARY STAGE only inside a request of several statements, "
                    "so keep the statements that use it in the same run.")
    if not external:
        for key in sorted({"STORAGE_INTEGRATION", "AWS_ACCESS_POINT_ARN", "USE_PRIVATELINK_ENDPOINT", "ENDPOINT",
                           "CREDENTIALS"} & (set(props) | set(groups))):
            result.error(f"{key} is for an external stage, and this stage has no URL, so it is internal. Add a URL, "
                         f"or remove {key}.")
    elif "STAGE_UNDROP_RETENTION_TIME_IN_DAYS" in props:
        result.error("STAGE_UNDROP_RETENTION_TIME_IN_DAYS is for an internal stage, and this one has a URL. Remove it.")
    if external and cloud is not None:
        _external_rules(result, props, groups, cloud)
    _integration(result, props, groups, cloud if external else None)
    if "ENCRYPTION" in groups:
        _encryption(result, groups["ENCRYPTION"], cloud if external else None, external)
    if "DIRECTORY" in groups:
        _directory(result, groups["DIRECTORY"], cloud if external else None, external)
    if "FILE_FORMAT" in groups:
        _format_group(result, info, groups["FILE_FORMAT"], "stage")
    if "COPY_OPTIONS" in groups:
        result.warn("Snowflake's CREATE STAGE reference says not to set copy options on a stage. Set them on each "
                    "COPY INTO instead.")
        _copy_option_values(result, groups["COPY_OPTIONS"], load=True)
        result.properties["COPY_OPTIONS"] = {k: v.text for k, v in groups["COPY_OPTIONS"].items()}
    if "STAGE_UNDROP_RETENTION_TIME_IN_DAYS" in props:
        _whole(result, "STAGE_UNDROP_RETENTION_TIME_IN_DAYS", props["STAGE_UNDROP_RETENTION_TIME_IN_DAYS"], 0)
    if "COMMENT" in props and props["COMMENT"].kind != "string":
        result.error("COMMENT takes a string in single quotes. Quote it.")


def _external_rules(result: Result, props: dict[str, _Val], groups: dict[str, dict[str, _Val]], cloud: str) -> None:
    if "AWS_ACCESS_POINT_ARN" in props and cloud != "s3":
        result.error("AWS_ACCESS_POINT_ARN is for an Amazon S3 stage. Remove it.")
    if cloud == "s3compat":
        if "ENDPOINT" not in props:
            result.error("An S3-compatible stage needs ENDPOINT with the storage's address. Add it.")
        for key in ("STORAGE_INTEGRATION", "USE_PRIVATELINK_ENDPOINT"):
            if key in props:
                result.error(f"{key} isn't documented for an S3-compatible stage. Remove it.")
    elif "ENDPOINT" in props:
        result.error("ENDPOINT is for an S3-compatible stage with an s3compat address. Remove it.")
    if "USE_PRIVATELINK_ENDPOINT" in props and props["USE_PRIVATELINK_ENDPOINT"].kind != "bool":
        result.error("USE_PRIVATELINK_ENDPOINT takes TRUE or FALSE. Write one of them without quotes.")


def _integration(result: Result, props: dict[str, _Val], groups: dict[str, dict[str, _Val]], cloud: str | None) -> None:
    """STORAGE_INTEGRATION and CREDENTIALS, on a stage or on a COPY's external location."""
    integration = props.get("STORAGE_INTEGRATION")
    if integration is not None and integration.kind != "name":
        result.error("STORAGE_INTEGRATION takes an integration's name, not a string. Write the name without single "
                     "quotes.")
    creds = groups.get("CREDENTIALS")
    if creds is None:
        return
    result.properties["CREDENTIALS"] = {k: REMOVED if k in SECRET_KEYS else v.text for k, v in creds.items()}
    if integration is not None:
        result.error("STORAGE_INTEGRATION and CREDENTIALS are alternatives, and this statement names both. Keep "
                     "STORAGE_INTEGRATION and remove CREDENTIALS.")
    if cloud is None:
        return
    keys = set(creds)
    if cloud == "gcs":
        result.error("Google Cloud Storage takes no CREDENTIALS here, only a STORAGE_INTEGRATION. Create a storage "
                     "integration and name it instead.")
        return
    for key in sorted(keys - CREDENTIALS_BY_CLOUD[cloud]):
        result.error(f"{key} isn't a credential for {CLOUD_LABEL[cloud]} storage. Use "
                     f"{_either(sorted(CREDENTIALS_BY_CLOUD[cloud]))} there, or a storage integration.")
    for key in sorted(keys):
        if creds[key].kind != "string":
            result.error(f"{key} takes a value in single quotes. Quote it.")
    pair = {"AWS_KEY_ID", "AWS_SECRET_KEY"}
    if cloud in ("s3", "s3compat"):
        if "AWS_ROLE" in keys and keys & ACCESS_KEYS:
            result.error("CREDENTIALS takes either AWS_ROLE or access keys, and this one has both. Keep one, or better "
                         "use a storage integration.")
        if keys & pair and not pair <= keys:
            result.error("AWS_KEY_ID and AWS_SECRET_KEY go together, and this CREDENTIALS has only one. Give both, or "
                         "use a storage integration.")
        if "AWS_TOKEN" in keys and not pair <= keys:
            result.error("AWS_TOKEN is the third part of temporary keys and needs AWS_KEY_ID and AWS_SECRET_KEY. Give "
                         "all three, or use a storage integration.")
        if cloud == "s3compat" and not pair <= keys:
            result.error("An S3-compatible location's CREDENTIALS needs AWS_KEY_ID and AWS_SECRET_KEY. Give both.")
    if keys == {"AWS_ROLE"}:
        result.warn("CREDENTIALS = (AWS_ROLE = ...) is the older way to reach a bucket through a role, and Snowflake "
                    "recommends a storage integration. Create one and name it with STORAGE_INTEGRATION.")
    if not keys:
        result.error("CREDENTIALS is empty. Remove it, or name a storage integration instead.")


def _encryption(result: Result, enc: dict[str, _Val], cloud: str | None, external: bool) -> None:
    shown = {k: REMOVED if k == "MASTER_KEY" else v.text for k, v in enc.items()}
    result.properties["ENCRYPTION"] = shown
    if external and cloud is None:
        return  # the address already has an error, and the rules depend on its cloud
    where = f"{CLOUD_LABEL[cloud]} storage" if external else "an internal stage"
    allowed = ENCRYPTION_BY_CLOUD[cloud]
    if not allowed:
        result.error(f"ENCRYPTION isn't documented for {where}. Remove it.")
        return
    for key in sorted(set(enc) - {"TYPE", "MASTER_KEY", "KMS_KEY_ID"}):
        result.error(f"{key} isn't an ENCRYPTION option. Use TYPE, with MASTER_KEY or KMS_KEY_ID where the type takes one.")
    kind = enc["TYPE"].text.upper() if "TYPE" in enc else ("AWS_CSE" if cloud == "s3" and "MASTER_KEY" in enc else "")
    if not kind:
        result.error(f"ENCRYPTION needs a TYPE. Use {_either(list(allowed))} for {where}.")
        return
    if kind not in allowed:
        result.error(f"ENCRYPTION TYPE {_safe(kind)} isn't one for {where}. Use {_either(list(allowed))}.")
        return
    result.properties["encryption_type"] = kind
    if kind in ("AWS_CSE", "AZURE_CSE") and "MASTER_KEY" not in enc:
        result.error(f"ENCRYPTION TYPE {kind} needs a MASTER_KEY. Add it, or choose server-side encryption.")
    if "MASTER_KEY" in enc and kind not in ("AWS_CSE", "AZURE_CSE"):
        result.error(f"MASTER_KEY goes only with client-side encryption, and this TYPE is {kind}. Remove MASTER_KEY.")
    if "KMS_KEY_ID" in enc and kind not in ("AWS_SSE_KMS", "GCS_SSE_KMS"):
        result.error(f"KMS_KEY_ID goes only with AWS_SSE_KMS or GCS_SSE_KMS, and this TYPE is {kind}. Remove KMS_KEY_ID.")


def _directory(result: Result, opts: dict[str, _Val], cloud: str | None, external: bool) -> None:
    result.properties["DIRECTORY"] = {k: v.text for k, v in opts.items()}
    if external and cloud is None:
        return  # the address already has an error, and the rules depend on its cloud
    allowed = DIRECTORY_BY_CLOUD[cloud]
    where = "an internal stage" if cloud is None else f"{CLOUD_LABEL[cloud]} storage"
    for key in sorted(set(opts) - allowed):
        result.error(f"DIRECTORY's {key} isn't documented for {where}. Use {_either(sorted(allowed))}.")
    if "ENABLE" not in opts:
        result.error("DIRECTORY needs ENABLE = TRUE or ENABLE = FALSE. Add it.")
    for key in sorted(set(opts) & {"ENABLE", "AUTO_REFRESH", "REFRESH_ON_CREATE"}):
        if opts[key].kind != "bool":
            result.error(f"DIRECTORY's {key} takes TRUE or FALSE. Write one of them without quotes.")


def _url(result: Result, url: str, what: str, prefix_warning: bool = True) -> str | None:
    """The cloud a storage address is on, after checking its form, or None after an error."""
    m = re.fullmatch(r"([A-Za-z0-9]+)://([^/?]*)(/[^?]*)?(\?.*)?", url)
    if not m:
        result.error(f"{what} isn't a storage address Snowflake reads. Write an s3, s3gov, s3china, gcs, azure or "
                     "s3compat address with its bucket or container, in single quotes.")
        return None
    scheme, host, path = m.group(1).lower(), m.group(2), m.group(3) or ""
    cloud = SCHEMES.get(scheme)
    result.properties["scheme"] = scheme
    if cloud is None:
        result.error(f"{what} uses {_safe(scheme)}, and Snowflake reads s3, s3gov, s3china, gcs, azure and s3compat "
                     "addresses. Use one of those.")
        return None
    if not host:
        result.error(f"{what} has no bucket or account after the scheme. Add it.")
        return None
    if cloud == "azure":
        known = host.lower().endswith(".blob.core.windows.net") or host.lower() == "onelake.blob.fabric.microsoft.com"
        if not known:
            result.warn(f"{what} names an Azure host other than an account's blob.core.windows.net or OneLake, which "
                        "is what Snowflake's reference shows. Check the host.")
        if path.strip("/") == "":
            result.error(f"{what} names an Azure account but no container. Add the container after the host.")
    if prefix_warning and path and path != "/" and not path.endswith("/"):
        result.warn(f"{what} ends without a slash, so it covers every file and folder whose name starts with its last "
                    "part. End it with a slash to mean that folder only.")
    return cloud


# ---------------------------------------------------------------------------- file formats


def _file_format(result: Result, cur: _Cursor) -> None:
    props: dict[str, _Val] = {}
    clauses: dict[str, str] = {}
    while not cur.done():
        if _tags(cur, clauses):
            continue
        if not _is_property(cur):
            tok = cur.take()
            raise _Stop(f"{_safe(tok.text)} isn't a clause CREATE FILE FORMAT takes here. Write each option as NAME = "
                        "value, and check it against Snowflake's CREATE FILE FORMAT reference.")
        _properties_into(cur, props)
    result.properties.update(clauses)
    if "FORMAT_NAME" in props:
        result.error("FORMAT_NAME names an existing file format, and CREATE FILE FORMAT defines one. Remove it and "
                     "give TYPE and its options.")
        props.pop("FORMAT_NAME")
    comment = props.pop("COMMENT", None)
    if comment is not None:
        result.properties["COMMENT"] = comment.text
        if comment.kind != "string":
            result.error("COMMENT takes a string in single quotes. Quote it.")
    kind = _format_type(result, props, "define")
    if kind:
        result.properties["TYPE"] = kind
        result.properties["options"] = {k: v.text for k, v in props.items() if k != "TYPE"}
        _format_options(result, kind, {k: v for k, v in props.items() if k != "TYPE"}, "define")


def _format_type(result: Result, opts: dict[str, _Val], use: str) -> str:
    """The TYPE in ``opts`` (CSV when none is given, as Snowflake defaults), or '' after an error."""
    if "TYPE" not in opts:
        return "CSV"
    kind = opts["TYPE"].text.upper()
    allowed = FORMAT_TYPES + (("CUSTOM",) if use == "stage" else ())
    if kind not in allowed:
        result.error(f"TYPE {_safe(opts['TYPE'])} isn't a file format type. Use {_either(list(allowed))}.")
        return ""
    return kind


def _format_group(result: Result, info: _Info, opts: dict[str, _Val], use: str) -> None:
    """FILE_FORMAT = ( FORMAT_NAME = '...' | TYPE = ... [ options ] ) on a stage or a COPY."""
    result.properties["FILE_FORMAT"] = {k: v.text for k, v in opts.items()}
    if "FORMAT_NAME" in opts:
        if set(opts) - {"FORMAT_NAME"}:
            result.error("FILE_FORMAT takes either FORMAT_NAME or TYPE with its options, and this one has both. Keep "
                         "FORMAT_NAME and set the options on that file format, or drop FORMAT_NAME.")
        info.format_name = _name_in(opts["FORMAT_NAME"].text, "FORMAT_NAME")
        result.properties["format_name_key"] = info.format_name.key
        return
    kind = _format_type(result, opts, use)
    if not kind:
        return
    info.format_type, info.format_opts = kind, {k: v for k, v in opts.items() if k != "TYPE"}
    if kind == "CUSTOM":
        result.warn("TYPE = CUSTOM marks unstructured data, which loads only with the FILE_PROCESSOR copy option, and "
                    "this PC doesn't check it. Check it in a Snowflake worksheet.")
        return
    _format_options(result, kind, info.format_opts, use)


def _format_options(result: Result, kind: str, opts: dict[str, _Val], use: str) -> None:
    allowed = FORMAT_OPTIONS[kind]
    for key in sorted(opts):
        val = opts[key]
        if key not in allowed:
            if key in ALL_FORMAT_OPTIONS:
                types = [t for t in FORMAT_TYPES if key in FORMAT_OPTIONS[t]]
                result.error(f"{key} is a file format option for {_either(types, 'and')} files, not "
                             f"for {kind}. Remove it, or change TYPE.")
            else:
                result.error(f"{key} isn't a file format option Snowflake documents. Check its spelling against the "
                             f"CREATE FILE FORMAT reference for {kind}.")
            continue
        spec, uses = allowed[key]
        _option_value(result, key, val, spec, kind)
        if use == "load" and "L" not in uses:
            result.warn(f"{key} applies to {kind} files only when unloading, and this COPY loads. Remove it.")
        elif use == "unload" and "U" not in uses:
            result.warn(f"{key} applies to {kind} files only when loading, and this COPY unloads. Remove it.")
    if kind == "PARQUET" and "SNAPPY_COMPRESSION" in opts:
        result.warn("SNAPPY_COMPRESSION is deprecated. Use COMPRESSION = SNAPPY instead.")
    if kind != "CSV":
        return
    parse_header = opts.get("PARSE_HEADER")
    if "SKIP_HEADER" in opts and parse_header is not None and parse_header.text.upper() == "TRUE":
        result.error("SKIP_HEADER isn't supported with PARSE_HEADER = TRUE. Keep one of them.")
    delims = {k: opts[k].text for k in ("RECORD_DELIMITER", "FIELD_DELIMITER")
              if k in opts and opts[k].kind == "string"}
    for key, text in delims.items():
        if len(text) > MAX_DELIMITER:
            result.error(f"{key} is longer than {MAX_DELIMITER} characters, which Snowflake doesn't allow. Shorten it.")
    if len(delims) == 2:
        record, fld = delims["RECORD_DELIMITER"], delims["FIELD_DELIMITER"]
        if record and fld and (record in fld or fld in record):
            result.error("RECORD_DELIMITER and FIELD_DELIMITER can't be one a part of the other. Choose delimiters "
                         "that don't overlap.")
    enclosed = opts.get("FIELD_OPTIONALLY_ENCLOSED_BY")
    if enclosed is not None and enclosed.kind == "string" and enclosed.text not in ("'", '"'):
        result.error("FIELD_OPTIONALLY_ENCLOSED_BY takes a single quote, a double quote or NONE. Use one of those.")


def _option_value(result: Result, key: str, val: _Val, spec: Any, kind: str) -> None:
    if spec == "bool":
        if val.kind != "bool":
            result.error(f"{key} takes TRUE or FALSE. Write one of them without quotes.")
    elif spec == "int":
        _whole(result, key, val, 0)
    elif spec == "list":
        if val.kind not in ("group", "string"):
            result.error(f"{key} takes strings in single quotes, in parentheses when there are several. Write it as "
                         f"{key} = ('NULL', '').")
    elif isinstance(spec, tuple) and spec and spec[0] == "str":
        if not (val.kind == "string" or val.text.upper() in spec[1:]):
            result.error(f"{key} takes a string in single quotes or {_either(list(spec[1:]))}. Quote the value.")
    elif isinstance(spec, tuple):
        if val.text.upper() not in spec:
            result.error(f"{key} is {_safe(val)}, and Snowflake takes {_either(list(spec))} for {kind} files. Use one "
                         "of those.")


def _whole(result: Result, key: str, val: _Val, low: int, high: int | None = None) -> int | None:
    if val.kind != "number" or not val.text.lstrip("-").isdigit():
        result.error(f"{key} takes a whole number. Write it without quotes.")
        return None
    n = int(val.text)
    if n < low or (high is not None and n > high):
        span = f"from {low:,} to {high:,}" if high is not None else f"of {low:,} or more"
        result.error(f"{key} is {n:,}, and Snowflake accepts values {span}. Choose a value in that range.")
        return None
    return n


# ---------------------------------------------------------------------------- COPY INTO


def _copy(result: Result, info: _Info, cur: _Cursor) -> None:
    tok = cur.peek()
    unload = tok is not None and (tok.token_type == TokenType.PARAMETER or tok.token_type in _STRINGS)
    result.kind = "copy_into_location" if unload else "copy_into_table"
    target_url: str | None = None
    columns = ""
    if unload and tok is not None and tok.token_type in _STRINGS and not tok.text.startswith("@"):
        target_url = cur.take().text
        result.name = "external location"
    elif unload:
        info.stage = _stage_ref(cur, "COPY INTO")
        result.name = str(info.stage)
    else:
        table = _name(cur, "The table in COPY INTO")
        result.name = str(table)
        result.properties["table_key"] = table.key
        if cur.at(TokenType.L_PAREN):
            columns = cur.group("The column list")
            result.properties["columns"] = columns
    if not cur.accept("FROM"):
        raise _Stop("COPY INTO needs FROM and its source after the target. Add it.")
    source_url: str | None = None
    query = ""
    nxt = cur.peek()
    if nxt is None:
        raise _Stop("FROM has no source after it. Add a stage, a location or a query.")
    if nxt.token_type == TokenType.L_PAREN:
        query = cur.group("FROM")
        info.transform = not unload
        result.properties["transform" if not unload else "query"] = query
    elif unload:
        result.properties["source"] = str(_name(cur, "The table in FROM"))
    elif nxt.token_type == TokenType.PARAMETER or (nxt.token_type in _STRINGS and nxt.text.startswith("@")):
        info.stage = _stage_ref(cur, "FROM")
    elif nxt.token_type in _STRINGS:
        source_url = cur.take().text
    else:
        raise _Stop("COPY INTO a table loads from a stage written with @, an external location in single quotes, or a "
                    "SELECT from a stage in parentheses. Use one of those after FROM.")
    if info.stage is not None:
        result.properties["stage"] = str(info.stage)
        result.properties["stage_kind"] = info.stage.kind
        if info.stage.name is not None and info.stage.kind == "named":
            result.properties["stage_key"] = info.stage.name.key
    props, groups, files, partition, header = _copy_clauses(cur)
    info.copy_opts = props
    result.properties.update({k: v.text for k, v in props.items()})
    if files is not None:
        result.properties["FILES"] = files
    if partition:
        result.properties["PARTITION BY"] = partition
    if header:
        result.properties["HEADER"] = "TRUE"
    location = target_url if unload else source_url
    if location is not None:
        result.properties["URL"] = location
        cloud = _url(result, location, "The location", prefix_warning=not unload)
        info.external = True
        _integration(result, props, groups, cloud)
        if "ENCRYPTION" in groups:
            _encryption(result, groups["ENCRYPTION"], cloud, True)
    else:
        for key in sorted({"STORAGE_INTEGRATION", "CREDENTIALS", "ENCRYPTION"} & (set(props) | set(groups))):
            result.error(f"{key} goes with an external location in single quotes, and this COPY uses a stage, which "
                         f"holds its own access settings. Remove {key}.")
    if "FILE_FORMAT" in groups:
        _format_group(result, info, groups["FILE_FORMAT"], "unload" if unload else "load")
    _copy_option_values(result, props, load=not unload)
    if unload:
        _unload_rules(result, props, groups, files, partition, query)
    else:
        _load_rules(result, info, props, groups, files, partition, query, columns)


def _copy_clauses(cur: _Cursor) -> tuple[dict[str, _Val], dict[str, dict[str, _Val]], list[str] | None, str, bool]:
    props: dict[str, _Val] = {}
    groups: dict[str, dict[str, _Val]] = {}
    files: list[str] | None = None
    partition = ""
    header = False
    while not cur.done():
        if cur.at(TokenType.PARTITION_BY) or cur.accept("PARTITION", "BY"):
            if cur.at(TokenType.PARTITION_BY):
                cur.take()
            if partition:
                raise _Stop("PARTITION BY is given twice. Keep one.")
            partition = _group_or_rest(cur)
            continue
        if cur.word() == "HEADER" and not _is_property(cur):
            cur.take()
            header = True
            continue
        if not _is_property(cur):
            tok = cur.take()
            raise _Stop(f"{_safe(tok.text)} isn't a clause COPY INTO takes here. Write each option as NAME = value, "
                        "and check it against Snowflake's COPY INTO reference.")
        key = cur.word()
        if key == "FILES":
            cur.i += 2
            if files is not None:
                raise _Stop("FILES is given twice. List every file in one FILES, separated by commas.")
            files = _strings(cur, "FILES")
        elif key in ("INCLUDE_METADATA", "FILE_PROCESSOR"):
            cur.i += 2
            if key in groups:
                raise _Stop(f"{key} is given twice. Keep one.")
            groups[key] = {"text": _Val("group", cur.group(key))}
        elif key in COPY_GROUPS:
            cur.i += 2
            if key in groups:
                raise _Stop(f"{key} is given twice. Keep one.")
            groups[key] = _options(cur, key)
        else:
            _percent_needs_quotes(cur)
            _properties_into(cur, props)
    return props, groups, files, partition, header


def _copy_option_values(result: Result, props: dict[str, _Val], load: bool) -> None:
    """Each copy option known, in the right direction, with a value of the right kind."""
    mine, theirs = (LOAD_OPTIONS, UNLOAD_OPTIONS) if load else (UNLOAD_OPTIONS, LOAD_OPTIONS)
    for key in sorted(props):
        val = props[key]
        if key in COPY_SHARED or key in mine:
            pass
        elif key in theirs:
            result.error(f"{key} is an option for {'unloading to a location' if load else 'loading into a table'}, "
                         f"and this {'loads' if load else 'unloads'}. Remove it.")
            continue
        elif key in ALL_FORMAT_OPTIONS or key == "TYPE":
            result.error(f"{key} is a file format option. Put it inside FILE_FORMAT = ( ... ).")
            continue
        else:
            result.error(f"{key} isn't a COPY INTO option Snowflake documents. Check its spelling against the COPY "
                         "INTO reference.")
            continue
        if key in LOAD_BOOLS or key in UNLOAD_BOOLS:
            if val.kind != "bool":
                result.error(f"{key} takes TRUE or FALSE. Write one of them without quotes.")
        elif key == "SIZE_LIMIT":
            _whole(result, key, val, 1)
        elif key == "MAX_FILE_SIZE":
            _whole(result, key, val, 1, MAX_UNLOAD_FILE_SIZE)
        elif key == "MATCH_BY_COLUMN_NAME" and val.text.upper() not in MATCH_BY:
            result.error(f"MATCH_BY_COLUMN_NAME is {_safe(val)}, and Snowflake takes {_either(list(MATCH_BY))}. Use "
                         "one of those.")
        elif key == "LOAD_MODE" and val.text.upper() not in LOAD_MODES:
            result.error(f"LOAD_MODE is {_safe(val)}, and Snowflake takes FULL_INGEST or ADD_FILES_COPY. Use one of "
                         "those.")
        elif key == "ON_ERROR":
            _on_error(result, val)
        elif key == "PATTERN":
            _pattern(result, val)
        elif key == "VALIDATION_MODE":
            mode = val.text.upper()
            if load and not re.fullmatch(r"RETURN_\d+_ROWS|RETURN_ERRORS|RETURN_ALL_ERRORS", mode):
                result.error(f"VALIDATION_MODE is {_safe(val)}, and a load takes RETURN_n_ROWS (such as RETURN_10_ROWS), "
                             "RETURN_ERRORS or RETURN_ALL_ERRORS. Use one of those.")
            elif not load and mode != "RETURN_ROWS":
                result.error(f"VALIDATION_MODE is {_safe(val)}, and an unload takes only RETURN_ROWS. Use it, or "
                             "remove VALIDATION_MODE to unload.")


def _on_error(result: Result, val: _Val) -> None:
    text = val.text.upper()
    m = _ON_ERROR.fullmatch(text)
    if m is None:
        result.error(f"ON_ERROR is {_safe(val)}, and Snowflake takes CONTINUE, SKIP_FILE, SKIP_FILE_n, 'SKIP_FILE_n%' "
                     "or ABORT_STATEMENT. Use one of those.")
        return
    result.properties["on_error"] = {"mode": "SKIP_FILE" if m.group(2) or m.group(3) else m.group(1)}
    if m.group(2):
        n = int(m.group(2))
        result.properties["on_error"]["rows"] = n
        if n < 1:
            result.error("ON_ERROR SKIP_FILE_0 skips at 0 error rows. Use SKIP_FILE to skip a file at its first "
                         "error, or a number of 1 or more.")
    elif m.group(3):
        pct = float(m.group(3))
        result.properties["on_error"]["percent"] = pct
        if val.kind != "string":
            result.error("ON_ERROR with a percentage needs single quotes, as in ON_ERROR = 'SKIP_FILE_10%'. Add them.")
        if not 0 < pct <= 100:
            result.error("ON_ERROR's percentage is outside 0 to 100, so it never or always skips. Choose a percentage "
                         "above 0 and up to 100.")


def _pattern(result: Result, val: _Val) -> None:
    if val.kind != "string":
        result.error("PATTERN takes a regular expression in single quotes. Quote it.")
        return
    try:
        re.compile(val.text)
    except (RecursionError, OverflowError):
        result.error("PATTERN is nested too deeply, or repeats too many times, for this check to compile. Simplify "
                     "it, or try it in a Snowflake worksheet.")
    except re.error as err:
        where = f" at position {err.pos}" if err.pos is not None else ""
        result.error(f"PATTERN isn't a regular expression that compiles{where}. Check its brackets, parentheses and "
                     "escapes, and remember that a literal dot is written as a backslash and a dot.")


def _load_rules(result: Result, info: _Info, props: dict[str, _Val], groups: dict[str, dict[str, _Val]],
                files: list[str] | None, partition: str, query: str, columns: str) -> None:
    if partition:
        result.error("PARTITION BY is for unloading to a location, and this COPY loads into a table. Remove it.")
    upper = {k: v.text.upper() for k, v in props.items()}
    match = upper.get("MATCH_BY_COLUMN_NAME", "NONE")
    if files is not None:
        if not files:
            result.error("FILES is empty. List the files to load, or remove FILES.")
        if len(files) > MAX_FILES:
            result.error(f"FILES lists {len(files):,} files, and Snowflake takes at most {MAX_FILES:,}. Use PATTERN, "
                         "or split the load.")
        if "PATTERN" in props:
            result.warn("FILES and PATTERN are both given, and Snowflake then loads only the FILES. Keep one of them, "
                        "as Snowflake recommends.")
    if info.transform:
        _transform(result, info, query)
        for key in ("MATCH_BY_COLUMN_NAME", "INFER_NESTED_TYPES"):
            if key in props:
                result.error(f"{key} can't be used with a SELECT transform. Remove it, or load without the transform.")
        if "VALIDATION_MODE" in props:
            result.error("VALIDATION_MODE doesn't work with a COPY that transforms data. Remove it, or validate a load "
                         "without the SELECT.")
        if upper.get("LOAD_MODE") == "ADD_FILES_COPY":
            result.error("LOAD_MODE = ADD_FILES_COPY works only without a transform. Remove the SELECT, or use "
                         "FULL_INGEST.")
    elif columns:
        result.warn("Snowflake's COPY INTO reference shows a column list only with a SELECT transform. Load through "
                    "FROM (SELECT ...) to choose the columns.")
    if match != "NONE" and "VALIDATION_MODE" in props:
        result.error("MATCH_BY_COLUMN_NAME can't be used with VALIDATION_MODE. Remove one of them.")
    if "INCLUDE_METADATA" in groups and match == "NONE":
        result.error("INCLUDE_METADATA works only with MATCH_BY_COLUMN_NAME. Add MATCH_BY_COLUMN_NAME, or remove "
                     "INCLUDE_METADATA.")
    if "FILE_PROCESSOR" in groups:
        result.warn("FILE_PROCESSOR loads unstructured data through a function, which this PC doesn't check. Check it "
                    "in a Snowflake worksheet.")
    enforce, truncate = upper.get("ENFORCE_LENGTH"), upper.get("TRUNCATECOLUMNS")
    if enforce in ("TRUE", "FALSE") and truncate in ("TRUE", "FALSE"):
        if enforce == truncate:
            result.error("ENFORCE_LENGTH and TRUNCATECOLUMNS say opposite things, since ENFORCE_LENGTH is "
                         "TRUNCATECOLUMNS with reverse logic. Keep one of them.")
        else:
            result.warn("ENFORCE_LENGTH and TRUNCATECOLUMNS are the same setting with reverse logic, so one is enough. "
                        "Remove one of them.")
    if upper.get("FORCE") == "TRUE":
        result.warn("FORCE = TRUE loads files again even when they were loaded before, which can duplicate rows. Keep "
                    "it only if you mean to reload.")
        if upper.get("LOAD_UNCERTAIN_FILES") == "TRUE":
            result.warn("LOAD_UNCERTAIN_FILES adds nothing when FORCE = TRUE, which already loads every file. Remove "
                        "LOAD_UNCERTAIN_FILES.")


def _transform(result: Result, info: _Info, query: str) -> None:
    tree = _parse(query)
    if not isinstance(tree, exp.Select):
        result.error("The SELECT in this transform isn't Snowflake SQL this check can read. Check its syntax, and keep "
                     "it to one SELECT from a stage.")
        return
    if tree.args.get("distinct") is not None:
        result.error("A COPY transform doesn't support DISTINCT. Remove it, and remove duplicates after loading.")
    try:
        tokens = Snowflake().tokenize(query)
    except TokenError:  # parsed above, so unreachable in practice, and then the stage stays unknown
        return
    inner = _Cursor(query, tokens)
    while not inner.done():
        tok = inner.peek()
        if tok is not None and (tok.token_type == TokenType.PARAMETER and tok.text == "@"
                                or tok.token_type in _STRINGS and tok.text.startswith("@")):
            info.stage = _stage_ref(inner, "The transform's FROM")
            break
        if tok is not None and tok.token_type in _STRINGS and "://" in tok.text:
            result.error("A COPY transform reads only from a named stage or your user stage, not from a storage "
                         "address. Create a stage for the location and select from it.")
            return
        inner.take()
    if info.stage is None:
        result.error("The SELECT in this transform doesn't read from a stage. Name one with @ in its FROM.")
        return
    result.properties["stage"] = str(info.stage)
    result.properties["stage_kind"] = info.stage.kind
    if info.stage.kind == "table":
        result.error("A COPY transform reads only from a named stage or your user stage, not from a table stage. Use "
                     "a named stage, or load without the transform.")


def _unload_rules(result: Result, props: dict[str, _Val], groups: dict[str, dict[str, _Val]],
                  files: list[str] | None, partition: str, query: str) -> None:
    for key in sorted(set(groups) & LOAD_GROUPS) + (["FILES"] if files is not None else []):
        result.error(f"{key} is an option for loading into a table, and this unloads. Remove it.")
    if query:
        tree = _parse(query)
        if not isinstance(tree, exp.Query):
            result.error("The query in FROM isn't a query this check can read as Snowflake SQL. Check its syntax, and "
                         "keep it to one SELECT.")
    upper = {k: v.text.upper() for k, v in props.items()}
    if partition:
        for key, bad in (("OVERWRITE", "TRUE"), ("SINGLE", "TRUE"), ("INCLUDE_QUERY_ID", "FALSE")):
            if upper.get(key) == bad:
                result.error(f"PARTITION BY can't be used with {key} = {bad}. Remove one of them.")
    if upper.get("INCLUDE_QUERY_ID") == "TRUE":
        for key in ("SINGLE", "OVERWRITE"):
            if upper.get(key) == "TRUE":
                result.error(f"INCLUDE_QUERY_ID = TRUE can't be used with {key} = TRUE. Remove one of them.")


# ---------------------------------------------------------------------------- PUT and GET


def _put_get(result: Result, info: _Info, cur: _Cursor, word: str) -> None:
    result.error(f"{word} is a client command that {'uploads files from this PC to' if word == 'PUT' else 'downloads files from'} "
                 f"a stage{'' if word == 'PUT' else ' to this PC'}, and Snowflake's SQL API doesn't run it, so the Snowflake "
                 "engine here can't either. Run it from the Snowflake CLI or a Snowflake driver, and keep the rest of "
                 "the statements here.")
    if word == "PUT":
        result.properties["local"] = _local(cur, word)
        info.stage = _stage_ref(cur, "PUT")
    else:
        info.stage = _stage_ref(cur, "GET")
        result.properties["local"] = _local(cur, word)
    result.name = str(info.stage)
    result.properties["stage"] = str(info.stage)
    result.properties["stage_kind"] = info.stage.kind
    props: dict[str, _Val] = {}
    while not cur.done():
        if not _is_property(cur):
            tok = cur.take()
            raise _Stop(f"{_safe(tok.text)} isn't an option {word} takes. Check it against Snowflake's {word} reference.")
        _properties_into(cur, props)
    result.properties.update({k: v.text for k, v in props.items()})
    allowed = PUT_OPTIONS if word == "PUT" else GET_OPTIONS
    for key in sorted(props):
        spec = allowed.get(key)
        if spec is None:
            result.error(f"{key} isn't a {word} option. Use {_either(sorted(allowed))}.")
        elif spec == "int":
            _whole(result, key, props[key], 1, 99)
        elif spec == "str":
            _pattern(result, props[key])
        else:
            _option_value(result, key, props[key], spec, word)
    if info.stage.kind != "named" or info.stage.name is None:
        return
    result.properties["stage_key"] = info.stage.name.key


def _local(cur: _Cursor, word: str) -> str:
    """The file:// path, quoted or not."""
    tok = cur.peek()
    if tok is not None and tok.token_type in _STRINGS:
        text = cur.take().text
    elif tok is not None and tok.token_type == TokenType.URI_START:
        first = last = cur.take()
        while not cur.done():
            nxt = cur.peek()
            if nxt is None or nxt.start != last.end + 1:
                break
            last = cur.take()
        text = cur.text[first.start:last.end + 1]
    else:
        raise _Stop(f"{word} needs a local path that starts with file and two slashes. Add it.")
    if not text.lower().startswith("file://"):
        raise _Stop(f"{word}'s local path needs to start with file and two slashes. Add them.")
    return text


# ---------------------------------------------------------------------------- across statements


def _resolve(parsed: list[tuple[Result, _Info, list[str]]]) -> None:
    """Stages and file formats named by the statements, found among them or reported as on Snowflake."""
    stages: dict[str, tuple[int, Result, _Info]] = {}
    formats: dict[str, tuple[int, Result, _Info]] = {}
    for n, (result, info, _s) in enumerate(parsed):
        table = {"stage": stages, "file_format": formats}.get(result.kind)
        if table is None or "name_key" not in result.properties:
            continue
        key = result.properties["name_key"]
        if key in table:
            result.warn(f"{'Stage' if result.kind == 'stage' else 'File format'} {result.name} is created more than "
                        "once in these statements, and the later one replaces the earlier. Keep one definition.")
        table[key] = (n, result, info)

    def find(table: dict[str, tuple[int, Result, _Info]], ref: _Name) -> tuple[int, Result, _Info] | None:
        if ref.key in table:
            return table[ref.key]
        last = ref.key.split(".")[-1]
        found = [v for k, v in table.items() if k.split(".")[-1] == last and ("." not in k or "." not in ref.key)]
        return found[0] if len(found) == 1 else None

    for n, (result, info, _s) in enumerate(parsed):
        if result.kind == "stage" and info.format_name is not None:
            _format_ref(result, info, find(formats, info.format_name), n)
        if result.kind not in ("copy_into_table", "copy_into_location", "put", "get"):
            continue
        stage_info: _Info | None = None
        if info.stage is not None and info.stage.kind == "named" and info.stage.name is not None:
            hit = find(stages, info.stage.name)
            if hit is None:
                result.properties["stage_resolved"] = "assumed on Snowflake"
                result.warn(f"Stage @{info.stage.name} isn't created in these statements, so this check takes it to "
                            "exist on Snowflake already. Make sure it does and that your role can use it.")
            else:
                where, stage_result, stage_info = hit
                result.properties["stage_resolved"] = "in these statements"
                if where > n:
                    result.warn(f"Stage {stage_result.name} is created after this statement. Move its CREATE STAGE "
                                "before the statements that use it.")
                if result.kind in ("put", "get") and stage_info.external:
                    result.error(f"{result.kind.upper()} works only with internal stages, and stage {stage_result.name} "
                                 "is external. Use your cloud's own tools for its files, or use an internal stage.")
        if result.kind in ("put", "get"):
            continue
        if info.format_name is not None:
            hit = find(formats, info.format_name)
            _format_ref(result, info, hit, n)
        elif not info.format_type and stage_info is not None:
            # No FILE_FORMAT on the COPY: the stage's own, if it is in the set.
            info.format_type, info.format_opts = stage_info.format_type, stage_info.format_opts
            if not info.format_type and stage_info.format_name is not None:
                hit = find(formats, stage_info.format_name)
                if hit is not None:
                    info.format_type, info.format_opts = _format_of(hit[1])
        _typed_rules(result, info)


def _format_ref(result: Result, info: _Info, hit: tuple[int, Result, _Info] | None, n: int) -> None:
    if info.format_name is None:
        return
    if hit is None:
        result.properties["file_format_resolved"] = "assumed on Snowflake"
        result.warn(f"File format {info.format_name} isn't created in these statements, so this check takes it to "
                    "exist on Snowflake already. Make sure it does and that your role can use it.")
        return
    where, fmt, _info = hit
    result.properties["file_format_resolved"] = "in these statements"
    if where > n:
        result.warn(f"File format {fmt.name} is created after this statement. Move its CREATE FILE FORMAT before the "
                    "statements that use it.")
    if not info.format_type:
        info.format_type, info.format_opts = _format_of(fmt)


def _format_of(fmt: Result) -> tuple[str, dict[str, _Val]]:
    kind = fmt.properties.get("TYPE", "")
    opts = {k: _Val("bool" if v.upper() in ("TRUE", "FALSE") else "string", v)
            for k, v in fmt.properties.get("options", {}).items()}
    return kind, opts


def _typed_rules(result: Result, info: _Info) -> None:
    """The rules that depend on the file format's type, once it is known (given inline, or resolved)."""
    kind = info.format_type
    if not kind or kind == "CUSTOM":
        return
    result.properties["file_format_type"] = kind
    upper = {k: v.text.upper() for k, v in info.copy_opts.items()}
    if result.kind == "copy_into_location":
        if kind not in UNLOAD_TYPES:
            result.error(f"COPY INTO a location unloads CSV, JSON or PARQUET files, and this file format is {kind}. Use "
                         "one of those types.")
        elif kind == "JSON":
            result.warn("JSON unloads only from a single VARIANT or OBJECT column. Make sure the query returns one, such "
                        "as OBJECT_CONSTRUCT(*).")
        if upper.get("SINGLE") == "TRUE" and "FILE_EXTENSION" in info.format_opts:
            result.warn("FILE_EXTENSION is ignored when SINGLE = TRUE. Put the extension in the path's file name instead.")
        return
    match = upper.get("MATCH_BY_COLUMN_NAME", "NONE")
    if match != "NONE" and kind not in MATCH_BY_TYPES:
        result.error(f"MATCH_BY_COLUMN_NAME works with CSV, JSON, AVRO, ORC and PARQUET files, and this file format is "
                     f"{kind}. Remove it, or use one of those types.")
    if match != "NONE" and kind == "CSV" and info.format_opts.get("PARSE_HEADER", _Val("bool", "FALSE")).text.upper() != "TRUE":
        result.warn("MATCH_BY_COLUMN_NAME reads CSV column names from the header only with PARSE_HEADER = TRUE. Add it "
                    "to the file format.")
    if upper.get("LOAD_MODE") == "ADD_FILES_COPY" and kind != "PARQUET":
        result.error("LOAD_MODE = ADD_FILES_COPY copies raw Parquet files only, and this file format is "
                     f"{kind}. Use FULL_INGEST.")
