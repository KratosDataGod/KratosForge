"""Secrets stay masked on each path a notebook's text takes to the app, in both kernels: watches after
a cell ends mask them as the Variables pane does; every escaped form a repr chain gives a value (its
ascii(), unicode_escape, a repr of its repr) is masked as the value itself is; and a message Python
cuts short (``int()``'s ``%.200R``) has the start of a secret at its end masked, as a preview's cut has.

Values are built from words, so no secret scanner takes the test for a leak."""

from __future__ import annotations

import time
from typing import Any, Iterable

import pytest

from fabric_desktop import http_session, secret_redaction
from fabric_desktop.kernel_proc import ProcessKernel
from fabric_desktop.notebook import Kernel
from tests.cpu_time import gc_paused

PLAIN = "-".join(["fern", "lantern", "meadow", "harbor"])
ACCENTED = "-".join(["gorse", "café", "willow", "harbor"])


def fake_vault(values: list[str]) -> str:
    """getSecret answers from ``values`` (by secret name) in the kernel's own process; each is read
    into s0, s1, ... with getSecret and into d0, d1, ... with dbutils.secrets.get."""
    names = {f"name{i}": v for i, v in enumerate(values)}
    return ("import fabric_desktop.http_session as _h\n"
            f"_vals = {names!r}\n"
            "class _Resp:\n"
            "    status_code = 200\n"
            "    def __init__(self, v): self.v = v\n"
            "    def json(self): return {'value': self.v}\n"
            "class _Session:\n"
            "    def get(self, url, *a, **k): return _Resp(_vals[url.rsplit('/', 1)[-1].split('?')[0]])\n"
            "_h.session = lambda: _Session()\n"
            + "".join(f"s{i} = notebookutils.credentials.getSecret('kv', 'name{i}')\n" for i in range(len(values)))
            + "".join(f"d{i} = dbutils.secrets.get('kv', 'name{i}')\n" for i in range(len(values)))
            + "del _h, _Resp, _Session, _vals\n")


@pytest.fixture(params=["engine", "process"])
def kernel(request):
    original = http_session.session  # the engine kernel's fake vault replaces it in this process
    k = Kernel(token=lambda audience: "tok") if request.param == "engine" else ProcessKernel(token=lambda audience: "tok")
    yield k
    http_session.session = original
    secret_redaction.forget_all()
    if request.param == "process":
        k.close()


def run(k: Any, code: str, status: str = "ok") -> dict[str, Any]:
    result = k.run(code)
    assert result["status"] == status, result
    return result


def wait(k: Any, timeout: float = 30) -> dict[str, Any]:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        snap = k.poll(-1, 0.3)
        if snap.get("paused") or snap["status"] != "running":
            return snap
    raise AssertionError("the cell neither paused nor finished")


def strings(value: Any) -> Iterable[str]:
    if isinstance(value, str):
        yield value
    elif isinstance(value, dict):
        for k, v in value.items():
            yield from strings(k)
            yield from strings(v)
    elif isinstance(value, (list, tuple)):
        for v in value:
            yield from strings(v)
    elif value is not None:
        yield str(value)


def escaped(secret: str) -> set[str]:
    """The forms a secret takes in printed text, worked out here independently of secret_redaction."""
    data = secret.encode()
    base = {secret, repr(secret)[1:-1], ascii(secret)[1:-1], secret.encode("unicode_escape").decode(),
            repr(data)[2:-1]}
    return base | {repr(f)[1:-1] for f in base}


def masked(what: Any, *secrets: str) -> None:
    """No form of a secret, nor a start of one MIN_CHARS or more characters long, in ``what``. The
    message says how much showed, never the text."""
    texts = list(strings(what))
    for secret in secrets:
        for form in escaped(secret):
            for k in range(secret_redaction.MIN_CHARS, len(form) + 1):
                found = [t for t in texts if form[:k] in t]
                assert not found, f"{k} characters of a form of the secret in {len(found)} text(s)"


# ---------- watches after a cell ends ----------

WATCHED = ("class Holder:\n"
           "    def __init__(self, v): self.v = v\n"
           "    def __repr__(self): return f'Holder({self.v})'\n"
           "items = [s0, 1]\n"
           "msg = 'Bearer ' + s0\n"
           "nested = {'a': [{'b': ('x', s0)}]}\n"
           "holder = Holder(s0)\n"
           "from_dbutils = [d0]\n")

WATCHES = ["s0", "items", "msg", "int(msg)", "nested", "holder", "{}[s0]", "from_dbutils", "str(items)", "1 + 1"]


def test_watches_after_a_cell_mask_secrets_as_the_variables_pane_does(kernel):
    run(kernel, fake_vault([PLAIN]))
    run(kernel, WATCHED)
    kernel.start("x = 1", watches=WATCHES)
    snap = wait(kernel)
    assert snap["status"] == "ok", snap
    watches = {w["expr"]: w for w in snap["watches"]}
    masked(watches, PLAIN)
    for expr in ("s0", "items", "msg", "nested", "holder", "from_dbutils", "str(items)"):
        assert watches[expr]["value"] == "hidden", expr
    assert watches["int(msg)"]["error"].startswith("ValueError") and "[REDACTED]" in watches["{}[s0]"]["error"]
    assert watches["1 + 1"]["value"] == "2"


# ---------- escaped forms of a non-ASCII secret ----------

def test_the_escaped_forms_of_a_secret_are_all_masked():
    forms = secret_redaction._forms(ACCENTED)
    data = ACCENTED.encode()
    for form in (ascii(ACCENTED)[1:-1], ACCENTED.encode("unicode_escape").decode(),
                 ACCENTED.encode("ascii", "backslashreplace").decode(), repr(repr(ACCENTED))[2:-2],
                 repr(repr(data))[3:-2], repr(ascii(ACCENTED))[2:-2]):
        assert form in forms
    assert len(forms) <= 12
    assert secret_redaction._forms(PLAIN) == {PLAIN}
    text = f"{ascii([data])} {repr(repr(data))} {ascii(ACCENTED)}"
    assert secret_redaction.redact_values(text, [ACCENTED]).count("[REDACTED]") == 3


ESCAPED_ROWS = ("t = str([s0.encode()])\n"
                "r = repr(d0.encode())\n"
                "w = 'got ' + str(d0.encode())\n"
                "a = ascii(s0)\n")


def test_variables_mask_every_escaped_form_of_a_secret(kernel):
    run(kernel, fake_vault([ACCENTED]))
    run(kernel, ESCAPED_ROWS)
    rows = {r["name"]: r for r in kernel.variables()}
    masked(rows, ACCENTED)
    for name in ("t", "r", "w", "a"):
        assert rows[name]["value"] == "hidden", name


def test_printed_output_and_errors_mask_every_escaped_form_of_a_secret(kernel):
    run(kernel, fake_vault([ACCENTED]))
    result = run(kernel, "print(str(d0.encode()))\nprint(repr(str(d0.encode())))\nprint(ascii(d0))\n"
                         "print(d0.encode('unicode_escape'))\nraise ValueError(repr(d0.encode()))", status="error")
    masked(result, ACCENTED)
    error = next(o for o in result["outputs"] if o["type"] == "error")
    assert "[REDACTED]" in error["evalue"]


def test_evaluate_masks_every_escaped_form_of_a_secret(kernel):
    run(kernel, fake_vault([ACCENTED]))
    kernel.start("v = s0\nu = d0\ndone = 1", breakpoints=[3])
    assert wait(kernel)["paused"]["line"] == 3
    for expr in ("repr(v)", "str(v)", "ascii(v)", "repr(v.encode())", "{}[repr(v)]",
                 "{}[repr(v.encode())]", "{}[ascii(u)]", "[u.encode()]"):
        masked(kernel.debug("eval", expr), ACCENTED)
    kernel.debug("continue")
    masked(wait(kernel), ACCENTED)


# ---------- messages cut short ----------

def test_a_message_cut_inside_a_secret_has_its_start_masked():
    cut = "invalid literal for int() with base 10: 'xx" + PLAIN[:9]
    assert secret_redaction.mask_tail(cut, [PLAIN]) == "invalid literal for int() with base 10: 'xx[REDACTED]"
    assert secret_redaction.mask_tail(cut + "...", [PLAIN]).endswith("'xx[REDACTED]...")
    assert secret_redaction.mask_tail(cut + "\nnext line\n", [PLAIN]) == \
        "invalid literal for int() with base 10: 'xx[REDACTED]\nnext line\n"
    assert secret_redaction.mask_tail("ends in " + PLAIN[:3], [PLAIN]) == "ends in " + PLAIN[:3]  # under MIN_CHARS
    assert secret_redaction.mask_tail("nothing here", [PLAIN]) == "nothing here"
    assert secret_redaction.mask_tail("", [PLAIN]) == ""
    accented = repr(ACCENTED.encode())[2:-1]
    assert secret_redaction.mask_tail("b'" + accented[:12], [ACCENTED]) == "b'[REDACTED]"


def test_mask_tail_reads_the_remembered_values_without_any_given():
    secret_redaction.forget_all()
    assert secret_redaction.mask_tail("x " + PLAIN[:6]) == "x " + PLAIN[:6]
    secret_redaction.remember(PLAIN)
    try:
        assert secret_redaction.mask_tail("x " + PLAIN[:6]) == "x [REDACTED]"
    finally:
        secret_redaction.forget_all()


def test_mask_tail_stays_quick_on_a_long_traceback():
    text = "".join(f'  File "cell", line {i}, in step_{i}\n    value = compute({i})\n' for i in range(20_000))
    with gc_paused():
        started = time.thread_time()
        assert secret_redaction.mask_tail(text, [PLAIN, ACCENTED]) == text
        assert time.thread_time() - started < 2


def test_mask_tail_stays_quick_with_a_secret_of_one_repeated_character():
    value = "a" * 16_000
    text = "".join("line " + value[:8_000] + "\n" for _ in range(200))
    with gc_paused():
        started = time.thread_time()
        assert secret_redaction.mask_tail(text, [value]) == "line [REDACTED]\n" * 200
        assert time.thread_time() - started < 2


CUT = "v = 'x' * 190 + s0\nw = 'x' * 190 + d0\ndone = 1"


def test_evaluate_masks_a_secret_at_the_end_of_a_cut_message(kernel):
    run(kernel, fake_vault([PLAIN]))
    kernel.start(CUT, breakpoints=[3])
    assert wait(kernel)["paused"]["line"] == 3
    for expr in ("int(v)", "int(w)", "float(v)", "int(v.encode())"):
        result = kernel.debug("eval", expr)
        masked(result, PLAIN)
        assert "error" in result, result
    kernel.debug("continue")
    masked(wait(kernel), PLAIN)


def test_a_cells_error_masks_a_secret_at_the_end_of_a_cut_message(kernel):
    run(kernel, fake_vault([PLAIN]))
    for code in ("w = 'x' * 190 + d0\nint(w)", "w = 'x' * 190 + d0\nint(w.encode())"):
        result = run(kernel, code, status="error")
        masked(result, PLAIN)
        error = next(o for o in result["outputs"] if o["type"] == "error")
        assert error["evalue"].endswith("[REDACTED]"), "the evalue ends in the mask"
        assert "[REDACTED]" in error["traceback"]


def test_watches_after_a_cell_mask_a_secret_at_the_end_of_a_cut_message(kernel):
    run(kernel, fake_vault([PLAIN]))
    run(kernel, "v = 'x' * 190 + s0\n")
    kernel.start("x = 1", watches=["int(v)"])
    snap = wait(kernel)
    masked(snap["watches"], PLAIN)
    assert snap["watches"][0]["error"].endswith("[REDACTED]")


# ---------- getSecret's values in printed output; the pane's credential patterns ----------

def test_a_value_getsecret_read_is_masked_in_printed_output_and_errors(kernel):
    # getSecret only: a value dbutils.secrets.get read is masked on its own already.
    run(kernel, fake_vault([PLAIN]).replace("d0 = dbutils.secrets.get('kv', 'name0')\n", ""))
    result = run(kernel, "print(s0)\nprint([s0])\nraise ValueError('got ' + s0)", status="error")
    masked(result, PLAIN)
    printed = "".join(o.get("text", "") for o in result["outputs"] if o["type"] in ("text", "stream"))
    assert printed.count("[REDACTED]") == 2
    error = next(o for o in result["outputs"] if o["type"] == "error")
    assert "[REDACTED]" in error["evalue"]


CONNECTION = "Server=db;Password=" + PLAIN + ";"


def test_the_variables_pane_and_watches_mask_credential_shaped_text(kernel):
    run(kernel, f"conn = {CONNECTION!r}\nrows = [conn]\n")
    rows = {r["name"]: r for r in kernel.variables()}
    assert "[removed]" in rows["conn"]["value"] and "[removed]" in rows["rows"]["value"]
    detail = kernel.variable_detail("rows")
    kernel.start("x = 1", watches=["conn", "rows"])
    snap = wait(kernel)
    masked([rows, detail, snap["watches"]], PLAIN)
    assert all("[removed]" in w["value"] for w in snap["watches"])
