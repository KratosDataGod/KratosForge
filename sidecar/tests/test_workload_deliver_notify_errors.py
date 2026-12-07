"""Delivery (workloads/deliver.py), platform notices (workloads/platform_notify.py), failure hints
(workloads/classify.py) and SLA clocks (workloads/sla.py) on input the other tests don't send: fields
left out or of the wrong type, times that can't be read, have no zone or sit at the ends of the
calendar, empty collections, odd numbers, and errors raised by the mail library, the flow's HTTP
session, the credential store or the poster. Settings, run logs and governance events are written by
other tools and other machines, so these pin down what each function does with them. Nothing here
sends: every transport is a fake."""

import datetime as dt
import smtplib
import socket
import ssl
import time

import pytest

from fabric_desktop.workloads import deliver, sla
from fabric_desktop.workloads.classify import classify
from fabric_desktop.workloads.notify import Outbox, Quiet, outcome_unknown
from fabric_desktop.workloads.platform_notify import (
    Ledger,
    PlatformRoute,
    PlatformRouting,
    message,
    send,
    validate,
)

UTC = dt.timezone.utc
NOW = dt.datetime(2026, 11, 18, 13, tzinfo=UTC)
HOOK = "https://contoso.webhook.office.com/hook"
MAIL = deliver.MailServer(
    "smtp.contoso.com", 587, "starttls", "kf@contoso.com", "svc-kf"
)


@pytest.fixture
def away_from_utc():
    """Run in a zone that isn't UTC, so reading a time with no zone as local time would show.

    Windows has no time.tzset, so there the test runs in the machine's own zone instead.
    """
    if not hasattr(time, "tzset"):
        yield
        return
    with pytest.MonkeyPatch.context() as mp:
        mp.setenv("TZ", "Asia/Kolkata")
        time.tzset()
        yield
    time.tzset()  # back to the process's own TZ, set or not


# ---- classify


@pytest.mark.parametrize("message_", [None, "   \n\t"], ids=["none", "blank"])
def test_no_error_text_is_unrecognized(message_):
    out = classify(message_)
    assert out["category"] == "unrecognized" and out["retry_helps"] is None


@pytest.mark.parametrize(
    "text, category",
    [
        ("HTTP 403 then the request TIMED OUT", "access"),
        ("429 Too Many Requests: KeyError in retry", "throttled"),
        ("first line\x00\nsecond line: LeaseBusy", "busy"),
    ],
    ids=["first rule wins in any case", "throttled before schema", "on a later line"],
)
def test_the_first_matching_rule_wins_whatever_the_case_or_line(text, category):
    assert classify(text)["category"] == category


@pytest.mark.parametrize("status", [408])
def test_every_transient_status_but_429_is_a_network_failure(status):
    out = classify(f"the service answered {status}")
    assert out["category"] == "network" and out["retry_helps"] is True


@pytest.mark.parametrize("text", ["code 14035"])
def test_a_status_inside_a_longer_number_isnt_a_status(text):
    assert classify(text)["category"] == "unrecognized"


# ---- sla.targets


@pytest.mark.parametrize("policy", [None, []], ids=["none", "empty list"])
def test_no_policy_is_the_defaults_with_nothing_to_report(policy):
    assert sla.targets(policy) == (sla.DEFAULT_TARGETS, [])


@pytest.mark.parametrize("policy", ["P1=15", True], ids=["text", "true"])
def test_a_policy_that_isnt_an_object_is_reported_and_the_defaults_apply(policy):
    assert sla.targets(policy) == (
        sla.DEFAULT_TARGETS,
        ["incident_sla isn't an object; the default SLAs apply."],
    )


@pytest.mark.parametrize("key", ["p1", 1], ids=["lower case", "a number"])
def test_a_priority_that_isnt_p1_to_p4_is_ignored_by_name(key):
    table, problems = sla.targets({key: {"acknowledge_minutes": 5}})
    assert table == sla.DEFAULT_TARGETS
    assert problems == [f"incident_sla.{key}: priorities are P1, P2, P3, P4; ignored."]


def test_a_priority_set_to_null_is_ignored_as_not_an_object():
    table, problems = sla.targets({"P2": None})
    assert table == sla.DEFAULT_TARGETS and problems == [
        "incident_sla.P2 isn't an object; ignored."
    ]


def test_an_unknown_field_is_named_and_the_known_one_beside_it_still_applies():
    table, problems = sla.targets({"P1": {"ack": 5, "resolve_minutes": 60}})
    assert table["P1"] == {"acknowledge_minutes": 15, "resolve_minutes": 60}
    assert problems == [
        "incident_sla.P1.ack: use acknowledge_minutes or resolve_minutes; ignored."
    ]


@pytest.mark.parametrize("value", [None, 0], ids=["null", "zero"])
def test_null_or_zero_minutes_means_no_target(value):
    table, problems = sla.targets({"P1": {"resolve_minutes": value}})
    assert (
        table["P1"] == {"acknowledge_minutes": 15, "resolve_minutes": None}
        and problems == []
    )


@pytest.mark.parametrize(
    "value",
    [30.5, "30", float("nan"), float("inf"), True],
    ids=["fraction", "text", "nan", "inf", "true"],
)
def test_minutes_that_arent_a_whole_number_in_range_are_ignored_by_name(value):
    table, problems = sla.targets({"P2": {"acknowledge_minutes": value}})
    assert table["P2"] == sla.DEFAULT_TARGETS["P2"]
    assert problems == [
        "incident_sla.P2.acknowledge_minutes: a whole number of minutes up to 525600; ignored."
    ]


def test_every_problem_is_listed_in_the_order_given():
    _, problems = sla.targets(
        {"P9": {}, "P1": "x", "P2": {"bad": 1, "resolve_minutes": -1}}
    )
    assert [p.split(":")[0].split(" ")[0] for p in problems] == [
        "incident_sla.P9",
        "incident_sla.P1",
        "incident_sla.P2.bad",
        "incident_sla.P2.resolve_minutes",
    ]


def test_changing_the_table_it_returns_never_changes_the_defaults():
    table, _ = sla.targets(None)
    table["P1"]["acknowledge_minutes"] = 1
    assert sla.DEFAULT_TARGETS["P1"]["acknowledge_minutes"] == 15
    assert sla.targets(None)[0]["P1"]["acknowledge_minutes"] == 15


# ---- sla.status


def inc(**kw):
    return {"priority": "P1", "state": "open", "opened_at": "2026-11-18T12:00:00Z"} | kw


NO_CLOCK = {"state": "none", "due": None}


def test_an_empty_incident_gets_its_default_priority_and_no_clocks():
    assert sla.status({}, sla.DEFAULT_TARGETS, NOW) == {
        "priority": "P3",
        "acknowledge": NO_CLOCK,
        "resolve": NO_CLOCK,
        "state": "none",
    }


@pytest.mark.parametrize("table", [{}, {"P1": None}], ids=["empty", "null"])
def test_a_priority_the_table_has_no_target_for_has_no_clocks(table):
    out = sla.status(inc(), table, NOW)
    assert out == {
        "priority": "P1",
        "acknowledge": NO_CLOCK,
        "resolve": NO_CLOCK,
        "state": "none",
    }


def test_a_priority_outside_p1_to_p4_is_kept_and_has_no_clocks():
    out = sla.status(inc(priority="P9"), sla.DEFAULT_TARGETS, NOW)
    assert out["priority"] == "P9" and out["state"] == "none"


def test_an_opening_datetime_with_no_zone_is_read_as_utc(away_from_utc):
    out = sla.status(
        inc(opened_at=dt.datetime(2026, 11, 18, 12)), sla.DEFAULT_TARGETS, NOW
    )
    assert out["acknowledge"]["due"] == "2026-11-18T12:15:00Z"


@pytest.mark.parametrize(
    "opened, due",
    [
        ("2026-11-18T12:00:00.999Z", "2026-11-18T12:15:00Z"),
        ("2026-11-19T02:00:00+14:00", "2026-11-18T12:15:00Z"),
    ],
    ids=["fractional seconds", "plus fourteen hours"],
)
def test_due_times_are_whole_seconds_in_utc_from_any_zone(opened, due):
    assert (
        sla.status(inc(opened_at=opened), sla.DEFAULT_TARGETS, NOW)["acknowledge"][
            "due"
        ]
        == due
    )


@pytest.mark.parametrize(
    "opened, due",
    [
        ("2028-02-29T23:50:00Z", "2028-03-01T00:05:00Z"),
    ],
    ids=["leap day"],
)
def test_a_due_time_crosses_a_leap_day(opened, due):
    now = dt.datetime(2026, 1, 1, tzinfo=UTC)
    out = sla.status(inc(opened_at=opened), sla.DEFAULT_TARGETS, now)
    assert out["acknowledge"]["due"] == due and out["acknowledge"]["state"] == "due"


def test_an_incident_opened_on_the_first_day_of_the_calendar_is_breached_by_a_whole_number_of_minutes():
    out = sla.status(inc(opened_at="0001-01-01T00:00:00Z"), sla.DEFAULT_TARGETS, NOW)
    assert out["acknowledge"]["due"] == "0001-01-01T00:15:00Z"
    assert out["state"] == "breached" and isinstance(
        out["acknowledge"]["over_minutes"], int
    )


def test_a_p4_incident_opened_on_the_last_day_of_the_calendar_has_no_clocks():
    out = sla.status(
        inc(priority="P4", opened_at="9999-12-31T23:59:59Z"), sla.DEFAULT_TARGETS, NOW
    )
    assert out["state"] == "none"


def test_an_incident_opened_in_the_future_is_due_with_more_than_its_window_left():
    out = sla.status(inc(opened_at="2026-11-18T14:00:00Z"), sla.DEFAULT_TARGETS, NOW)
    assert out["acknowledge"] == {
        "state": "due",
        "due": "2026-11-18T14:15:00Z",
        "left_minutes": 75,
    }


def test_now_in_another_zone_gives_the_same_clocks_as_utc():
    elsewhere = NOW.astimezone(dt.timezone(dt.timedelta(hours=-5)))
    assert sla.status(inc(), sla.DEFAULT_TARGETS, elsewhere) == sla.status(
        inc(), sla.DEFAULT_TARGETS, NOW
    )


@pytest.mark.parametrize(
    "resolved", [None, "not a time"], ids=["missing", "unreadable"]
)
def test_a_resolved_incident_whose_resolution_time_cant_be_read_keeps_its_clocks_running(
    resolved,
):
    out = sla.status(
        inc(state="resolved", resolved_at=resolved), sla.DEFAULT_TARGETS, NOW
    )
    assert (
        out["acknowledge"]["state"] == "breached" and out["resolve"]["state"] == "due"
    )


def test_an_open_incident_with_a_resolution_time_is_still_open():
    out = sla.status(
        inc(state="acknowledged", resolved_at="2026-11-18T12:05:00Z"),
        sla.DEFAULT_TARGETS,
        NOW,
    )
    assert (
        out["acknowledge"]["state"] == "breached" and out["resolve"]["state"] == "due"
    )


def test_an_empty_acknowledgement_time_falls_back_to_the_resolution_time():
    out = sla.status(
        inc(state="resolved", acknowledged_at="", resolved_at="2026-11-18T12:10:00Z"),
        sla.DEFAULT_TARGETS,
        NOW,
    )
    assert (
        out["acknowledge"]["state"] == "met"
        and out["resolve"]["state"] == "met"
        and out["state"] == "met"
    )


# ---- deliver: addresses


@pytest.mark.parametrize(
    "address",
    [
        "https://[::1",
        "flow:https://",
        "flow:https://user@prod.logic.azure.com/w",
        "MAILTO:a@contoso.com",
        "mailto: ; , ",
    ],
    ids=[
        "broken ipv6 host",
        "flow with no host",
        "flow with a user name",
        "upper case mailto",
        "only separators",
    ],
)
def test_an_address_that_cant_be_sent_to_is_refused(address):
    with pytest.raises(ValueError):
        deliver.check(address)


@pytest.mark.parametrize(
    "part",
    ["Ana", "a@[10.0.0.1]", "ä@contoso.com"],
    ids=["a display name", "an ip literal", "non ascii"],
)
def test_a_part_that_isnt_a_plain_address_is_refused(part):
    with pytest.raises(ValueError, match="isn't an email address"):
        deliver.recipients(f"mailto:ok@contoso.com;{part}")


def test_thirty_copies_of_one_address_are_one_recipient():
    assert deliver.recipients("mailto:" + ";".join(["a@contoso.com"] * 30)) == [
        "a@contoso.com"
    ]


@pytest.mark.parametrize(
    "address, shown",
    [
        ("mailto:", "Email"),
        ("mailto:a@x.com", "1 person; set the company mail server to send"),
    ],
)
def test_an_address_with_nothing_to_show_or_no_mail_server_still_labels(address, shown):
    assert deliver.label(address) == shown


# ---- deliver: the mail server setting


@pytest.mark.parametrize(
    "raw",
    [None, [], "smtp.contoso.com", {"host": "   "}],
    ids=["none", "a list", "text", "blank host"],
)
def test_no_usable_host_means_no_mail_server(raw):
    assert deliver.MailServer.parse(raw) is None


def server(**kw):
    return deliver.MailServer.parse(
        {"host": "smtp.contoso.com", "sender": "kf@contoso.com"} | kw
    )


@pytest.mark.parametrize("port", [None, False], ids=["null", "false"])
def test_a_port_left_empty_is_587(port):
    assert server(port=port).port == 587


@pytest.mark.parametrize("port, kept", [(" 25 ", 25)], ids=["padded text"])
def test_a_port_given_as_text_or_at_the_top_of_the_range_is_kept(port, kept):
    assert server(port=port).port == kept


@pytest.mark.parametrize(
    "port",
    [float("nan"), "587.0", "-25"],
    ids=["nan", "decimal text", "negative text"],
)
def test_a_port_that_isnt_one_to_65535_is_refused(port):
    with pytest.raises(ValueError, match="port"):
        server(port=port)


@pytest.mark.parametrize("security", ["TLS", "none"])
def test_encryption_other_than_starttls_or_tls_is_refused(security):
    with pytest.raises(ValueError, match="never sent unencrypted"):
        server(security=security)


@pytest.mark.parametrize(
    "sender",
    [["kf@contoso.com"], "KratosForge <kf@contoso.com>"],
    ids=["a list", "with a display name"],
)
def test_a_from_address_that_isnt_an_email_address_is_refused(sender):
    with pytest.raises(ValueError, match="From address"):
        server(sender=sender)


@pytest.mark.parametrize("host", ["smtp.contoso.com."], ids=["trailing dot"])
def test_a_host_that_isnt_a_host_name_is_refused(host):
    with pytest.raises(ValueError, match="host name"):
        server(host=host)


def test_a_user_name_with_a_line_break_is_kept_on_one_line():
    assert server(username="svc\r\nkf").username == "svc kf"


# ---- deliver: what goes out


def test_an_email_with_no_title_and_no_lines_carries_only_the_footer():
    msg = deliver.email("kf@contoso.com", ["a@contoso.com"], "", [])
    assert msg["Subject"] == "" and msg.get_content() == "Sent by KratosForge.\n"


class Answer:
    def __init__(self, status=None, raises=None):
        self.status, self.raises, self.calls = status, raises, 0

    def post(self, url, json=None, timeout=None, allow_redirects=True):
        self.calls += 1
        if self.raises:
            raise self.raises
        return type("R", (), {"status_code": self.status})()


@pytest.mark.parametrize("status, unsure", [(502, True), (503, False)])
def test_a_flow_that_answers_badly_says_whether_it_may_have_arrived(status, unsure):
    with pytest.raises(RuntimeError, match=f"The flow answered {status}") as err:
        deliver.post_flow(
            "https://prod.logic.azure.com/w", "t", [], http=Answer(status)
        )
    assert outcome_unknown(err.value) is unsure


def test_a_flow_session_that_raises_lets_the_error_through_after_one_try():
    http = Answer(raises=ConnectionError("no network"))
    with pytest.raises(ConnectionError):
        deliver.post_flow("https://prod.logic.azure.com/w", "t", [], http=http)
    assert http.calls == 1


# ---- deliver: a mail library that fails


def fake_smtp(at=None, exc=None, refused=None):
    """smtplib as send_email uses it, raising ``exc`` at step ``at``; it sends nothing."""
    steps = []

    class Conn:
        def __init__(self, *a, **kw):
            steps.append("connect")
            if at == "connect":
                raise exc

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def ehlo(self):
            if at == "ehlo":
                raise exc

        def has_extn(self, name):
            return True

        def starttls(self, context=None):
            if at == "starttls":
                raise exc

        def login(self, user, password):
            steps.append("login")
            if at == "login":
                raise exc

        def send_message(self, msg, from_addr=None, to_addrs=None):
            steps.append("send")
            if at == "send":
                raise exc
            return refused

    return type("Lib", (), {"SMTP": Conn, "SMTP_SSL": Conn, "steps": steps})


def mail_fails(at, exc):
    with pytest.raises(RuntimeError) as err:
        deliver.send_email(
            MAIL, "pw", ["a@contoso.com"], "t", ["l"], smtp=fake_smtp(at, exc)
        )
    return err.value


@pytest.mark.parametrize(
    "exc",
    [socket.gaierror("no such host"), ssl.SSLError("handshake")],
    ids=["unknown host", "tls handshake"],
)
def test_a_mail_server_that_cant_be_reached_sent_nothing(exc):
    err = mail_fails("connect", exc)
    assert (
        str(err) == f"Couldn't reach smtp.contoso.com:587 ({type(exc).__name__})"
        and not outcome_unknown(err)
    )


@pytest.mark.parametrize(
    "exc",
    [smtplib.SMTPNotSupportedError("no AUTH"), smtplib.SMTPException("no AUTH")],
    ids=["auth not supported", "any smtp error"],
)
def test_a_sign_in_that_fails_without_an_answer_sent_nothing(exc):
    err = mail_fails("login", exc)
    assert str(err).startswith(
        "Couldn't reach smtp.contoso.com:587"
    ) and not outcome_unknown(err)


def test_a_greeting_the_server_refuses_gives_its_code():
    err = mail_fails("ehlo", smtplib.SMTPHeloError(501, b"5.5.4 syntax"))
    assert str(err) == "smtp.contoso.com answered 501 (5.5.4)" and not outcome_unknown(
        err
    )


@pytest.mark.parametrize(
    "exc, said",
    [
        (
            smtplib.SMTPSenderRefused(
                553, b"5.7.1 <kf@contoso.com> not allowed", "kf@contoso.com"
            ),
            "answered 553 (5.7.1)",
        ),
        (smtplib.SMTPDataError(554, "transaction failed"), "answered 554"),
        (smtplib.SMTPDataError(451, b"\xff\xfe 4.3.0"), "answered 451 (4.3.0)"),
        (smtplib.SMTPRecipientsRefused({}), "refused all 0 addresses"),
    ],
    ids=[
        "sender refused",
        "text with no status",
        "bytes that arent utf8",
        "nobody listed",
    ],
)
def test_a_refusal_while_sending_names_the_code_only_and_sends_again_later(exc, said):
    err = mail_fails("send", exc)
    assert (
        str(err) == f"smtp.contoso.com {said}"
        and not outcome_unknown(err)
        and "kf@contoso.com" not in str(err)
    )


def test_an_error_the_mail_library_shouldnt_raise_is_let_through_unchanged():
    with pytest.raises(KeyError):
        deliver.send_email(
            MAIL,
            "pw",
            ["a@contoso.com"],
            "t",
            [],
            smtp=fake_smtp("send", KeyError("x")),
        )


def test_an_empty_password_is_the_same_as_none_and_nothing_is_sent():
    lib = fake_smtp()
    with pytest.raises(RuntimeError, match="isn't in Windows Credential Manager"):
        deliver.poster(MAIL, teams=print, password=lambda: "", smtp=lib)(
            "mailto:a@contoso.com", "t", []
        )
    assert lib.steps == ["connect"]


def test_a_credential_store_that_raises_lets_the_error_through_before_connecting():
    def broken():
        raise OSError("Credential Manager is locked")

    lib = fake_smtp()
    with pytest.raises(OSError, match="locked"):
        deliver.poster(MAIL, teams=print, password=broken, smtp=lib)(
            "mailto:a@contoso.com", "t", []
        )
    assert lib.steps == []


def test_an_email_route_whose_addresses_are_broken_is_refused_when_sent():
    lib = fake_smtp()
    with pytest.raises(ValueError, match="isn't an email address"):
        deliver.poster(MAIL, teams=print, password=lambda: "pw", smtp=lib)(
            "mailto:nope", "t", []
        )
    assert lib.steps == []


# ---- platform_notify.validate


BASE = {
    "kind": "request.waiting",
    "id": "r1",
    "at": "2026-10-18T12:00:00+00:00",
    "title": "Access to LH_Sales",
    "to": {"people": ["ana@contoso.com"]},
    "open": {"view": "platform", "tab": "requests"},
}


def ev(**kw):
    return validate(BASE | kw)


def without(key):
    return {k: v for k, v in BASE.items() if k != key}


@pytest.mark.parametrize("event", [None, "request.waiting"], ids=["none", "text"])
def test_an_event_that_isnt_an_object_is_refused(event):
    with pytest.raises(ValueError, match="an event is an object"):
        validate(event)


@pytest.mark.parametrize(
    "key, words",
    [
        ("kind", "kind is one of"),
        ("id", "id is required"),
        ("title", "title is required"),
        ("at", "ISO 8601"),
    ],
)
def test_an_event_missing_a_required_field_names_it(key, words):
    with pytest.raises(ValueError, match=words):
        validate(without(key))


@pytest.mark.parametrize(
    "change, words",
    [
        ({"id": "   "}, "id is required"),
        ({"at": True}, "ISO 8601"),
        ({"severity": "Warn"}, "severity is one of"),
        ({"to": None}, "at least one"),
        ({"to": {"people": [None]}}, "to.people is a list of strings"),
        ({"to": {"roles": ("platform_admin",)}}, "to.roles is a list of strings"),
        ({"open": None}, "open is"),
        ({"open": {"view": "platform", "tab": ["requests"]}}, "open is"),
    ],
    ids=[
        "blank id",
        "time true",
        "severity in other case",
        "to null",
        "a null person",
        "roles as a tuple",
        "open null",
        "tab as a list",
    ],
)
def test_a_field_of_the_wrong_type_or_value_is_refused_by_name(change, words):
    with pytest.raises(ValueError, match=words):
        ev(**change)


@pytest.mark.parametrize(
    "at, kept",
    [
        ("2026-10-18T12:00:00Z", "2026-10-18T12:00:00+00:00"),
        ("9999-12-31T23:59:59+00:00", "9999-12-31T23:59:59+00:00"),
        (dt.datetime(2026, 10, 18, 12, tzinfo=UTC), "2026-10-18T12:00:00+00:00"),
    ],
    ids=["z suffix", "last second of the calendar", "a datetime"],
)
def test_the_events_time_is_kept_as_iso_text_as_given(at, kept):
    assert ev(at=at)["at"] == kept


def test_optional_fields_set_to_null_are_empty_and_the_severity_is_info():
    out = ev(domain=None, env=None, detail=None, severity=None)
    assert (out["domain"], out["env"], out["detail"], out["severity"]) == (
        "",
        "",
        "",
        "info",
    )


def test_a_null_target_and_a_null_or_empty_dedupe_take_their_defaults():
    assert (
        ev(open={"view": "platform", "tab": "requests", "target": None})["open"][
            "target"
        ]
        == ""
    )
    assert ev(dedupe=None)["dedupe"] == ev(dedupe="")["dedupe"] == "request.waiting:r1"


def test_roles_alone_with_people_set_to_null_are_enough():
    assert ev(to={"people": None, "roles": ["platform_admin"]})["to"] == {
        "people": [],
        "roles": ["platform_admin"],
    }


def test_an_event_with_only_an_environment_shows_it_as_its_scope():
    _, lines = message(ev(env="PROD"))
    assert lines == [
        "For ana@contoso.com.",
        "Prod",
        "Open it in KratosForge: Data mesh > Requests.",
    ]


def test_a_shortcut_break_with_no_detail_has_no_detail_line():
    _, lines = message(
        ev(
            kind="shortcut.broken",
            detail="",
            open={"view": "shortcuts", "tab": "health"},
        )
    )
    assert lines == [
        "For ana@contoso.com.",
        "Open it in KratosForge: Shortcuts > Health.",
    ]


# ---- platform_notify: routes


def test_a_route_with_no_address_is_kept_but_never_used():
    route = PlatformRoute.parse({"name": "ops", "url": None})
    assert route.url == ""
    assert PlatformRouting([route]).for_event(ev()) == []


@pytest.mark.parametrize("name", [None, "   "], ids=["null", "blank"])
def test_a_route_with_no_name_is_refused(name):
    with pytest.raises(ValueError, match="every route has a name"):
        PlatformRoute.parse({"name": name, "url": HOOK})


@pytest.mark.parametrize(
    "field, value",
    [("kinds", "request.waiting"), ("domains", [5])],
    ids=["kinds as text", "a number as a domain"],
)
def test_route_filters_that_arent_lists_of_strings_are_refused(field, value):
    with pytest.raises(ValueError, match=f"route ops: {field} is a list of strings"):
        PlatformRoute.parse({"name": "ops", "url": HOOK, field: value})


def test_blank_domains_are_dropped_and_the_rest_trimmed():
    route = PlatformRoute.parse(
        {"name": "ops", "url": HOOK, "domains": ["  ", " Sales "]}
    )
    assert route.domains == ("Sales",) and route.matches(ev(domain="sales"))


def test_routing_with_nothing_set_has_no_routes_and_no_quiet_hours():
    assert PlatformRouting.parse({}) == PlatformRouting([], None)


def test_quiet_hours_given_as_a_list_are_refused():
    with pytest.raises(ValueError, match="22:00-07:00"):
        PlatformRouting.parse({"quiet": ["22:00-07:00"]})


def test_blank_quiet_hours_are_none():
    assert PlatformRouting.parse({"quiet": "   "}).quiet is None


def test_quiet_hour_exemptions_that_arent_a_list_are_refused_with_the_quiet_hours():
    with pytest.raises(ValueError):
        PlatformRouting.parse({"quiet": "22:00-07:00", "quiet_exempt": "warn"})


# ---- platform_notify: the ledger


@pytest.fixture
def ledger(tmp_path):
    led = Ledger(tmp_path / "o.sqlite", clock=lambda: 1000.0)
    led.mark("request.waiting:r1", "request.waiting", True)
    led.mark("request.decided:r1", "request.decided", False)
    return led


def test_pruning_with_a_negative_age_deletes_every_closed_key_and_no_open_one(ledger):
    assert ledger.prune(-1) == 1
    assert ledger.get("request.decided:r1") is None
    assert ledger.get("request.waiting:r1") == ("request.waiting", True)


def test_pruning_with_an_age_that_isnt_a_number_deletes_nothing(ledger):
    assert ledger.prune(float("nan")) == 0
    assert ledger.get("request.decided:r1") == ("request.decided", False)


def test_a_key_never_marked_is_none_and_forgetting_it_does_nothing(ledger):
    ledger.forget("shortcut.broken:nope")
    assert ledger.get("shortcut.broken:nope") is None and len(ledger.open_keys()) == 1


def test_a_clock_that_raises_keeps_no_key(tmp_path):
    def broken():
        raise OSError("clock")

    led = Ledger(tmp_path / "o.sqlite", clock=broken)
    with pytest.raises(OSError):
        led.mark("request.waiting:r1", "request.waiting", True)
    assert led.get("request.waiting:r1") is None


# ---- platform_notify.send with posters that fail


def boxes(tmp_path):
    return Outbox(tmp_path / "o.sqlite"), Ledger(tmp_path / "o.sqlite")


def test_no_events_and_no_routes_send_nothing(tmp_path):
    outbox, ledger = boxes(tmp_path)
    out = send(
        [], PlatformRouting([]), outbox, ledger, lambda *a: pytest.fail("posted"), NOW
    )
    assert out == {
        "sent": 0,
        "queued": 0,
        "held": 0,
        "dropped": 0,
        "unconfirmed": 0,
        "waiting": 0,
        "events": [],
        "error": None,
    }


def test_a_poster_that_raises_something_unexpected_keeps_the_notice_and_names_the_error(
    tmp_path,
):
    outbox, ledger = boxes(tmp_path)

    def broken(*a):
        raise KeyError("x")

    out = send(
        [ev()],
        PlatformRouting([PlatformRoute("default", HOOK)]),
        outbox,
        ledger,
        broken,
        NOW,
    )
    assert (
        out["events"][0]["result"] == "queued"
        and out["waiting"] == 1
        and out["error"] == "KeyError: 'x'"
    )


def test_a_credential_store_that_raises_keeps_the_email_notice_waiting(tmp_path):
    outbox, ledger = boxes(tmp_path)
    lib = fake_smtp()

    def locked():
        raise OSError("Credential Manager is locked")

    post = deliver.poster(MAIL, teams=print, password=locked, smtp=lib)
    routing = PlatformRouting(
        [PlatformRoute.parse({"name": "default", "url": "mailto:ops@contoso.com"})]
    )
    out = send([ev()], routing, outbox, ledger, post, NOW)
    assert (
        out["events"][0]["result"] == "queued"
        and out["waiting"] == 1
        and lib.steps == []
    )
    assert "ops@contoso.com" not in str(out)


def test_a_flow_whose_session_raises_keeps_the_notice_waiting(tmp_path):
    outbox, ledger = boxes(tmp_path)
    post = deliver.poster(
        None, teams=print, http=Answer(raises=ConnectionError("no network"))
    )
    routing = PlatformRouting(
        [
            PlatformRoute.parse(
                {"name": "default", "url": "flow:https://prod.logic.azure.com/w"}
            )
        ]
    )
    out = send([ev()], routing, outbox, ledger, post, NOW)
    assert out["events"][0]["result"] == "queued" and out["waiting"] == 1


def test_a_time_with_no_zone_inside_quiet_hours_holds_the_notice(tmp_path):
    outbox, ledger = boxes(tmp_path)
    routing = PlatformRouting(
        [PlatformRoute("default", HOOK)], Quiet.parse("22:00-07:00")
    )
    out = send(
        [ev()],
        routing,
        outbox,
        ledger,
        lambda *a: pytest.fail("posted"),
        dt.datetime(2026, 11, 18, 23, 0),
    )
    assert out["events"][0]["result"] == "held" and out["held"] == 1
