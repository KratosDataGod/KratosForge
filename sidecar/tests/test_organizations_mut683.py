"""organizations: the edges the first tests left open (mutation batch 683)."""

import json

import pytest

from fabric_desktop import organizations

HOST = "aaaaaaaa-1111-2222-3333-444444444444"
OTHER = "dddddddd-1111-2222-3333-444444444444"


@pytest.fixture(autouse=True)
def isolated(monkeypatch, tmp_path):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "la"))
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    organizations.reset_cache()
    yield
    organizations.reset_cache()


class _Reply:
    def __init__(self, status, body=None):
        self.status_code, self._body, self.headers = status, body or {}, {}

    def json(self):
        return self._body


class _Session:
    """Answers every metadata request with one reply, and records what it was asked."""

    def __init__(self, reply):
        self.reply, self.calls = reply, []

    def get(self, url, timeout=None, **kw):
        self.calls.append((url, timeout))
        return self.reply


@pytest.fixture
def no_waits(monkeypatch):
    real = organizations.send_with_retry
    monkeypatch.setattr(organizations, "send_with_retry",
                        lambda send, method, **kw: real(send, method, sleep=lambda s: None, **kw))


def _found(tenant=HOST):
    return _Reply(200, {"issuer": f"https://login.microsoftonline.com/{tenant}/v2.0"})


# ---------- typed text ----------

def test_nothing_typed_asks_for_a_domain_or_tenant_id():
    for text in ("", "   ", None, "https://", "@"):
        with pytest.raises(ValueError, match="Type the organization's domain"):
            organizations.normalize(text)


def test_a_bad_value_is_quoted_in_the_message_cut_at_80_characters():
    text = "a" * 79 + "bc d"
    with pytest.raises(ValueError) as caught:
        organizations.normalize(text)
    message = str(caught.value)
    assert message.startswith("a" * 79 + "b isn't a domain")


def test_an_empty_organization_has_an_empty_label():
    assert organizations.label(None) == ""
    assert organizations.label({}) == ""
    assert organizations.label({"tenant_id": HOST}) == HOST


# ---------- asking Microsoft ----------

def test_the_lookup_waits_at_most_15_seconds_for_each_answer():
    s = _Session(_found())
    assert organizations.lookup("northwind.com", session=s)["tenant_id"] == HOST
    assert s.calls == [(f"{organizations.LOGIN}/northwind.com/v2.0/.well-known/openid-configuration", 15)]


@pytest.mark.parametrize("status", [400, 404])
def test_a_400_or_404_means_microsoft_has_no_organization_there(status):
    with pytest.raises(ValueError, match="Microsoft has no organization at northwind.co"):
        organizations.lookup("northwind.co", session=_Session(_Reply(status, {"issuer": f"https://x/{HOST}/"})))


def test_any_other_status_is_an_error_even_when_the_body_names_a_tenant():
    with pytest.raises(RuntimeError, match=r"didn't answer the check for northwind.com \(HTTP 418\)"):
        organizations.lookup("northwind.com", session=_Session(_Reply(418, _found()._body)))


def test_a_busy_microsoft_is_asked_three_times_in_all(no_waits):
    s = _Session(_Reply(503))
    with pytest.raises(RuntimeError, match=r"HTTP 503"):
        organizations.lookup("northwind.com", session=s)
    assert len(s.calls) == 3


def test_an_answer_with_no_issuer_is_a_plain_error():
    for body in ({}, {"issuer": "not a url"}, ["a list"]):
        organizations.reset_cache()
        with pytest.raises(RuntimeError, match="didn't name a tenant"):
            organizations.lookup("northwind.com", session=_Session(_Reply(200, body)))


def test_the_sign_in_setting_s_domain_gives_its_tenant_id():
    organizations.lookup("northwind.com", session=_Session(_found()))  # kept for this run
    assert organizations.tenant_id_of("northwind.com") == HOST
    assert organizations.tenant_id_of(HOST.upper()) == HOST
    assert organizations.tenant_id_of("") is None


# ---------- recently used ----------

def _row(n):
    return {"tenant_id": f"{n:08d}-1111-2222-3333-444444444444", "domain": f"org{n}.com", "used": n}


def test_the_recent_list_shows_five_organizations_at_most(tmp_path):
    (tmp_path / organizations.RECENT_FILE).write_text(json.dumps({"recent": [_row(n) for n in range(7)]}))
    assert [r["domain"] for r in organizations.recent(tmp_path)] == [f"org{n}.com" for n in range(5)]
    organizations.remember(tmp_path, {"tenant_id": HOST, "domain": "northwind.com"})
    saved = json.loads((tmp_path / organizations.RECENT_FILE).read_text(encoding="utf-8"))["recent"]
    assert [r["domain"] for r in saved] == ["northwind.com", "org0.com", "org1.com", "org2.com", "org3.com"]


def test_the_organization_signed_in_to_last_goes_first(tmp_path):
    organizations.remember(tmp_path, {"tenant_id": HOST, "domain": "northwind.com"})
    organizations.remember(tmp_path, {"tenant_id": OTHER, "domain": "fabrikam.com"})
    assert [r["tenant_id"] for r in organizations.recent(tmp_path)] == [OTHER, HOST]


def test_signing_in_again_by_tenant_id_keeps_the_domain_it_was_known_by(tmp_path):
    organizations.remember(tmp_path, {"tenant_id": OTHER, "domain": "fabrikam.com"})
    organizations.remember(tmp_path, {"tenant_id": HOST, "domain": "northwind.com"})
    organizations.remember(tmp_path, {"tenant_id": HOST, "domain": ""})
    assert [(r["tenant_id"], r["domain"]) for r in organizations.recent(tmp_path)] == \
        [(HOST, "northwind.com"), (OTHER, "fabrikam.com")]
