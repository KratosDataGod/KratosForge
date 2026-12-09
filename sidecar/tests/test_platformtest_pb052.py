"""The PB-052 checks of the platform flows (platformtest.py), one by one: the caller in flow 11, keys issued at
once in flow 14, join in flow 18 and Fabric's domains in flow 19. Each check is given the wrong answer it
exists to catch, so turning the check off fails a test. Nothing reaches a tenant."""

from __future__ import annotations

import pytest

from fabric_desktop import platformtest
from fabric_desktop.central import setup as setup_mod
from fabric_desktop.fabric_api import FabricError

ME = "Ana@Contoso.com"
WANTED = [f"c{i}" for i in range(platformtest.CONCURRENT_KEYS)]


class Answers:
    """A UDF_Platform client that answers each operation from a table (a callable gets the kwargs)."""

    def __init__(self, **answers):
        self.answers = answers
        self.calls = []

    def call(self, op, **kw):
        self.calls.append((op, kw))
        answer = self.answers[op]
        return answer(**kw) if callable(answer) else answer


def _test(client=None, user=ME, fabric=None, domains=None, config=None):
    clients = []

    def client_for(ws, fid):
        clients.append(client)
        return client
    t = platformtest.PlatformTest("ws-1", fabric, lambda: "tok", "/nonexistent", client=client_for,
                                  user=lambda: user, run_id="run1", domains=domains)
    t.config = config or {}
    t.clients = clients
    return t


# --------------------------------------------------------------------------- flow 11: the caller

@pytest.mark.parametrize("whoami, problem", [
    ({"user": "", "admin": True, "admins": 1}, "executing_user came back empty"),
    ({"user": "eve@contoso.com", "admin": True, "admins": 1}, ("UDF_Platform says e***@contoso.com called it, but "
                                                              "a***@contoso.com is signed in")),
    ({"user": "ana@contoso.com", "admin": False, "admins": 1}, "the caller is not an admin and the platform has 1"),
    ({"user": "ana@contoso.com", "admin": True, "admins": 2}, "the caller is an admin and the platform has 2"),
])
def test_the_caller_check_fails_on_each_wrong_answer(whoami, problem):
    with pytest.raises(RuntimeError) as err:
        _test()._caller(Answers(whoami=whoami))
    assert problem in str(err.value) and "ana@" not in str(err.value).lower()


def test_the_caller_check_passes_on_a_mixed_case_name_and_masks_it():
    assert _test()._caller(Answers(whoami={"user": "ANA@contoso.com", "admin": True, "admins": 1})) == (
        ", called as a***@contoso.com (its admin)")


# --------------------------------------------------------------------------- flow 14: keys issued at once

def _same(keys):
    return lambda **kw: {"keys": dict(keys)}


def test_keys_issued_at_once_pass_when_every_run_gets_the_same_distinct_keys():
    client = Answers(issue_keys=_same({k: i + 1 for i, k in enumerate(WANTED)}))
    t = _test(client, config={"functions_id": "fn"})
    assert t._issue_at_once(client) == "4 issues of 200 keys at once all got the same keys."
    assert len(t.clients) == platformtest.CONCURRENT_RUNS  # a client of its own per thread
    assert all(kw["business_keys"] == WANTED for _, kw in client.calls)


def test_two_business_keys_sharing_a_key_fail():
    keys = {k: i + 1 for i, k in enumerate(WANTED)}
    keys["c1"] = keys["c0"]
    client = Answers(issue_keys=_same(keys))
    with pytest.raises(RuntimeError, match="gave two business keys the same key"):
        _test(client, config={"functions_id": "fn"})._issue_at_once(client)


def test_a_business_key_with_no_key_fails():
    keys = {k: i + 1 for i, k in enumerate(WANTED[:-1])}
    client = Answers(issue_keys=_same(keys))
    with pytest.raises(RuntimeError, match="gave different keys to different runs"):
        _test(client, config={"functions_id": "fn"})._issue_at_once(client)


def test_a_run_that_fails_fails_the_flow_with_its_error_made_safe():
    def boom(**kw):
        raise ConnectionError("could not reach ana@contoso.com's platform")
    client = Answers(issue_keys=boom)
    with pytest.raises(RuntimeError) as err:
        _test(client, config={"functions_id": "fn"})._issue_at_once(client)
    assert str(err.value).startswith("4 of 4 issues at once failed: ConnectionError: could not reach ")
    assert "ana@contoso.com" not in str(err.value)


# --------------------------------------------------------------------------- flow 18: join

class Workspace:
    def __init__(self, items):
        self.items = items

    def get_workspace(self, ws):
        return {"id": ws, "displayName": "KF tenant test"}

    def list_items(self, ws):
        return self.items


def _made():
    return {key: f"{key}-1" for key in platformtest.ITEMS.values()}


def _items(config):
    return [{"id": config[key], "type": platformtest.ITEM_TYPES[name], "displayName": name}
            for name, key in platformtest.ITEMS.items()]


def test_join_passes_when_it_finds_what_setup_made():
    made = _made()
    assert _test(fabric=Workspace(_items(made)), config=made)._join() == "Joined KF tenant test: the same 5 items setup made."


def test_join_fails_when_it_finds_other_items_than_setup_made():
    made = _made()
    seen = _items(made)
    seen[-1] = dict(seen[-1], id="someone-elses")  # VL_Platform, which join doesn't require
    assert seen[-1]["displayName"] == setup_mod.VARLIB
    with pytest.raises(RuntimeError, match="Joining found other items than setup made: varlib_id"):
        _test(fabric=Workspace(seen), config=made)._join()


# --------------------------------------------------------------------------- flow 19: Fabric's domains

DOMAINS = [{"id": "fd-1", "displayName": "Finance"}, {"id": "fd-2", "displayName": "Payables", "parentDomainId": "fd-1"}]


def _platform(again=None, listed=None, out=None):
    runs = []

    def imported(domains):
        runs.append(domains)
        return (out or {"added": ["finance", "payables"]}) if len(runs) == 1 else (again or {"unchanged": ["finance"]})
    return Answers(import_fabric_domains=imported,
                   list_domains=listed if listed is not None else [{"id": "finance", "fabric_domain": "fd-1"}])


def _raises(status):
    def read():
        raise FabricError(f"{status} from Fabric", "Error", status)
    return read


@pytest.mark.parametrize("status", [401, 403])
def test_someone_who_isnt_a_fabric_administrator_is_skipped(status):
    with pytest.raises(platformtest.Skip, match="isn't a Fabric administrator"):
        _test(domains=_raises(status))._domains(_platform())


def test_any_other_error_reading_fabrics_domains_fails_the_flow():
    with pytest.raises(FabricError, match="500 from Fabric"):
        _test(domains=_raises(500))._domains(_platform())


@pytest.mark.parametrize("shape", [{"value": DOMAINS}, [{"displayName": "No id"}], ["fd-1"]])
def test_a_domain_list_of_another_shape_fails(shape):
    with pytest.raises(RuntimeError, match="isn't the shape the import expects"):
        _test(domains=lambda: shape)._domains(_platform())


@pytest.mark.parametrize("again", [{"added": ["x"]}, {"linked": ["finance"]}, {"updated": ["finance"]}])
def test_a_second_import_that_changes_anything_fails(again):
    with pytest.raises(RuntimeError, match="Importing the same domains again changed the platform"):
        _test(domains=lambda: DOMAINS)._domains(_platform(again=again))


def test_an_import_that_adds_domains_none_of_which_are_listed_fails():
    with pytest.raises(RuntimeError, match="said it added domains, but none are listed"):
        _test(domains=lambda: DOMAINS)._domains(_platform(listed=[{"id": "finance", "fabric_domain": ""}]))


def test_flow_19_passes_and_counts_what_it_brought_in():
    platform = _platform(out={"added": ["finance"], "linked": ["payables"], "skipped": ["deep"]})
    assert _test(domains=lambda: DOMAINS)._domains(platform) == (
        "Fabric has 2 domains; 2 imported, 1 skipped, and importing again changed nothing.")
