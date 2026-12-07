"""Bugs the workload error-path tests found in classification, SLA clocks, mail delivery and platform
notice routing, each fixed with the test that pins it. A bad setting or record no longer stops notices,
SLA clocks or classification."""

import datetime as dt
import smtplib

import pytest

from fabric_desktop.workloads import classify, deliver, incidents, sla
from fabric_desktop.workloads.notify import OutcomeUnknown
from fabric_desktop.workloads.platform_notify import PlatformRouting

UTC = dt.timezone.utc
NOW = dt.datetime(2026, 12, 6, 12, 0, tzinfo=UTC)
TABLE = sla.targets(None)[0]


# Bug 1: a run-log message that isn't text (a number, a list) raised, which stopped evaluation.
@pytest.mark.parametrize("message", [123, ["boom"], {"error": "x"}])
def test_a_run_message_that_isnt_text_is_still_classified(message):
    assert classify.classify(message)["category"] == "unrecognized"


def test_a_message_that_isnt_text_is_read_as_its_text():
    assert classify.classify(["KeyError: 'id'"])["category"] == "schema"


# Bug 2: an incident opened at the very first or last date raised, which broke the incident desk.
def test_an_incident_opened_on_the_last_date_has_no_sla_clock():
    s = sla.status({"priority": "P1", "opened_at": "9999-12-31T23:59:00Z", "state": "open"}, TABLE, NOW)
    assert s["acknowledge"] == {"state": "none", "due": None}
    assert s["resolve"] == {"state": "none", "due": None}
    assert s["state"] == "none"


def test_an_incident_opened_on_the_first_date_keeps_the_clocks_that_fit_the_calendar():
    s = sla.status({"priority": "P1", "opened_at": "0001-01-01T00:00:00+01:00", "state": "open"}, TABLE, NOW)
    assert s["acknowledge"] == {"state": "none", "due": None}  # due before 0001-01-01 UTC
    assert s["resolve"]["state"] == "breached" and s["resolve"]["due"] == "0001-01-01T03:00:00Z"


# Bug 3: a priority that isn't text, or occurrences that aren't a number, raised.
def test_an_incident_whose_priority_isnt_text_gets_its_default_priority():
    s = sla.status({"priority": ["P1"], "criticality": "high", "opened_at": "2026-12-06T11:00:00Z",
                    "state": "open"}, TABLE, NOW)
    assert s["priority"] == "P2"


@pytest.mark.parametrize("occurrences", ["x", [3], float("inf")])
def test_an_incident_whose_occurrences_cant_be_read_counts_as_once(occurrences):
    inc = {"kind": "run_failed", "criticality": "critical", "env": "prod", "occurrences": occurrences}
    assert incidents.default_priority(inc) == "P2"


# Bug 4: a target of false or 0.0 silently removed the target; only 0 or null mean no target.
@pytest.mark.parametrize("value", [False, True, 0.0])
def test_an_sla_target_that_isnt_a_whole_number_is_reported_and_the_default_kept(value):
    out, problems = sla.targets({"P1": {"acknowledge_minutes": value}})
    assert out["P1"]["acknowledge_minutes"] == 15
    said = f"incident_sla.P1.acknowledge_minutes: a whole number of minutes up to {sla.LONGEST}; ignored."
    assert problems == [said]


def test_an_sla_target_of_zero_still_means_no_target():
    out, problems = sla.targets({"P1": {"acknowledge_minutes": 0}})
    assert out["P1"]["acknowledge_minutes"] is None and problems == []


# Bug 5: a mail server port of infinity raised OverflowError, which callers don't catch; true read as
# port 1 and 587.9 as 587. false stays a port left empty (587), as test_workload_deliver_notify_errors pins.
@pytest.mark.parametrize("port", [float("inf"), float("-inf"), True, 587.9])
def test_a_mail_server_port_that_isnt_a_whole_number_is_refused(port):
    with pytest.raises(ValueError):
        deliver.MailServer.parse({"host": "smtp.contoso.com", "port": port, "sender": "kf@contoso.com"})


@pytest.mark.parametrize("port", [465, 465.0, "465"])
def test_a_mail_server_port_written_as_a_whole_number_still_reads(port):
    mail = deliver.MailServer.parse({"host": "smtp.contoso.com", "port": port, "sender": "kf@contoso.com"})
    assert mail is not None and mail.port == 465


# Bug 6: routes that aren't a list of objects, or settings that aren't an object, raised AttributeError,
# which the callers don't catch (they catch ValueError).
@pytest.mark.parametrize("raw", [None, "abc", [1], {"routes": "abc"}, {"routes": [None]},
                                 {"routes": {"name": "x"}}, {"routes": ["x"]}])
def test_platform_routes_that_arent_a_list_of_routes_are_refused(raw):
    with pytest.raises(ValueError):
        PlatformRouting.parse(raw)


def test_platform_settings_with_no_routes_still_read():
    assert PlatformRouting.parse({}).routes == []


# Bug 7: SMTPException is an OSError, so a server that can't take an international address (nothing
# sent) read as "may have arrived" and was never sent again. Only that error changes: a dropped
# connection while the message is being handed over still may have arrived.
MAIL = deliver.MailServer("smtp.contoso.com", 587, "starttls", "kf@contoso.com")


def smtp_raising(exc):
    class Conn:
        def __init__(self, *a, **kw):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def ehlo(self):
            pass

        def has_extn(self, name):
            return True

        def starttls(self, context=None):
            pass

        def send_message(self, *a, **kw):
            raise exc

    class Lib:
        SMTP = Conn
        SMTP_SSL = Conn

    return Lib


def test_a_server_that_cant_take_the_address_is_a_failure_sent_again_later():
    lib = smtp_raising(smtplib.SMTPNotSupportedError("needs SMTPUTF8"))
    with pytest.raises(RuntimeError) as err:
        deliver.send_email(MAIL, None, ["a@contoso.com"], "t", [], smtp=lib)
    assert not isinstance(err.value, OutcomeUnknown)


@pytest.mark.parametrize("exc", [smtplib.SMTPServerDisconnected("gone"), smtplib.SMTPException("odd"),
                                 ConnectionResetError()])
def test_a_server_that_stops_answering_while_taking_the_email_may_have_delivered_it(exc):
    with pytest.raises(OutcomeUnknown):
        deliver.send_email(MAIL, None, ["a@contoso.com"], "t", [], smtp=smtp_raising(exc))
