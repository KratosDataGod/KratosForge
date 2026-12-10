"""Differential test of local T-SQL against T-SQL's documented rules, on generated inputs.

There is no warehouse in CI, so the reference is a small Python model of each rule as Microsoft's T-SQL
reference states it (the URL is on each family). A seeded generator draws inputs, the model gives T-SQL's
answer, and the local engine must give the same one. Each text input is written both as '...' and as N'...',
the Unicode literal most T-SQL is written with.

An answer that differs, or an error, must be named in KNOWN until it is fixed or refused by name. A KNOWN entry
that no case needs any more fails too, so the list says only what still differs.
"""

from __future__ import annotations

import calendar
import datetime as dt
import random
import re
from decimal import ROUND_DOWN, ROUND_HALF_UP, Decimal

import pytest

from fabric_desktop.localdata import LocalData

DOCS = "https://learn.microsoft.com/en-us/sql/t-sql/"
SEED = 20261117
WORDS = ["", "a", "abc", "Hello World", "  pad  ", "ab  ", "aBc", "x_y%z", "é", "abcabc", "B", "b"]

# (family, literal prefix) pairs that still differ, and why. Delete an entry once it is fixed.
KNOWN: dict[tuple[str, str], str] = {}


def _sub(s: str, start: int, length: int) -> str:
    # functions/substring-transact-sql: "If start is less than 1, the returned expression will begin at the
    # first character ... the characters returned is the largest value of either the sum of start + length - 1
    # or 0."
    first, end = max(start, 1), start + length
    return s[first - 1:end - 1] if end > first else ""


def _charindex(find: str, text: str, start: int) -> int:
    # functions/charindex-transact-sql: start "0 or negative ... the search starts at the beginning";
    # 0 when not found. An empty search text gives 0 (docs/sql-compatibility.md, Local T-SQL text).
    if find == "":
        return 0
    i = text.find(find, max(start, 1) - 1)
    return i + 1 if i >= 0 else 0


def _tdiv(a: int, b: int) -> int:
    # language-elements/divide-transact-sql: an integer result is truncated toward zero.
    q = abs(a) // abs(b)
    return q if (a < 0) == (b < 0) else -q


def _round(x: Decimal, places: int, mode: str) -> Decimal:
    # functions/round-transact-sql: ROUND(748.58, -1) is 750.00; a non-zero third argument truncates.
    step = Decimal(1).scaleb(-places)
    return x.quantize(step, rounding=mode) if places >= 0 else (x / step).quantize(Decimal(1), rounding=mode) * step


def _like(text: str, pattern: str) -> bool:
    # language-elements/like-transact-sql: % _ [a-c] [^a]; the text's trailing spaces don't count with ANSI
    # padding (docs/sql-compatibility.md, Local T-SQL text).
    rx, i = "", 0
    while i < len(pattern):
        c = pattern[i]
        if c == "[":
            j = pattern.index("]", i + 1)
            body = pattern[i + 1:j]
            rx += "[^" + re.escape(body[1:]) + "]" if body.startswith("^") else "[" + body + "]"
            i = j
        else:
            rx += {"%": ".*", "_": "."}.get(c, re.escape(c))
        i += 1
    compiled = re.compile(rx, re.S)
    return bool(compiled.fullmatch(text) or compiled.fullmatch(text.rstrip(" ")))


def _week_start(d: dt.date) -> dt.date:
    return d - dt.timedelta(days=(d.weekday() + 1) % 7)  # Sunday, a warehouse's DATEFIRST 7


def _boundaries(unit: str, a: dt.date, b: dt.date) -> int:
    # functions/datediff-transact-sql: "the count ... of the specified datepart boundaries crossed".
    return {"year": lambda: b.year - a.year,
            "quarter": lambda: (b.year * 4 + (b.month - 1) // 3) - (a.year * 4 + (a.month - 1) // 3),
            "month": lambda: (b.year * 12 + b.month) - (a.year * 12 + a.month),
            "day": lambda: (b - a).days,
            "week": lambda: (_week_start(b) - _week_start(a)).days // 7}[unit]()


def _add_months(d: dt.date, n: int) -> dt.date:
    # functions/dateadd-transact-sql: a month step to a shorter month ends on its last day.
    m = d.month - 1 + n
    y, m = d.year + m // 12, m % 12 + 1
    return dt.date(y, m, min(d.day, calendar.monthrange(y, m)[1]))


def _datetime_ms(ms: int) -> int:
    # data-types/datetime-transact-sql, "Rounding of datetime fractional second precision": .990-.991 is .990,
    # .992-.994 is .993, .995-.998 is .997, and .999 is the next second.
    return ms - ms % 10 + {0: 0, 1: 0, 2: 3, 3: 3, 4: 3, 5: 7, 6: 7, 7: 7, 8: 7, 9: 10}[ms % 10]


def _style_0(t: dt.datetime) -> str:
    # functions/cast-and-convert-transact-sql: style 0 (and 100), the default for datetime and smalldatetime, is
    # "mon dd yyyy hh:miAM (or PM)": the day and the hour each take two places.
    return f"{t:%b} {t.day:2d} {t.year} {(t.hour - 1) % 12 + 1:2d}:{t:%M}{t:%p}"


def _stepped(us: int, digits: int) -> int:
    # data-types/datetime2-transact-sql and time-transact-sql: a value with more digits of a second than the
    # type's n is rounded to n (half up), not cut.
    step = 10 ** (6 - digits)
    return (us + step // 2) // step * step


def _with_digits(t: dt.datetime, digits: int, shape: str = "%Y-%m-%d %H:%M:%S") -> str:
    # cast-and-convert: CAST to text of a datetime2(n) or time(n) is style 121, with n digits of a second, zeros
    # too; datetime2 and time with no n are datetime2(7) and time(7).
    whole = t.strftime(shape)
    return whole if digits == 0 else whole + "." + f"{t.microsecond:06d}0"[:digits]


def cases(prefix: str) -> list[tuple[str, str, object]]:
    """(family, T-SQL expression, T-SQL's answer) for seeded inputs; text written as ``prefix``'...'."""
    r = random.Random(SEED)

    def q(s: str | None) -> str:
        return "NULL" if s is None else prefix + "'" + s.replace("'", "''") + "'"

    out: list[tuple[str, str, object]] = []
    for _ in range(80):
        s, start, length = r.choice(WORDS), r.randint(-4, 9), r.randint(0, 8)
        out.append(("SUBSTRING", f"SUBSTRING({q(s)}, {start}, {length})", _sub(s, start, length)))
        n = r.randint(0, 8)
        out.append(("LEFT", f"LEFT({q(s)}, {n})", s[:n]))
        out.append(("RIGHT", f"RIGHT({q(s)}, {n})", s[-n:] if n else ""))
        find, start = r.choice(["a", "b", "c", "", " ", "bc", "A", "abc", "l"]), r.randint(-2, 8)
        out.append(("CHARINDEX", f"CHARINDEX({q(find)}, {q(s)}, {start})", _charindex(find, s, start)))
        n = r.randint(-2, 3)  # functions/replicate-transact-sql: a negative count gives NULL
        out.append(("REPLICATE", f"REPLICATE({q(s)}, {n})", None if n < 0 else s * n))
    for s in WORDS:  # functions/len-transact-sql: trailing spaces aren't counted
        out.append(("LEN", f"LEN({q(s)})", len(s.rstrip(" "))))
    codes = random.Random(SEED + 2)  # its own draws too
    for _ in range(40):
        # functions/ascii-transact-sql and unicode-transact-sql: the code of the first character; '' gives NULL.
        s = codes.choice([w for w in WORDS if w.isascii()])
        out.append(("ASCII", f"ASCII({q(s)})", ord(s[0]) if s else None))
        s = codes.choice(WORDS)
        out.append(("UNICODE", f"UNICODE({q(s)})", ord(s[0]) if s else None))
        # functions/char-transact-sql: "CHAR returns a NULL value for integer expressions outside this input
        # range" (0 to 255); a fraction is cut toward zero as the int conversion does. 128 to 255 depend on the
        # collation's code page, so they aren't drawn.
        n = codes.choice([codes.randint(-5, 127), codes.randint(256, 400), round(codes.uniform(-2.9, 127.9), 1)])
        # + '|' keeps a digit's character from reading back as a number; NULL + '|' is NULL.
        out.append(("CHAR", f"CHAR({n}) + '|'", chr(int(n)) + "|" if 0 <= int(n) <= 127 else None))
    counts = random.Random(SEED + 1)  # its own draws, so the families after it keep their inputs
    for _ in range(40):
        # functions/space-transact-sql and replicate-transact-sql: a negative count gives NULL, and a count
        # with a fraction is made an int first, which cuts it toward zero (data-type-conversion-database-engine).
        n = counts.choice([counts.randint(-3, 4), round(counts.uniform(-2.9, 3.9), 1)])
        whole = int(n)
        out.append(("SPACE", f"SPACE({n})", None if whole < 0 else " " * whole))
        s = counts.choice(WORDS)
        out.append(("REPLICATE", f"REPLICATE({q(s)}, {n})", None if whole < 0 else s * whole))
    for _ in range(80):
        a, b = r.randint(-30, 30), r.choice([x for x in range(-9, 10) if x])
        out.append(("INTDIV", f"{a} / {b}", _tdiv(a, b)))
        # language-elements/modulo-transact-sql: the result takes the sign of the dividend.
        out.append(("MOD", f"{a} % {b}", a - b * _tdiv(a, b)))
        x, places = Decimal(r.randint(-99999, 99999)) / 1000, r.randint(-2, 2)
        dec = f"CAST({x} AS DECIMAL(10,3))"
        out.append(("ROUND", f"ROUND({dec}, {places})", _round(x, places, ROUND_HALF_UP)))
        out.append(("ROUND_TRUNCATE", f"ROUND({dec}, {places}, 1)", _round(x, places, ROUND_DOWN)))
        # functions/cast-and-convert-transact-sql: decimal to int truncates.
        out.append(("CAST_INT", f"CAST({dec} AS INT)", int(x)))
    texts = WORDS + ["a ", "A", "abc ", "b  "]
    for _ in range(80):
        a = r.choice(texts)
        b = a.rstrip(" ") + " " * r.randint(0, 2) if r.random() < 0.3 else r.choice(texts)  # padding counts
        # A warehouse's Latin1_General_100_BIN2_UTF8: code point order, trailing spaces don't count.
        out.append(("EQ", f"CASE WHEN {q(a)} = {q(b)} THEN 1 ELSE 0 END", int(a.rstrip(" ") == b.rstrip(" "))))
        out.append(("LT", f"CASE WHEN {q(a)} < {q(b)} THEN 1 ELSE 0 END",
                    int(a.rstrip(" ").encode() < b.rstrip(" ").encode())))
        s, p = r.choice(WORDS + ["a1", "Abc", "abc  "]), r.choice(
            ["a%", "%c", "_b_", "%", "[a-c]%", "[^a]%", "%[0-9]%", "H%d", "[aA]%", "%_", "__", "a[bB]c%",
             "[ab][^b]%", "%o W%"])
        out.append(("LIKE", f"CASE WHEN {q(s)} LIKE {q(p)} THEN 1 ELSE 0 END", int(_like(s, p))))
    for _ in range(100):
        a = dt.date(2023, 12, 25) + dt.timedelta(days=r.randint(-500, 500))
        b = dt.date(2023, 12, 25) + dt.timedelta(days=r.randint(-500, 500))
        unit, n = r.choice(["year", "quarter", "month", "day", "week"]), r.randint(-14, 14)
        out.append(("DATEDIFF", f"DATEDIFF({unit}, '{a}', '{b}')", _boundaries(unit, a, b)))
        out.append(("DATEADD", f"DATEADD(month, {n}, CAST('{a}' AS DATE))", _add_months(a, n)))
        e = _add_months(a, n)  # functions/eomonth-transact-sql
        out.append(("EOMONTH", f"EOMONTH('{a}', {n})", dt.date(e.year, e.month, calendar.monthrange(e.year, e.month)[1])))
        # functions/datepart-transact-sql with DATEFIRST 7: Sunday is 1; week 1 holds January 1.
        out.append(("WEEKDAY", f"DATEPART(weekday, CAST('{a}' AS DATE))", (a.weekday() + 1) % 7 + 1))
        out.append(("WEEK", f"DATEPART(week, CAST('{a}' AS DATE))", _boundaries("week", dt.date(a.year, 1, 1), a) + 1))
        out.append(("ISO_WEEK", f"DATEPART(iso_week, CAST('{a}' AS DATE))", a.isocalendar()[1]))
    for _ in range(40):
        args = [r.choice(["a", "b", None, ""]) for _ in range(r.randint(2, 4))]
        listed = ", ".join(map(q, args))
        # functions/concat-transact-sql and concat-ws-transact-sql skip NULL; + gives NULL.
        out.append(("CONCAT", f"CONCAT({listed})", "".join(x or "" for x in args)))
        out.append(("CONCAT_WS", f"CONCAT_WS('-', {listed})", "-".join(x for x in args if x is not None)))
        out.append(("PLUS", " + ".join(map(q, args)), None if None in args else "".join(x or "" for x in args)))
    nulls = random.Random(SEED + 3)  # WR-256: a NULL length in LEFT and RIGHT is NULL (functions/left-transact-sql)
    for _ in range(20):
        s = nulls.choice(WORDS)
        out.append(("LEFT_NULL", f"LEFT({q(s)}, {nulls.choice(['NULL', 'CAST(NULL AS INT)'])})", None))
        out.append(("RIGHT_NULL", f"RIGHT({q(s)}, {nulls.choice(['NULL', 'CAST(NULL AS BIGINT)'])})", None))
    times = random.Random(SEED + 4)  # WR-258: times below a second
    base = dt.datetime(2024, 1, 2, 13, 4, 5)
    for _ in range(60):
        us, digits = times.choice([times.randint(0, 999_999), times.randint(0, 99) * 10_000, 999_995]), times.randint(0, 6)
        t = base + dt.timedelta(seconds=times.randint(-90000, 90000), microseconds=us)
        text = t.strftime("%Y-%m-%d %H:%M:%S.%f")
        stepped = t.replace(microsecond=0) + dt.timedelta(microseconds=_stepped(t.microsecond, digits))
        out.append(("DATETIME2_N", f"CAST(CAST('{text}' AS DATETIME2({digits})) AS VARCHAR(30))",
                    _with_digits(stepped, digits)))
        out.append(("DATETIME2_N", f"CONVERT(VARCHAR(30), CAST('{text}' AS DATETIME2({digits})), 121)",
                    _with_digits(stepped, digits)))
        out.append(("TIME_N", f"CAST(CAST('{text[11:]}' AS TIME({digits})) AS VARCHAR(30))",
                    _with_digits(stepped, digits, "%H:%M:%S")))
        out.append(("DATETIME2_7", f"CAST(CAST('{text}' AS DATETIME2) AS VARCHAR(30))", _with_digits(t, 7)))
        out.append(("TIME_7", f"CAST(CAST('{text[11:]}' AS TIME) AS VARCHAR(30))", _with_digits(t, 7, "%H:%M:%S")))
        wide, narrow = times.randint(digits, 6), times.randint(0, digits)  # rounded again to fewer digits
        once = t.replace(microsecond=0) + dt.timedelta(microseconds=_stepped(t.microsecond, wide))
        twice = once.replace(microsecond=0) + dt.timedelta(microseconds=_stepped(once.microsecond, narrow))
        out.append(("DATETIME2_N", f"CAST(CAST(CAST('{text}' AS DATETIME2({wide})) AS DATETIME2({narrow})) AS VARCHAR(30))",
                    _with_digits(twice, narrow)))
        # datetime-transact-sql: text with at most 3 digits of a second, rounded to .000, .003 or .007; DATEADD of
        # a datetime is a datetime (dateadd-transact-sql: "the return type is the data type of the date argument").
        ms = times.randint(0, 999)
        m = t.replace(microsecond=ms * 1000)
        mtext = m.strftime("%Y-%m-%d %H:%M:%S.") + f"{ms:03d}"
        rounded = m.replace(microsecond=0) + dt.timedelta(milliseconds=_datetime_ms(ms))
        k = times.randint(-12, 12)
        added = rounded + dt.timedelta(milliseconds=k)
        added = added.replace(microsecond=0) + dt.timedelta(milliseconds=_datetime_ms(added.microsecond // 1000))
        out.append(("DATETIME_DATEADD", f"CONVERT(VARCHAR(30), DATEADD(millisecond, {k}, CAST('{mtext}' AS DATETIME)), 121)",
                    added.strftime("%Y-%m-%d %H:%M:%S.") + f"{added.microsecond // 1000:03d}"))
        out.append(("DATETIME_TEXT", f"CAST(CAST('{mtext}' AS DATETIME) AS VARCHAR(30))", _style_0(rounded)))
        out.append(("DATETIME_TEXT", f"CONVERT(VARCHAR(30), CAST('{text}' AS DATETIME2), 100)", _style_0(t)))
        # datename-transact-sql: every part but month and weekday is DATEPART's number as text.
        part = times.choice(["year", "quarter", "dayofyear", "day", "hour", "minute", "second", "millisecond",
                             "microsecond", "nanosecond", "month", "weekday"])
        number = {"year": t.year, "quarter": (t.month - 1) // 3 + 1, "dayofyear": t.timetuple().tm_yday,
                  "day": t.day, "hour": t.hour, "minute": t.minute, "second": t.second,
                  "millisecond": t.microsecond // 1000, "microsecond": t.microsecond,
                  "nanosecond": t.microsecond * 1000, "month": t.strftime("%B"), "weekday": t.strftime("%A")}[part]
        # + '|' keeps a number's text from reading back as a number.
        out.append(("DATENAME", f"DATENAME({part}, CAST('{text}' AS DATETIME2)) + '|'", f"{number}|"))
    mixed = random.Random(SEED + 3)  # its own draws, so the families above keep their inputs
    for _ in range(40):
        # data-types/data-type-precedence-transact-sql: text meeting an int is converted to the int, and
        # expressions/case-transact-sql, coalesce-transact-sql and set-operators-union-transact-sql take the type of
        # highest precedence; text for an int is a whole number with spaces around it, '' being 0.
        t, n = mixed.choice(["", " 7 ", "10", "9", "-3", "+4", "007", " 12"]), mixed.randint(-12, 12)
        whole = int(t) if t.strip() else 0
        out.append(("CASE_TEXT", f"CASE WHEN {n} > 99 THEN {n} ELSE {q(t)} END", whole))
        out.append(("IIF_TEXT", f"IIF({n} > 99, {n}, {q(t)})", whole))
        out.append(("COALESCE_TEXT", f"COALESCE(NULL, {q(t)}, {n})", whole))
        # MAX of an int column is the larger number; of a text column, the later text ('9' after '10').
        out.append(("UNION_TEXT", f"(SELECT MAX(a) FROM (SELECT {n} AS a UNION ALL SELECT {q(t)}) AS u)", max(n, whole)))
        out.append(("EXCEPT_TEXT", f"(SELECT COUNT(*) FROM (SELECT {whole} AS a EXCEPT SELECT {q(t)}) AS u)", 0))
    return (out + _regex_cases(random.Random(SEED + 3), q) + _null_cases(random.Random(SEED + 5), q)
            + _sizes_and_codes(random.Random(SEED + 6), q) + _text_date_cases(random.Random(SEED + 7), q)
            + _argument_cases(random.Random(SEED + 8), q) + _text_argument_cases(random.Random(SEED + 9), q)
            + _window_cases(random.Random(SEED + 10)))


# WR-278: (name, fewest, most) from each function's syntax on Microsoft Learn (functions/<name>-transact-sql)
_COUNTS = [("DAY", 1, 1), ("MONTH", 1, 1), ("YEAR", 1, 1), ("FLOOR", 1, 1), ("CEILING", 1, 1), ("SQUARE", 1, 1),
           ("LEN", 1, 1), ("UPPER", 1, 1), ("ABS", 1, 1), ("ISNULL", 2, 2), ("LEFT", 2, 2), ("REPLICATE", 2, 2),
           ("ROUND", 2, 3), ("CHARINDEX", 2, 3), ("EOMONTH", 1, 2), ("LTRIM", 1, 2), ("REPLACE", 3, 3),
           ("DATEADD", 3, 3), ("STUFF", 4, 4), ("CONCAT", 2, 254), ("GETDATE", 0, 0), ("PI", 0, 0)]


def _argument_cases(r: random.Random, q) -> list[tuple[str, str, object]]:
    out: list[tuple[str, str, object]] = []
    for _ in range(60):
        # Msg 174 "The %ls function requires %d argument(s)." and Msg 189 "... requires %d to %d arguments."
        name, fewest, most = r.choice(_COUNTS)
        n = r.choice([k for k in range(0, 6) if not fewest <= k <= most])
        args = ", ".join(r.choice(["1", q("a"), "CAST('2024-01-02' AS DATE)"]) for _ in range(n))
        said = (f"Msg 174, Level 16: The {name.lower()} function requires {fewest} argument(s)." if fewest == most else
                f"Msg 189, Level 16: The {name.lower()} function requires {fewest} to {most} arguments.")
        out.append(("ARITY", f"{name}({args})", f"error: {said}"))
        # data-type-conversion-database-engine: an int meeting a function that takes text is written as its digits
        v, k = r.randint(-999, 99999), r.randint(0, 4)
        t = str(v)
        out.append(("NUMBER_AS_TEXT", f"LOWER({v}) + '|'", t + "|"))
        out.append(("NUMBER_AS_TEXT", f"REVERSE({v}) + '|'", t[::-1] + "|"))
        out.append(("NUMBER_AS_TEXT", f"LEFT({v}, {k}) + '|'", t[:k] + "|"))
        out.append(("NUMBER_AS_TEXT", f"RIGHT({v}, {k}) + '|'", (t[-k:] if k else "") + "|"))
        out.append(("NUMBER_AS_TEXT", f"REPLACE({v}, 9, {q('x')}) + '|'", t.replace("9", "x") + "|"))
        out.append(("NUMBER_AS_TEXT", f"CHARINDEX(9, {v})", t.find("9") + 1))
        # cast-and-convert-transact-sql: text for an int is a whole number with spaces around it, '' being 0
        c = r.choice(["", " 2 ", "3", "0", "1"])
        w = "abcdef"
        out.append(("TEXT_AS_INT", f"LEFT({q(w)}, {q(c)}) + '|'", w[:int(c) if c.strip() else 0] + "|"))
    return out


# WR-280: data-types/int-bigint-smallint-and-tinyint-transact-sql, float-and-real-transact-sql, bit-transact-sql
_BYTES = {"INT": 4, "BIGINT": 8, "SMALLINT": 2, "TINYINT": 1, "FLOAT": 8, "REAL": 4, "BIT": 1}


def _text_argument_cases(r: random.Random, q) -> list[tuple[str, str, object]]:
    out: list[tuple[str, str, object]] = []
    for _ in range(40):
        # data-type-conversion-database-engine: an int where regexp-replace-, regexp-count-, quotename- and
        # patindex-transact-sql take text is written as its digits
        v, digit = r.randint(-999, 99999), str(r.randint(0, 9))
        t = str(v)
        out.append(("NUMBER_AS_TEXT_2", f"REGEXP_REPLACE({v}, {q(digit)}, {q('x')}) + '|'", t.replace(digit, "x") + "|"))
        out.append(("NUMBER_AS_TEXT_2", f"REGEXP_COUNT({v}, {digit})", t.count(digit)))
        out.append(("NUMBER_AS_TEXT_2", f"QUOTENAME({v})", f"[{t}]"))
        out.append(("NUMBER_AS_TEXT_2", f"PATINDEX({q('%' + digit + '%')}, {v})", t.find(digit) + 1))
        # datalength-transact-sql: "An expression of any data type", so a number's size in bytes; decimal-and-
        # numeric-transact-sql: precision 1-9 is 5 bytes, 10-19 9, 20-28 13 and 29-38 17
        kind = r.choice(sorted(_BYTES))
        out.append(("DATALENGTH_NUMBER", f"DATALENGTH(CAST({r.randint(0, 1)} AS {kind}))", _BYTES[kind]))
        p = r.randint(1, 38)
        out.append(("DATALENGTH_NUMBER", f"DATALENGTH(CAST(0 AS DECIMAL({p}, 0)))",
                    5 if p <= 9 else 9 if p <= 19 else 13 if p <= 28 else 17))
    return out


_INT_RANGES = {"TINYINT": (0, 255), "SMALLINT": (-2 ** 15, 2 ** 15 - 1), "INT": (-2 ** 31, 2 ** 31 - 1)}
_JSON_ESCAPED = {'"': '\\"', "\\": "\\\\", "/": "\\/", "\b": "\\b", "\f": "\\f", "\n": "\\n", "\r": "\\r",
                 "\t": "\\t"}


def _overflow(kind: str) -> str:
    return f"error: Msg 8115, Level 16: Arithmetic overflow error converting expression to data type {kind.lower()}."


def _sizes_and_codes(r: random.Random, q) -> list[tuple[str, str, object]]:
    """WR-276: integers of different sizes, NCHAR and STRING_ESCAPE."""
    out: list[tuple[str, str, object]] = []
    ops = {"+": lambda a, b: a + b, "-": lambda a, b: a - b, "*": lambda a, b: a * b}
    for _ in range(60):
        # data-types/data-type-precedence-transact-sql: "the data type with the lower precedence is first converted
        # to the data type with the higher precedence", and two of the same type keep it. A literal such as 2 is
        # an int; past the result's type is error 8115 in that type's name.
        kind = r.choice(["TINYINT", "SMALLINT"])
        low, high = _INT_RANGES[kind]
        v, op = r.choice([low, high, r.randint(low, high)]), r.choice(list(ops))
        n = r.randint(-3, 3)
        got = ops[op](v, n)
        fits = _INT_RANGES["INT"][0] <= got <= _INT_RANGES["INT"][1]
        out.append(("INT_SIZES", f"CAST({v} AS {kind}) {op} ({n})", got if fits else _overflow("INT")))
        m = r.randint(low, high) if r.random() < 0.5 else r.choice([low, high, 1])
        got = ops[op](v, m)
        out.append(("INT_SIZES", f"CAST({v} AS {kind}) {op} CAST({m} AS {kind})",
                    got if low <= got <= high else _overflow(kind)))
        # language-elements/unary-operators-negative: -tinyint is a smallint
        t = r.randint(0, 255)
        out.append(("NEG_TINYINT", f"-CAST({t} AS TINYINT) - CAST({t} AS TINYINT)", -2 * t))
    for _ in range(40):
        # functions/nchar-transact-sql: 0 through 1114111 with a supplementary-character collation; NULL outside
        code = r.choice([r.randint(32, 0xD7FF), r.randint(0xE000, 0x10FFFF), r.randint(-9, -1),
                         r.randint(0x110000, 0x110100)])
        out.append(("NCHAR", f"NCHAR({code}) + '|'", chr(code) + "|" if 0 <= code <= 0x10FFFF else None))
        # functions/string-escape-transact-sql: the JSON special characters, and CHAR(0) to CHAR(31) as \\u00XX
        pieces = [r.choice(["a", "é", '"', "\\", "/", "x y", chr(r.randint(0, 31))]) for _ in range(r.randint(1, 5))]
        text = " + ".join(q(p) if ord(p[0]) >= 32 else f"CHAR({ord(p)})" for p in pieces)
        want = "".join(_JSON_ESCAPED.get(c) or (f"\\u{ord(c):04x}" if ord(c) < 32 else c) for c in "".join(pieces))
        out.append(("STRING_ESCAPE", f"STRING_ESCAPE({text}, 'json')", want))
    return out


_MONTH_NAMES = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October",
                "November", "December"]


def _text_date_cases(r: random.Random, q) -> list[tuple[str, str, object]]:
    """WR-275: text read as a date with DATEFORMAT mdy, and a number of days added to a datetime.

    data-types/date-transact-sql: "A six-digit or eight-digit string is always interpreted as ymd", the numeric
    [m]m/dd/[yy]yy (mdy, with /, - or .), and the alphabetical mon [dd][,] yyyy and dd mon[,] yyyy forms; a
    two-digit year takes the cutoff 2049. language-elements/add-transact-sql: "can also add a number, in days, to a
    date", converted to a datetime (1/300 of a second, data-types/datetime-transact-sql) first."""
    out: list[tuple[str, str, object]] = []
    for _ in range(60):
        d = dt.date(1950, 1, 1) + dt.timedelta(days=r.randint(0, 36524))  # 1950 to 2049: two digits read back
        mon = _MONTH_NAMES[d.month - 1]
        text = r.choice([f"{d:%Y%m%d}", f"{d:%y%m%d}", f"{d.month}/{d.day}/{d.year}", f"{d:%m/%d/%Y}",
                         f"{d.month}-{d.day}-{d.year}", f"{d.month}.{d.day}.{d.year}", f"{d:%m/%d/%y}",
                         f"{mon[:3]} {d.day} {d.year}", f"{mon[:3]} {d.day}, {d.year}", f"{d.day} {mon[:3]} {d.year}",
                         f"{mon} {d.day}, {d.year}", f"{d.day} {mon.lower()} {d.year}"])
        out.append(("TEXT_DATE", f"TRY_CAST({q(text)} AS DATE)", d))
        out.append(("TEXT_DATE", f"DATEADD(day, 1, {q(text)})", f"{d + dt.timedelta(days=1)} 00:00:00"))  # a datetime
        out.append(("TEXT_DATE", f"CASE WHEN CAST('{d}' AS DATE) = {q(text)} THEN 1 ELSE 0 END", 1))
        ticks = r.randint(0, 300 * 86400 - 1)
        start = dt.datetime.combine(d, dt.time()) + dt.timedelta(milliseconds=(ticks * 10 + 1) // 3)
        n = r.choice([r.randint(-40, 40), round(r.uniform(-5, 5), 2)])
        total = ticks + round(Decimal(str(n)) * 300 * 86400)
        days, within = divmod(total, 300 * 86400)
        added = dt.datetime.combine(d + dt.timedelta(days=days), dt.time()) + dt.timedelta(
            milliseconds=(within * 10 + 1) // 3)
        shown = f"{start:%Y-%m-%d %H:%M:%S}.{start.microsecond // 1000:03d}"
        out.append(("DATETIME_PLUS", f"CONVERT(VARCHAR(23), CAST('{shown}' AS DATETIME) + {n}, 121)",
                    f"{added:%Y-%m-%d %H:%M:%S}.{added.microsecond // 1000:03d}"))
    return out



def _window_cases(r: random.Random) -> list[tuple[str, str, object]]:
    """WR-281: window functions, aggregates and TOP on generated rows."""
    out: list[tuple[str, str, object]] = []
    for _ in range(40):
        m, k = r.randint(1, 9), r.randint(1, 6)
        rows = ", ".join(f"({i})" for i in range(1, m + 1))
        # functions/ntile-transact-sql: "groups of two sizes that differ by one member. Larger groups come
        # before smaller groups".
        sizes = [m // k + (1 if g < m % k else 0) for g in range(k)]
        tiles = [str(g + 1) for g, size in enumerate(sizes) for _ in range(size)]
        # '|' + keeps one group's text from reading back as a number
        out.append(("NTILE", (f"(SELECT '|' + STRING_AGG(n, ',') WITHIN GROUP (ORDER BY i) FROM (SELECT i, "
                             f"NTILE({k}) OVER (ORDER BY i) AS n FROM (VALUES {rows}) AS v(i)) AS a)"),
                    "|" + ",".join(tiles)))
        # functions/lag-transact-sql: the answer has the value's type, so a decimal default is an int, toward zero.
        d = Decimal(r.randint(-999, 999)) / 10
        out.append(("LAG_DEFAULT", (f"(SELECT TOP 1 LAG(i, {m + 1}, {d}) OVER (ORDER BY i) FROM (VALUES {rows}) "
                                   "AS v(i))"), int(d)))
        # queries/top-transact-sql: "expression is converted to bigint" without PERCENT; with it, a fraction of
        # a row is rounded up.
        top = Decimal(r.randint(0, 120)) / 10
        out.append(("TOP_DECIMAL", (f"(SELECT COUNT(*) FROM (SELECT TOP ({top}) i FROM (VALUES {rows}) AS v(i) "
                                   "ORDER BY i) AS a)"), min(int(top), m)))
        share = r.randint(0, 100)
        out.append(("TOP_PERCENT", (f"(SELECT COUNT(*) FROM (SELECT TOP ({share}) PERCENT i FROM (VALUES {rows}) "
                                   "AS v(i) ORDER BY i) AS a)"), -(-m * share // 100)))
    return out

def _regex(pattern: str, flags: str) -> re.Pattern[str]:
    # functions/regexp-like-transact-sql: "m Multi-line mode: ^ and $ match begin/end line in addition to
    # begin/end text", "s Let . match \\n", c and i: "SQL Server uses the last character". Python's $ also
    # matches before a final line break, so without m it is written \Z here.
    mode = (re.M if "m" in flags else 0) | (re.S if "s" in flags else 0)
    case = [c for c in flags if c in "ci"]
    mode |= re.I if case and case[-1] == "i" else 0
    return re.compile(pattern if "m" in flags else pattern.replace("$", r"\Z"), mode)


def _regex_cases(r: random.Random, q) -> list[tuple[str, str, object]]:
    """WR-257: REGEXP_LIKE (a match anywhere, as the reference's examples use it), REGEXP_REPLACE (every
    occurrence by default) and REGEXP_COUNT and REGEXP_INSTR, whose "Return value" is int, so / 2 divides as
    integers. The subjects hold line breaks, written with CHAR(10)."""
    out: list[tuple[str, str, object]] = []
    subjects = [["a", "b"], ["ab", "ab"], ["x", "a"], ["A", "b"], ["abc"], ["b", "a", "b"]]
    for _ in range(80):
        lines, flags = r.choice(subjects), r.choice(["c", "m", "s", "ms", "sm", "i", "mi", "im", "ic", "ci", "smi"])
        p = r.choice(["^b", "a$", "^a.*b$", "a.b", "b$", "^a", "a.", "^A", "(a|b)$"])
        s, text = "\n".join(lines), " + CHAR(10) + ".join(q(x) for x in lines)
        rx = _regex(p, flags)
        out.append(("REGEXP_LIKE", f"CASE WHEN REGEXP_LIKE({text}, {q(p)}, {q(flags)}) THEN 1 ELSE 0 END",
                    int(rx.search(s) is not None)))
        out.append(("REGEXP_REPLACE", f"REGEXP_REPLACE({text}, {q(p)}, {q('X')}, 1, 0, {q(flags)})", rx.sub("X", s)))
        found = list(rx.finditer(s))
        out.append(("REGEXP_COUNT", f"REGEXP_COUNT({text}, {q(p)}, 1, {q(flags)})", len(found)))
        out.append(("REGEXP_COUNT", f"REGEXP_COUNT({text}, {q(p)}) / 2", len(list(re.finditer(_regex(p, "c"), s))) // 2))
        out.append(("REGEXP_INSTR", f"REGEXP_INSTR({text}, {q(p)}, 1, 1, 0, {q(flags)}) / 2",
                    (found[0].start() + 1 if found else 0) // 2))
    return out


# WR-270: a NULL in any argument of a date or text function. functions/datepart-transact-sql, datename-, dateadd-,
# datediff-, datediff-big-, datetrunc-, eomonth-, datefromparts-, datetimefromparts-, year-, month-, day-,
# cast-and-convert-, left-, right-, substring-, charindex-, replicate-, stuff-, translate-, replace-, upper-, len-,
# round-, string-agg-transact-sql: NULL in gives NULL out (STUFF's insert is the exception: a NULL one deletes).
# ISNULL (functions/isnull-transact-sql) gives the other argument. Each kind of NULL: untyped, CAST to a type,
# and a column holding NULL.
_NULLS = {"date": ["CAST(NULL AS DATE)", "CAST(NULL AS DATETIME2)", "CAST(NULL AS VARCHAR(20))"],
          "time": ["CAST(NULL AS DATETIME2)", "CAST(NULL AS DATETIME)"],
          "int": ["CAST(NULL AS INT)", "CAST(NULL AS BIGINT)", "CAST(NULL AS SMALLINT)"],
          "num": ["CAST(NULL AS DECIMAL(10, 2))", "CAST(NULL AS FLOAT)", "CAST(NULL AS INT)"],
          "text": ["CAST(NULL AS VARCHAR(10))", "CAST(NULL AS NVARCHAR(10))", "CAST(NULL AS CHAR(3))"],
          "dec": ["CAST(NULL AS DECIMAL(10, 2))", "CAST(NULL AS INT)"]}
_GOOD = {"date": ["'2024-01-02'", "CAST('2023-12-31' AS DATE)", "CAST('2024-02-29 13:04:05' AS DATETIME2)"],
         "time": ["'2024-01-02 03:04:05'", "CAST('2024-02-29 13:04:05' AS DATETIME2)"],
         "int": ["1", "2", "3"], "num": ["1.55", "CAST(2.5 AS DECIMAL(5, 1))", "7"], "text": ["abc", "b", "Hello"],
         "dec": ["1.55"]}
_DATE_PARTS = ["year", "quarter", "month", "dayofyear", "day", "week", "weekday", "iso_week"]
# (family, template, argument kinds, positions where a column of NULL isn't tried: a column there is refused by name)
_NULL_CALLS: list[tuple[str, str, list[str], set[int]]] = [
    ("DATEPART", "DATEPART({part}, {0})", ["date"], set()),
    ("DATEPART", "DATEPART({tpart}, {0})", ["time"], set()),
    ("DATENAME", "DATENAME({part}, {0})", ["date"], set()),
    ("DATENAME", "DATENAME({tpart}, {0})", ["time"], set()),
    ("YEAR", "YEAR({0}) + MONTH({0}) + DAY({0})", ["date"], set()),
    ("DATEADD", "DATEADD({dpart}, {0}, {1})", ["int", "date"], set()),
    ("DATEADD", "DATEADD({tpart}, {0}, {1})", ["int", "time"], set()),
    ("DATEDIFF", "DATEDIFF({part}, {0}, {1})", ["date", "date"], set()),
    ("DATEDIFF", "DATEDIFF({tpart}, {0}, {1})", ["time", "time"], set()),
    ("DATEDIFF_BIG", "DATEDIFF_BIG({part}, {0}, {1})", ["date", "date"], set()),
    ("DATETRUNC", "DATETRUNC({dpart}, {0})", ["date"], set()),
    ("DATETRUNC", "DATETRUNC({tpart}, {0})", ["time"], set()),
    ("EOMONTH", "EOMONTH({0}, {1})", ["date", "int"], set()),
    ("DATEFROMPARTS", "DATEFROMPARTS(2024, {0}, {1})", ["int", "int"], set()),
    ("DATETIMEFROMPARTS", "DATETIMEFROMPARTS({0}, 1, {1}, 3, {2}, 5, 0)", ["int", "int", "int"], set()),
    ("CONVERT", "CONVERT(VARCHAR(30), {0}, {style})", ["time"], set()),
    ("FORMAT", "FORMAT({0}, 'N2')", ["dec"], set()),  # FORMAT of a float is refused by name
    ("LEFT", "LEFT({0}, {1})", ["text", "int"], set()),
    ("RIGHT", "RIGHT({0}, {1})", ["text", "int"], set()),
    ("SUBSTRING", "SUBSTRING({0}, {1}, {2})", ["text", "int", "int"], set()),
    ("CHARINDEX", "CHARINDEX({0}, {1}, {2})", ["text", "text", "int"], set()),
    ("REPLICATE", "REPLICATE({0}, {1})", ["text", "int"], set()),
    ("STUFF", "STUFF({0}, {1}, {2}, 'x')", ["text", "int", "int"], set()),
    ("TRANSLATE", "TRANSLATE({0}, 'ab', 'xy')", ["text"], set()),
    ("TRANSLATE", "TRANSLATE('abc', {0}, 'xy')", ["text"], set()),
    ("TRANSLATE", "TRANSLATE('abc', 'ab', {0})", ["text"], set()),
    ("REPLACE", "REPLACE({0}, {1}, {2})", ["text", "text", "text"], set()),
    ("TEXT1", "UPPER({0}) + LOWER({0}) + LTRIM({0}) + RTRIM({0}) + REVERSE({0})", ["text"], set()),
    ("LEN", "LEN({0}) + DATALENGTH({0}) + ASCII({0}) + UNICODE({0})", ["text"], set()),
    ("ROUND", "ROUND({0}, {1})", ["num", "int"], {1}),
    ("ROUND", "ROUND({0}, {1}, 1)", ["num", "int"], {1}),
    ("STRING_AGG", "STRING_AGG({0}, ',')", ["text"], set()),
]


def _null_cases(r: random.Random, q) -> list[tuple[str, str, object]]:
    out: list[tuple[str, str, object]] = []
    for _ in range(300):
        family, template, kinds, no_column = r.choice(_NULL_CALLS)
        at = r.randrange(len(kinds))
        values = [q(g) if k == "text" else g for k, g in ((k, r.choice(_GOOD[k])) for k in kinds)]
        null = r.choice(_NULLS[kinds[at]] + ["NULL"] * (family != "FORMAT"))
        column = at not in no_column and r.random() < 0.4
        values[at] = "c" if column else null
        parts = {"part": r.choice(_DATE_PARTS), "dpart": r.choice(["year", "quarter", "month", "day", "week"]),
                 "tpart": r.choice(["hour", "minute", "second", "millisecond", "microsecond"]),
                 "style": r.choice(["0", "101", "103", "112", "120", "121", "126"])}
        call = template.format(*values, **parts)
        if column:  # a column of the NULL's type
            typed = null if null != "NULL" else _NULLS[kinds[at]][0]
            call = f"(SELECT {call} FROM (VALUES ({typed})) AS t(c))"
        want: object = None
        stamp = typed if column and at == 1 else values[-1]
        if template.startswith("DATEADD({tpart}") and parts["tpart"] == "microsecond" \
                and (stamp.startswith("'") or stamp.endswith("AS DATETIME)")):
            # functions/dateadd-transact-sql: a string literal is read as a datetime, and DATEADD refuses microsecond
            # and nanosecond for a datetime (Msg 9810), whatever the number is, NULL too.
            want = "error: The datepart microsecond is not supported by date function dateadd for data type datetime."
        out.append(("NULL " + family, call, want))
    for _ in range(40):
        a, b = r.choice(_NULLS["int"] + ["NULL"]), r.choice(["2", "-7"])
        out.append(("ISNULL", f"ISNULL({a}, {b})", int(b)))
        out.append(("ISNULL", f"ISNULL({b}, {a})", int(b)))
        s = r.choice(["b", "xy", ""])
        out.append(("ISNULL", f"ISNULL(CAST(NULL AS VARCHAR(10)), {q(s)})", s))
    for _ in range(60):
        # functions/datename-transact-sql: the month's and the weekday's names; every other part is its number as
        # text (its example: hour 12, dayofyear 303, quarter 4, week 44), with DATEPART's week (DATEFIRST 7).
        d = dt.datetime(2023, 12, 25, r.randint(0, 23), r.randint(0, 59), r.randint(0, 59)) + \
            dt.timedelta(days=r.randint(-500, 500))
        day = d.date()
        names = {"year": d.year, "quarter": (d.month - 1) // 3 + 1, "month": d.strftime("%B"),
                 "dayofyear": d.timetuple().tm_yday, "day": d.day,
                 "week": _boundaries("week", dt.date(d.year, 1, 1), day) + 1, "weekday": d.strftime("%A"),
                 "hour": d.hour, "minute": d.minute, "second": d.second, "iso_week": day.isocalendar()[1]}
        part = r.choice(sorted(names))
        # + '|' keeps a number's text from reading back as a number
        out.append(("DATENAME", f"DATENAME({part}, CAST('{d:%Y-%m-%d %H:%M:%S}' AS DATETIME2)) + '|'",
                    f"{names[part]}|"))
    return out


def _value(v: object) -> object:
    if isinstance(v, dt.datetime):
        return v.date()
    if isinstance(v, str) and re.fullmatch(r"\d{4}-\d\d-\d\d", v):
        return dt.date.fromisoformat(v)
    if isinstance(v, str) and re.fullmatch(r"-?\d+(\.\d+)?", v):
        return Decimal(v)
    return v


def _same(want: object, got: object) -> bool:
    if isinstance(want, Decimal) or isinstance(got, Decimal):
        return isinstance(got, (int, Decimal)) and isinstance(want, (int, Decimal)) and Decimal(got) == Decimal(want)
    return type(want) is type(got) and want == got


@pytest.fixture(scope="module")
def engine(tmp_path_factory):
    local = LocalData(tmp_path_factory.mktemp("tsql-rules") / "app" / "local-data")
    return local.engine(local.create("Rules")["id"])


@pytest.mark.parametrize("prefix", ["", "N"], ids=["varchar", "nvarchar"])
def test_local_tsql_follows_the_documented_rules(engine, prefix: str) -> None:
    unexplained, families_off = [], set()
    for family, expression, want in cases(prefix):
        try:
            got: object = _value(engine.execute(f"SELECT {expression} AS v", dialect="tsql")["rows"][0][0])
        except Exception as exc:  # noqa: BLE001 - silent-ok: an error is an outcome this test names
            got = f"error: {str(exc).splitlines()[0]}"
        if _same(want, got):
            continue
        families_off.add(family)
        if (family, prefix) not in KNOWN:
            unexplained.append(f"{family}: SELECT {expression}  T-SQL: {want!r}  here: {got!r}")
    assert not unexplained, f"{len(unexplained)} answers differ from T-SQL's rules:\n" + "\n".join(unexplained)
    stale = [k for k in KNOWN if k[1] == prefix and k[0] not in families_off]
    assert not stale, f"fixed, so delete from KNOWN: {stale}"


def test_cases_are_seeded_and_cover_every_family() -> None:
    first = cases("")
    assert first == cases("") and len(first) > 1500
    assert {f for f, _, _ in first} >= {f for f, _ in KNOWN} | {"EQ", "LT", "LIKE", "PLUS"}


@pytest.mark.parametrize("expression", [
    "CASE WHEN 1 = 0 THEN 1 ELSE '2.5' END", "IIF(1 = 0, 1, 'a')", "COALESCE(NULL, 'x', 1)",
    "(SELECT MAX(a) FROM (SELECT 1 AS a UNION ALL SELECT '2.5') AS u)",
    "(SELECT MAX(a) FROM (SELECT 'abc' AS a UNION SELECT 1) AS u)",
])
def test_text_that_isnt_a_whole_number_stops_where_it_meets_an_int(engine, expression: str) -> None:
    # data-types/data-type-precedence-transact-sql: the text is converted to int, and '2.5' or 'a' can't be:
    # "Conversion failed when converting the varchar value '2.5' to data type int." DuckDB rounded '2.5' to 3, and a
    # UNION of an int and text was a text column.
    with pytest.raises(Exception, match="Conversion failed when converting"):
        engine.execute(f"SELECT {expression} AS v", dialect="tsql")


def test_text_columns_meeting_int_columns_take_the_int_type(engine) -> None:
    engine.execute("CREATE TABLE dbo.mixed (i INT, s VARCHAR(10), b BIT, d DATE)", dialect="tsql")
    engine.execute("INSERT INTO dbo.mixed VALUES (1, '10', 1, '2024-01-01'), (2, ' 9 ', 0, '2024-01-02'), "
                   "(3, '', NULL, NULL)", dialect="tsql")

    def rows(query: str) -> list[tuple]:
        return [tuple(_value(v) for v in r) for r in engine.execute(query, dialect="tsql")["rows"]]
    # CASE and COALESCE take the int (DuckDB stopped: "Cannot mix values of type VARCHAR and INTEGER").
    assert rows("SELECT i, CASE WHEN i > 1 THEN i ELSE s END FROM dbo.mixed ORDER BY i") == [(1, 10), (2, 2), (3, 3)]
    assert rows("SELECT i, COALESCE(s, i) FROM dbo.mixed ORDER BY i") == [(1, 10), (2, 9), (3, 0)]
    # A UNION's column is an int, so it sorts as numbers (here it sorted as text: '', ' 9 ', '1', '10', ...).
    assert rows("SELECT a FROM (SELECT i AS a FROM dbo.mixed UNION ALL SELECT s FROM dbo.mixed) AS x ORDER BY a") == [
        (0,), (1,), (2,), (3,), (9,), (10,)]
    assert rows("SELECT a FROM (SELECT s AS a FROM dbo.mixed UNION SELECT i FROM dbo.mixed) AS x ORDER BY a") == [
        (0,), (1,), (2,), (3,), (9,), (10,)]
    # bit outranks text ('true' is 1), and so does date.
    assert rows("SELECT a FROM (SELECT b AS a FROM dbo.mixed UNION ALL SELECT 'true') AS x ORDER BY a") == [
        (None,), (False,), (True,), (True,)]
    assert rows("SELECT a FROM (SELECT d AS a FROM dbo.mixed WHERE i = 1 UNION ALL SELECT '2024-03-04') AS x "
                "ORDER BY a") == [(dt.date(2024, 1, 1),), (dt.date(2024, 3, 4),)]
    # ' 1' is the int 1, so EXCEPT takes it away (here the text '1' and ' 1' differed, and 1 was kept).
    assert rows("SELECT 1 AS a EXCEPT SELECT ' 1'") == []
    # An unnamed first column is converted too, under DuckDB's name for it: '5' and 10 sort as numbers.
    result = engine.execute("SELECT '5' UNION ALL SELECT 10 ORDER BY 1", dialect="tsql")
    assert [tuple(_value(v) for v in r) for r in result["rows"]] == [(5,), (10,)]
    assert rows("SELECT ' 1' EXCEPT SELECT 1") == []
    # Arithmetic on a CASE, IIF or COALESCE of text and an int (it stopped with DuckDB's binder error).
    assert rows("SELECT CASE WHEN 1 = 1 THEN '7' ELSE 2 END + 1, IIF(1 = 1, '7', 2) + 1, COALESCE('7', 2) + 1, "
                "COALESCE(s, i) + 1 FROM dbo.mixed WHERE i = 2") == [(8, 8, 8, 10)]


@pytest.mark.parametrize("frame", ["RANGE BETWEEN 1 PRECEDING AND CURRENT ROW", "RANGE 2 PRECEDING",
                                   "RANGE BETWEEN CURRENT ROW AND 1 FOLLOWING"])
def test_range_with_a_number_of_rows_is_refused(engine, frame: str) -> None:
    # queries/select-over-clause-transact-sql: "<unsigned value specification> PRECEDING ... This specification
    # isn't allowed for RANGE." DuckDB ran it as a range of values.
    with pytest.raises(ValueError, match="RANGE with a number of rows .* nothing ran.* Use ROWS BETWEEN"):
        engine.execute(f"SELECT SUM(v) OVER (ORDER BY k {frame}) AS s FROM (VALUES (1, 1), (2, 2)) AS t(k, v)",
                       dialect="tsql")


def test_windows_with_order_and_no_frame_sum_the_ties_together(engine) -> None:
    # queries/select-over-clause-transact-sql: "If ORDER BY is specified and ROWS/RANGE is not specified, then
    # RANGE UNBOUNDED PRECEDING AND CURRENT ROW is used as default for window frame"; NULLs sort first.
    rows = engine.execute("SELECT k, v, SUM(v) OVER (ORDER BY k) AS s, LAST_VALUE(v) OVER (ORDER BY k) AS l, "
                          "COUNT(*) OVER (ORDER BY k RANGE UNBOUNDED PRECEDING) AS c, SUM(v) OVER () AS t FROM "
                          "(VALUES (1, 10), (2, 20), (2, 20), (NULL, 5), (4, NULL)) AS q(k, v) ORDER BY k, v",
                          dialect="tsql")["rows"]
    assert [tuple(_value(r[i]) for i in (0, 2, 3, 4, 5)) for r in rows] == [
        (None, 5, 5, 1, 55), (1, 15, 10, 2, 55), (2, 55, 20, 4, 55), (2, 55, 20, 4, 55), (4, 55, None, 5, 55)]


def test_isnull_of_a_number_too_long_for_its_text_stops(engine) -> None:
    # functions/isnull-transact-sql: the value is converted to the first argument's type, as CAST(12345 AS
    # VARCHAR(2)) is, which doesn't cut a number short (here it gave '12'). An int is '*' (WR-716).
    assert engine.execute("SELECT ISNULL(CAST(NULL AS VARCHAR(2)), 12345) AS v", dialect="tsql")["rows"][0][0] == "*"
    with pytest.raises(Exception, match="doesn't fit in VARCHAR"):
        engine.execute("SELECT ISNULL(CAST(NULL AS VARCHAR(2)), 123.45) AS v", dialect="tsql")
    assert engine.execute("SELECT ISNULL(CAST(NULL AS VARCHAR(5)), 12345) AS v", dialect="tsql")["rows"][0][0] == "12345"


@pytest.mark.parametrize(("expression", "want"), [
    # T-SQL makes text an int before CHAR, SPACE or REPLICATE use it (data-type-conversion-database-engine).
    ("CHAR('66')", "B"), ("CHAR(' 67 ')", "C"), ("CHAR('300')", None), ("SPACE('2') + '|'", "  |"),
    ("REPLICATE('ab', '3')", "ababab"), ("REPLICATE('ab', '-1')", None),
    ("(SELECT CHAR(c) FROM (VALUES ('66')) AS t(c))", "B"),
    ("(SELECT REPLICATE('ab', c) FROM (VALUES ('2')) AS t(c))", "abab"),
    ("(SELECT SPACE(c) + '|' FROM (VALUES ('1')) AS t(c))", " |"),
    # '' and spaces alone convert to 0 (CAST('' AS INT) is 0 in T-SQL)
    ("REPLICATE('ab', '') + '|'", "|"), ("SPACE('  ') + '|'", "|"), ("ASCII(CHAR(''))", 0),
    ("(SELECT REPLICATE('ab', c) + '|' FROM (VALUES ('')) AS t(c))", "|"),
    ("CHAR(-2147483648)", None), ("REPLICATE('a', 2147483647 - 2147483647)", ""),
])
def test_text_codes_and_counts_are_made_ints_as_tsql_does(engine, expression: str, want: object) -> None:
    assert engine.execute(f"SELECT {expression} AS v", dialect="tsql")["rows"][0][0] == want


@pytest.mark.parametrize("expression", [
    "CHAR('6.5')", "(SELECT CHAR(c) FROM (VALUES ('6.5')) AS t(c))",
    "(SELECT SPACE(c) FROM (VALUES ('x')) AS t(c))", "SPACE(1e400)", "CHAR('+')",
    # past an int (CHAR, SPACE) or a bigint (REPLICATE): T-SQL's overflow error
    "CHAR('9999999999')", "CHAR(1e10)", "CHAR(-2147483649)", "SPACE(2147483648)",
    "(SELECT CHAR(c) FROM (VALUES ('9999999999')) AS t(c))", "(SELECT SPACE(c) FROM (VALUES (3000000000)) AS t(c))",
    "REPLICATE('a', 9223372036854775808)",
    # more digits than Python's int() reads (4,300) or a float holds: still the overflow error, not Python's own
    "CHAR(1" + "0" * 5000 + ")", "SPACE('1" + "0" * 5000 + "')", "REPLICATE('a', '1" + "0" * 5000 + "')",
])
def test_text_that_is_not_a_whole_number_stops_as_in_tsql(engine, expression: str) -> None:
    # T-SQL: "Conversion failed when converting the varchar value '6.5' to data type int."; a float too
    # large for an int is an overflow there.
    with pytest.raises(Exception, match=r"Conversion failed when converting the varchar value|out of range|Arithmetic overflow"):
        engine.execute(f"SELECT {expression} AS v", dialect="tsql")


@pytest.mark.parametrize("expression", ["CHAR(RAND() * 300)", "REPLICATE('a', RAND() * 6 - 3)", "SPACE(RAND() * 4)"])
def test_a_computed_code_or_count_is_read_once(expression: str) -> None:
    from fabric_desktop.localdata import tsql
    assert tsql.translate(f"SELECT {expression}")[0][-1].upper().count("RANDOM()") == 1


def test_nested_codes_and_counts_grow_the_sql_linearly() -> None:
    from fabric_desktop.localdata import tsql
    sizes = []
    for depth in range(1, 6):
        expression = "x"
        for _ in range(depth):
            expression = f"CHAR(ASCII(REPLICATE({expression}, x)))"
        sizes.append(len(tsql.translate(f"SELECT {expression} FROM (VALUES ('1')) AS t(x)")[0][-1]))
    steps = [b - a for a, b in zip(sizes, sizes[1:], strict=False)]
    assert max(steps) <= 1.2 * min(steps), sizes


def test_a_call_nested_in_a_count_is_rewritten_too(engine) -> None:
    got = engine.execute("SELECT REPLICATE(REPLICATE('ab', c), c) AS v FROM (VALUES ('2'), ('-1')) AS t(c)",
                         dialect="tsql")["rows"]
    assert [r[0] for r in got] == ["abababab", None]


def test_replicate_takes_a_bigint_count(engine) -> None:
    # REPLICATE takes "any integer type, including bigint" (functions/replicate-transact-sql): a count past an
    # int runs on VARCHAR(MAX) text, text is made a bigint, and a count past a bigint is the overflow error.
    def one(sql: str) -> object:
        return engine.execute(f"SELECT {sql} AS v", dialect="tsql")["rows"][0][0]
    assert one("REPLICATE(CAST('' AS VARCHAR(MAX)), 3000000000)") == ""
    assert one("(SELECT REPLICATE(CAST('' AS VARCHAR(MAX)), c) FROM (VALUES (3000000000)) AS t(c))") == ""
    assert one("LEN(REPLICATE(CAST('ab' AS VARCHAR(MAX)), '3'))") == 6
    assert one("LEN(REPLICATE(CAST('a' AS VARCHAR(MAX)), " + "0" * 5000 + "3))") == 3  # a number literal too
    assert one("REPLICATE('x', '')") == ""  # '' is 0, as SQL Server's CAST('' AS INT)
    assert one("LEN(REPLICATE(CAST('a' AS VARCHAR(MAX)), '" + "0" * 5000 + "3'))") == 3  # leading zeros
    with pytest.raises(Exception, match="Error converting data type varchar to bigint"):
        one("REPLICATE('a', '2.5')")
    # Text that isn't VARCHAR(MAX) is cut at 8,000 bytes in a warehouse, so a long result is refused by name.
    with pytest.raises(Exception, match="8,000 bytes"):
        one("REPLICATE('a', 3000000000)")


def test_space_of_a_negative_count_is_null(engine) -> None:
    # Checked against SQL Server: SPACE(-1) is NULL, as REPLICATE of a negative count is.
    got = engine.execute("SELECT SPACE(-1) AS a, SPACE(c) AS b FROM (VALUES (-2)) AS t(c)", dialect="tsql")["rows"]
    assert list(got[0]) == [None, None]


def test_upper_keeps_sharp_s(engine) -> None:
    # Unicode's simple case mapping (UnicodeData.txt) gives U+00DF no one-letter capital, and T-SQL's UPPER
    # keeps it: UPPER(N'straße') is N'STRAßE'. DuckDB alone gave the capital U+1E9E.
    rows = engine.execute("SELECT UPPER(N'straße') AS a, UPPER(x) AS b FROM (VALUES (N'ßaß'), (N''), (NULL), (N'Grüße'))"
                          " AS t(x)", dialect="tsql")["rows"]
    assert [tuple(r) for r in rows] == [("STRAßE", "ßAß"), ("STRAßE", ""), ("STRAßE", None), ("STRAßE", "GRÜßE")]
    one = engine.execute("SELECT UPPER(5) AS a, UPPER(N'abc') AS b, UPPER(N'ẞ') AS c", dialect="tsql")["rows"][0]
    assert list(one) == ["5", "ABC", "ẞ"]
    nested = engine.execute("SELECT UPPER(UPPER(N'ß')) AS a, UPPER(LOWER(UPPER(x))) AS b FROM (VALUES (N'ßa')) AS t(x)",
                            dialect="tsql")["rows"][0]
    assert list(nested) == ["ß", "ßA"]


def test_upper_reads_its_text_once() -> None:
    from fabric_desktop.localdata import tsql
    assert tsql.translate("SELECT UPPER(LTRIM(x)) FROM t")[0][-1].upper().count("LTRIM(") == 1


def test_a_table_level_primary_key_names_its_columns(engine) -> None:
    # sqlglot's T-SQL reader wrote PRIMARY KEY (a NULLS FIRST), which DuckDB can't read.
    engine.execute("CREATE TABLE dbo.keyed (a INT NOT NULL, b INT NOT NULL, CONSTRAINT pk_keyed PRIMARY KEY (a, b DESC))",
                   dialect="tsql")
    engine.execute("INSERT INTO dbo.keyed VALUES (1, 1), (1, 2)", dialect="tsql")
    with pytest.raises(Exception, match="(?i)duplicate key|constraint"):
        engine.execute("INSERT INTO dbo.keyed VALUES (1, 2)", dialect="tsql")
    assert engine.execute("SELECT COUNT(*) AS n FROM dbo.keyed", dialect="tsql")["rows"][0][0] == 2


@pytest.mark.parametrize(("style", "want"), [("108", "10:04:05"), ("120", "1900-01-01 10:04:05")])
def test_convert_of_a_time_with_a_style(engine, style: str, want: str) -> None:
    # DuckDB's STRFTIME takes no time alone; T-SQL puts a time on its base date, 1900-01-01.
    sql = f"SELECT CONVERT(VARCHAR(30), CAST('10:04:05' AS TIME(0)), {style}) AS v"
    assert engine.execute(sql, dialect="tsql")["rows"][0][0] == want


@pytest.mark.parametrize("call", ["LEFT('abc', {0})", "RIGHT('abc', {0})"])
@pytest.mark.parametrize("length", ["9" * 400, "9223372036854775808", "1e400"])
def test_left_and_right_past_a_bigint_are_the_overflow_error(engine, call: str, length: str) -> None:
    # LEFT and RIGHT take a bigint length; past one is T-SQL's overflow error, not Python's OverflowError.
    with pytest.raises(ValueError, match="Arithmetic overflow error converting expression to data type bigint"):
        engine.execute(f"SELECT {call.format(length)} AS v", dialect="tsql")


def test_left_with_a_long_bigint_length_keeps_the_whole_text(engine) -> None:
    assert engine.execute("SELECT LEFT('abc', 9223372036854775807) AS v", dialect="tsql")["rows"][0][0] == "abc"
    rows = engine.execute("SELECT LEFT(s, n) AS a, RIGHT(s, n) AS b FROM (VALUES ('abc', CAST(5000000000 AS BIGINT)))"
                          " AS t(s, n)", dialect="tsql")["rows"]
    assert list(rows[0]) == ["abc", "abc"]


@pytest.mark.parametrize("expression", [
    "CAST('2024-01-02 03:04:05.1234567' AS DATETIME2)", "CAST('2024-01-02 03:04:05.1234565' AS DATETIME2(6))",
    "CONVERT(DATETIME2(7), '2024-01-02 03:04:05.0000001')", "TRY_CAST('03:04:05.9999999' AS TIME)",
    "DATEPART(nanosecond, CAST('2024-01-02 03:04:05.1234567' AS DATETIME2))",
])
def test_a_seventh_digit_of_a_second_is_refused_by_name(engine, expression: str) -> None:
    # WR-258: datetime2 and time keep 100-nanosecond steps in T-SQL (data-types/datetime2-transact-sql), and
    # datetime2(6) rounds on the 7th digit; times here keep microseconds, so the digit would be lost unseen.
    with pytest.raises(ValueError, match=r"7th digit of a second.*nothing ran.*at most 6 digits"):
        engine.execute(f"SELECT {expression} AS v", dialect="tsql")


@pytest.mark.parametrize(("expression", "want"), [
    ("CAST('2024-01-02 03:04:05.1234560' AS DATETIME2(4))", "2024-01-02 03:04:05.123500"),  # a 7th 0 is fine
    ("TRY_CAST('2024-01-02 03:04:05.12345678' AS DATETIME2)", None),
    ("TRY_CONVERT(TIME, '03:04:05.123456789')", None),
    ("CAST(CAST('0001-01-02 03:04:05.126' AS DATETIME2(2)) AS VARCHAR(30))", "0001-01-02 03:04:05.13"),
    ("CONVERT(VARCHAR(30), CAST('2024-01-02 03:04:05.12' AS DATETIME2(4)), 126)", "2024-01-02T03:04:05.1200"),
    ("CONVERT(VARCHAR(30), CAST('2024-01-02 03:04:05' AS DATETIME2(4)), 126)", "2024-01-02T03:04:05"),
    ("CONVERT(VARCHAR(30), CAST('2024-01-02 03:04:05.12' AS DATETIME2))", "2024-01-02 03:04:05.1200000"),
    ("CONVERT(VARCHAR(30), CAST('2024-01-02 00:04:05' AS SMALLDATETIME))", "Jan  2 2024 12:04AM"),
    ("CONVERT(VARCHAR(30), DATETIMEFROMPARTS(2024, 1, 2, 3, 4, 5, 1), 121)", "2024-01-02 03:04:05.000"),
    ("CONVERT(VARCHAR(30), DATETIMEFROMPARTS(2024, 1, 2, 3, 4, 5, 998), 121)", "2024-01-02 03:04:05.997"),
    ("CAST(DATEADD(microsecond, 1, CAST('2024-01-02 03:04:05.123' AS DATETIME2(3))) AS VARCHAR(30))",
     "2024-01-02 03:04:05.123"),
    ("CAST(DATEADD(microsecond, 500, CAST('2024-01-02 03:04:05.123' AS DATETIME2(3))) AS VARCHAR(30))",
     "2024-01-02 03:04:05.124"),
    ("CONVERT(VARCHAR(30), DATEADD(ms, 1, DATEADD(ms, 1, DATEADD(ms, 1, CAST('2024-01-02 03:04:05' AS DATETIME)))), 121)",
     "2024-01-02 03:04:05.000"),
])
def test_times_below_a_second_as_tsql_has_them(engine, expression: str, want: object) -> None:
    # WR-258. Text with more than 7 digits of a second isn't a datetime2 or a time (data-types/datetime2-transact-sql:
    # "hh:mm:ss[.nnnnnnn]"), so TRY_ gives NULL; datetimefromparts-transact-sql and dateadd-transact-sql give a
    # datetime, rounded to .000, .003 or .007; DATEADD of a datetime2(3) is a datetime2(3).
    got = engine.execute(f"SELECT {expression} AS v", dialect="tsql")["rows"][0][0]
    assert (str(got) if got is not None else None) == want


@pytest.mark.parametrize(("expression", "says"), [
    ("CAST('2024-01-02 03:04:05.12345678' AS DATETIME2)", "Conversion failed when converting date and/or time"),
    ("DATEADD(microsecond, 1, CAST('2024-01-02' AS DATETIME))",
     "The datepart microsecond is not supported by date function dateadd for data type datetime"),
])
def test_tsqls_own_errors_for_times_below_a_second(engine, expression: str, says: str) -> None:
    with pytest.raises(Exception, match=says):
        engine.execute(f"SELECT {expression} AS v", dialect="tsql")


def test_nested_rounding_of_times_grows_the_sql_linearly() -> None:
    from fabric_desktop.localdata import tsql
    for inner in ("CAST(x AS DATETIME)", "CAST(x AS DATETIME2(2))"):
        sizes = []
        for depth in range(1, 6):
            expression = inner
            for _ in range(depth):
                expression = f"DATEADD(ms, 1, {expression})"
            sizes.append(len(tsql.translate(f"SELECT CAST({expression} AS VARCHAR(30)) FROM (VALUES ('2024-01-02'))"
                                            " AS t(x)")[0][-1]))
        steps = [b - a for a, b in zip(sizes, sizes[1:], strict=False)]
        assert max(steps) <= 1.2 * min(steps), (inner, sizes)
