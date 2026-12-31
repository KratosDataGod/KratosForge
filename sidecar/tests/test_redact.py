"""Redaction (FD-131): the shared cases the UI is tested against too, and where it's applied."""

import json
import logging
from pathlib import Path

import pytest

from fabric_desktop import logs, redact, server
from tests.cpu_time import gc_paused

CASES = [c | {"in": "".join(c["in"]) if isinstance(c["in"], list) else c["in"]}
         for c in json.loads((Path(__file__).resolve().parents[2] / "app" / "tests" / "redact-cases.json").read_text())["cases"]]
JWT = "eyJhbGciOiJSUzI1NiJ9.eyJzdWIiOiJ4In0.c2lnbmF0dXJl"


@pytest.mark.parametrize("case", CASES, ids=lambda c: c["in"][:40])
def test_shared_cases(case):
    fn = redact.secrets if case["level"] == "secrets" else redact.for_support
    assert fn(case["in"]) == case["out"]


def test_errors_sent_to_the_ui_carry_no_tokens():
    class Service:
        def list_workspaces(self):
            raise RuntimeError(f"GET failed, headers Authorization: Bearer {JWT}")
    reply = server.handle(Service(), json.dumps({"id": 1, "method": "list_workspaces"}))
    assert JWT not in reply["error"] and "[removed]" in reply["error"]
    assert reply["error"].startswith("RuntimeError: GET failed")


def test_agent_log_lines_carry_no_tokens():
    fmt = logs.JsonFormatter("w1")
    record = logging.LogRecord("x", logging.ERROR, __file__, 1, "token %s", (JWT,), None)
    record.fields = {"url": "https://a/b?sig=SECRET"}
    try:
        raise ValueError(f"client_secret=abc {JWT}")
    except ValueError:
        import sys
        record.exc_info = sys.exc_info()
    line = fmt.format(record)
    assert JWT not in line and "SECRET" not in line and "client_secret=abc" not in line
    assert json.loads(line)["message"] == "token [removed]"


def _log_line(message, **extra):
    record = logging.LogRecord("x", logging.INFO, __file__, 1, "%s", (message,), None)
    record.fields = extra
    return logs.JsonFormatter("w1").format(record)


@pytest.mark.parametrize("case", CASES, ids=lambda c: c["in"][:40])
def test_shared_cases_in_agent_log_lines_stay_valid_json(case):
    # Redacted value by value before JSON escapes quotes, so "password": "x" still matches.
    expected = redact.secrets(case["in"])
    if case["level"] == "secrets":
        assert expected == case["out"]
    line = json.loads(_log_line(case["in"], detail=case["in"], nested={"items": [case["in"]]}))
    assert line["message"] == line["detail"] == line["nested"]["items"][0] == expected


@pytest.mark.parametrize("message, secret", [
    ('conn "password": "hunter2"', "hunter2"),
    ('client_secret=s3cr3tvalue"', "s3cr3tvalue"),
])
def test_agent_log_lines_with_quotes_leak_nothing(message, secret):
    raw = _log_line(message, detail=message)
    assert secret not in raw
    line = json.loads(raw)
    assert line["message"] == line["detail"] == redact.secrets(message)


def test_agent_log_fields_named_like_secrets_are_blanked():
    raw = _log_line("connecting", password="plain words", job_id="j1", attempt=2,
                    conn={"Connection_String": "Server=x;Pwd2=y", "API-Key": "fake-api-key-1", "secrets_ignored": 3})
    line = json.loads(raw)
    # A value no runner's hostname or path can hold: the line also carries the host's name.
    assert "plain words" not in raw and "Server=x" not in raw and "fake-api-key-1" not in raw
    assert line["password"] == line["conn"]["Connection_String"] == line["conn"]["API-Key"] == "[removed]"
    assert line["job_id"] == "j1" and line["attempt"] == 2 and line["conn"]["secrets_ignored"] == 3


def test_support_bundle_holds_versions_and_logs_with_personal_details_taken_out(tmp_path, monkeypatch):
    import zipfile

    from fabric_desktop import cli
    data = tmp_path / "la" / "FabricDesktop"
    data.mkdir(parents=True)
    (data / "sidecar.log").write_text(
        "\n".join(f"line {i}" for i in range(3000)) +
        f"\nTraceback in C:\\Users\\ann.lee\\x.py for ann@contoso.com Bearer {JWT} workspace "
        "11111111-2222-3333-4444-555555555555\n")
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "la"))
    monkeypatch.setenv("ProgramData", str(tmp_path / "pd"))
    cli.main(["support-bundle", "--out", str(tmp_path / "out")])
    [bundle] = list((tmp_path / "out").glob("fabric-desktop-support-*.zip"))
    with zipfile.ZipFile(bundle) as z:
        names = set(z.namelist())
        log = z.read("sidecar.log").decode()
        about = json.loads(z.read("about.json"))
        contents = z.read("CONTENTS.txt").decode()
    assert names == {"about.json", "sidecar.log", "CONTENTS.txt"}
    assert "line 999" not in log and "line 2999" in log  # only the last lines
    for leaked in ("ann.lee", "ann@contoso.com", JWT, "11111111-2222"):
        assert leaked not in log
    assert about["settings"]["client_id"]["value"] == "Microsoft's Fabric sign-in"
    assert about["settings"]["channel"] == {"value": "stable", "source": "default"}
    assert "agent.log" not in contents


def test_describe_is_log_safe():
    assert redact.describe(ValueError(f"refused Bearer {JWT}")) == "ValueError: refused Bearer [removed]"
    assert redact.describe(KeyError()) == "KeyError"


def test_describe_and_one_line_keep_text_from_a_file_or_reply_to_one_short_line():
    forged = "bad name\nERROR: forged line\r\x1b[31m\tend"
    assert redact.describe(ValueError(forged)) == "ValueError: bad name ERROR: forged line [31m end"
    assert redact.one_line(f"Bearer {JWT}\nnext") == "Bearer [removed] next"
    long = redact.describe(RuntimeError("x" * 5000))
    assert len(long) == len("RuntimeError: ") + redact.DESCRIBE_MAX and long.endswith("…")
    assert redact.one_line("y" * 400) == "y" * 299 + "…"
    assert redact.one_line({"code": "Bad"}) == "{'code': 'Bad'}"
    hidden = redact.one_line("Authorization: Bearer\x00abcdefghijklmnop")
    assert "abcdefghijklmnop" not in hidden and "[removed]" in hidden, hidden


G1, G2, G3 = ("11111111-2222-3333-4444-555555555555", "72f988bf-86f1-41af-91ab-2d7cd011db47",
              "aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee")


@pytest.mark.parametrize("url", [
    f"https://contoso.webhook.office.com/webhookb2/{G1}@{G2}/IncomingWebhook/0123456789abcdef/{G3}",
    f"https://contoso.webhook.office.com/webhookb2/{G1}@{G2}/IncomingWebhook/0123456789abcdef/{G3}/V2xyzTOKEN",
    f"https://outlook.office.com/webhook/{G1}@{G2}/IncomingWebhook/0123456789abcdef/{G3}",
    f"https://Outlook.Office365.com/webhook/{G1}@{G2}/IncomingWebhook/0123456789abcdef/{G3}",
])
def test_office_365_connector_webhooks_are_removed(url):
    # QA-016: the address is the credential, so none of its path may survive.
    assert redact.secrets(f"POST {url} failed: 400") == "POST [removed] failed: 400"
    body = json.dumps({"channel": "alerts", "url": url, "status": 400})
    assert redact.secrets(body) == json.dumps({"channel": "alerts", "url": "[removed]", "status": 400})
    assert "IncomingWebhook" not in redact.for_support(f"Teams said no ({url}).")


@pytest.mark.parametrize("text", [
    "open https://outlook.office.com/mail/inbox or https://www.office.com/launch/word",
    "docs at https://learn.microsoft.com/office/webhooks and https://portal.office.com/",
])
def test_office_urls_without_a_webhook_path_are_kept(text):
    assert redact.secrets(text) == text


def test_a_failed_webhook_post_does_not_leak_the_path():
    # QA-016: requests names the host and the path apart, so the full-URL pattern never sees the URL.
    import requests
    path = ("/webhookb2/11111111-2222-3333-4444-555555555555@66666666-7777-8888-9999-000000000000/IncomingWebhook/"
            "abcdef0123456789abcdef0123456789/11111111-2222-3333-4444-555555555555/V2SECRETSECRET0123456789")
    with pytest.raises(requests.RequestException) as caught:
        requests.post("https://127.0.0.1:9" + path, json={}, timeout=2)  # refused: the same message shape as DNS or network failures
    text = redact.describe(caught.value)
    assert "SECRETSECRET" not in text and "IncomingWebhook" not in text
    assert "127.0.0.1" in text  # the rest of the message still says what failed


def test_the_outbox_stores_a_failed_legacy_webhook_post_without_its_secret():
    # notify.failure is what the Teams outbox saves in its error column after a retry fails.
    import requests
    from fabric_desktop.workloads import notify
    path = ("/webhook/11111111-2222-3333-4444-555555555555@66666666-7777-8888-9999-000000000000/IncomingWebhook/"
            "abcdef0123456789abcdef0123456789/11111111-2222-3333-4444-555555555555")
    with pytest.raises(requests.RequestException) as caught:
        requests.post("https://127.0.0.1:9" + path, json={}, timeout=2)
    stored = notify.failure(caught.value)
    assert "abcdef0123456789" not in stored and "IncomingWebhook" not in stored


def test_walk_blanks_secret_fields_and_removes_secrets_in_every_string():
    from fabric_desktop import logs
    from fabric_desktop.integrations import core
    token = "eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiIxIn0.c2lnbmF0dXJlc2lnbmF0dXJl"

    class Thing:
        def __str__(self):
            return f"Bearer {token}"

    value = {"password": "hunter2", "token_count": 3, "nested": [("x", f"Authorization: Bearer {token}")],
             "ok": True, "none": None, "obj": Thing()}
    walked = redact.walk(value)
    assert walked["password"] == redact.REMOVED and walked["token_count"] == 3
    assert walked["ok"] is True and walked["none"] is None and isinstance(walked["obj"], Thing)
    assert walked["nested"][0][0] == "x" and token not in walked["nested"][0][1]
    as_text = redact.walk(value, stringify=True)
    assert isinstance(as_text["obj"], str) and token not in as_text["obj"]
    # The log formatter prints objects; integration results do too, since that is what the
    # transports would write (core.redact_result also blanks lists and objects under a secret field).
    assert logs._redacted(value) == as_text
    result = core.redact_result(value)
    assert result["password"] == redact.REMOVED and result["token_count"] == 3 and result["ok"] is True
    assert isinstance(result["obj"], str) and token not in result["obj"] and token not in str(result)


def test_a_folded_cookie_line_keeps_the_next_lines_text():
    # one_line removes secrets, folds the lines, then removes them again: the second pass must not
    # take the next line's error as the cookie's value.
    assert redact.one_line("Cookie: sess=abc123\nThe request was refused.") == "Cookie: [removed] The request was refused."


def test_without_webhook_hides_a_webhook_urls_path_and_query_wherever_it_appears():
    from fabric_desktop import agent, schedule_service
    url = "https://contoso.webhook.office.com/webhookb2/abc-123@def/IncomingWebhook/s3cr3tpath/x?sig=q"
    error = f"HTTPSConnectionPool(host='contoso.webhook.office.com'): /webhookb2/abc-123@def/IncomingWebhook/s3cr3tpath/x?sig=q; {url}"
    out = redact.without_webhook(error, url)
    assert "s3cr3tpath" not in out and "sig=q" not in out and "[webhook]" in out
    assert redact.without_webhook("text", None) == "text" and redact.without_webhook("text", "") == "text"
    # The agent and the schedule alerts use this one function.
    assert agent._without_webhook is schedule_service._without_webhook is redact.without_webhook


def test_without_webhook_hides_the_urls_percent_encoded_forms_too():
    url = "https://contoso.webhook.office.com/webhookb2/abc-123@def/IncomingWebhook/s3cr3t path/x?sig=q"
    for written in ("/webhookb2/abc-123%40def/IncomingWebhook/s3cr3t%20path/x",
                    "/webhookb2/abc-123@def/IncomingWebhook/s3cr3t%20path/x?sig=q",
                    "/WEBHOOKB2/abc-123%40DEF/IncomingWebhook/S3CR3T%20PATH/x"):
        out = redact.without_webhook(f"Max retries exceeded with url: {written}", url)
        assert "s3cr3t" not in out.lower() and "[webhook]" in out, written


@pytest.mark.parametrize("text", [
    "C:\\Users\\O'Brien\\proj", "C:\\Users\\ann'2\\proj", "/home/o'brien/proj", "/Users/o'brien/proj",
    "/home/ann'2/proj", "C:\\Users\\Jo O'Neil\\OneDrive - O'Hare 2'Co\\x",
    "read_csv('C:\\Users\\o''brien\\x.csv')", "read_csv('/home/o''brien/x.csv')",
])
def test_a_user_name_with_an_apostrophe_is_taken_out_whole(text):
    out = redact.for_support(text)
    for part in ("Brien", "brien", "'2", "Neil", "Hare", "2'Co"):
        assert part not in out, (text, out)


def test_an_apostrophe_closing_a_quoted_path_still_closes_it():
    out = redact.for_support("opened 'C:\\Users\\ann' and '/home/bob', then stopped")
    assert out.endswith("', then stopped") and "ann" not in out and "bob" not in out


@pytest.mark.parametrize("unit", ["a.", "a-", "-a", "a", "a_", "a:", "x@", "aB"])
def test_long_text_is_redacted_in_linear_time(unit):
    # Each rule used to restart from every word of a long dotted or dashed run, so 40,000
    # characters took tens of seconds; read once, they take a fraction of one.
    import time

    text = unit * 20000
    with gc_paused():
        started = time.thread_time()
        redact.for_support(text)
        redact.one_line(text)
        assert time.thread_time() - started < 3


def test_rules_that_start_later_still_find_what_they_did():
    # An address right after another, a name made of words and the user info of an unusual scheme.
    assert redact.for_support("ann@contoso.com+bob@contoso.com") == "[email][email]"
    assert redact.secrets("x-y_access_token=abc x__token=def") == "x-y_access_token=[removed] x__token=[removed]"
    assert redact.secrets("git+ssh://me:" + "pw@host x-ref://tok@host") == "git+ssh://[removed]@host x-ref://[removed]@host"
    assert redact.secrets("abfss://ws@onelake.dfs.fabric.microsoft.com/x") == "abfss://ws@onelake.dfs.fabric.microsoft.com/x"
    assert redact.secrets("x.abfss://ws@onelake.dfs.fabric.microsoft.com/x") == "x.abfss://[removed]@onelake.dfs.fabric.microsoft.com/x"
    assert redact.for_support("a.b-contoso.onmicrosoft.com and a-b.sharepoint.com") == (
        "[tenant].onmicrosoft.com and [tenant].sharepoint.com")


def test_walk_keeps_the_shape_order_and_types_of_nested_values():
    obj = object()
    value = {"b": ({"secret": "s", "n": [1, (2, {"password": 3})]}, ["x"]), "a": [], "t": (), "o": obj}
    assert redact.walk(value) == {"b": [{"secret": redact.REMOVED, "n": [1, [2, {"password": 3}]]}, ["x"]],
                                  "a": [], "t": [], "o": obj}
    assert list(redact.walk(value)) == ["b", "a", "t", "o"]
    assert redact.walk(value, stringify=True)["o"] == str(obj)
    assert redact.walk("plain") == "plain" and redact.walk((1, "x")) == [1, "x"]


def test_walk_reads_values_nested_thousands_deep():
    """A result nested past Python's recursion limit (a remote service's reply, an integration result)
    is walked rather than raising RecursionError."""
    token = "eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiIxIn0.c2lnbmF0dXJlc2lnbmF0dXJl"
    value: object = {"note": f"Bearer {token}", "api_key": "k"}
    for i in range(5000):
        value = [value] if i % 2 else {"a": (value,)}
    out = redact.walk(value)
    for i in reversed(range(5000)):
        out = out[0] if i % 2 else out["a"][0]
    assert out["api_key"] == redact.REMOVED and token not in out["note"]
    loop: list = []
    loop.append(loop)
    with pytest.raises(ValueError, match="contains itself"):
        redact.walk(loop)


def test_the_same_value_twice_side_by_side_is_copied_not_taken_for_one_that_contains_itself():
    """Replies reuse one dict or list in several places; only a value inside itself is refused."""
    from fabric_desktop.redact import rebuild
    shared = {"k": [1]}
    value = {"a": shared, "b": shared, "c": [shared, shared], "d": 2}
    out = rebuild(value, lambda v: v)
    assert out == value and list(out) == ["a", "b", "c", "d"] and out["a"] is not shared
