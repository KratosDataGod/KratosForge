"""Tests that kill the redact.py mutants batch 659 found surviving (docs/quality/mutation/batch-659.md)."""

from __future__ import annotations

import pytest

from fabric_desktop import redact


def test_describe_names_the_type_and_keeps_a_message():
    assert redact.describe(ValueError("bad value")) == "ValueError: bad value"


def test_describe_of_an_empty_message_is_the_type_alone():
    assert redact.describe(KeyError()) == "KeyError"
    assert redact.describe(RuntimeError("")) == "RuntimeError"


def test_describe_keeps_1000_characters():
    assert redact.DESCRIBE_MAX == 1000
    exact = redact.describe(ValueError("x" * 1000))
    assert exact == "ValueError: " + "x" * 1000
    cut = redact.describe(ValueError("x" * 1001))
    assert cut == "ValueError: " + "x" * 999 + "…"


def test_without_webhook_with_no_url_gives_the_text_back():
    assert redact.without_webhook("text", None) == "text"
    assert redact.without_webhook("text", "") == "text"


def test_without_webhook_ignores_a_url_that_is_not_text():
    assert redact.without_webhook("calls 5 times", 5) == "calls 5 times"


def test_walk_keeps_other_objects_unless_asked_to_stringify():
    thing = object()
    got = redact.walk({"a": thing, "b": [thing]})
    assert got["a"] is thing and got["b"][0] is thing


def test_walk_with_stringify_writes_other_objects_as_text_without_secrets():
    class Thing:
        def __str__(self) -> str:
            return "password=hunter22"  # pragma: allowlist secret (test value)

    got = redact.walk({"a": Thing()}, stringify=True)
    assert got == {"a": "password=" + redact.REMOVED}
    assert redact.walk(Thing(), stringify=True) == "password=" + redact.REMOVED


def test_rebuild_turns_a_tuple_into_a_list_unless_kept():
    assert redact.rebuild((1, (2, 3)), lambda v: v) == [1, [2, 3]]
    assert redact.rebuild((1, (2, 3)), lambda v: v, keep_tuples=True) == (1, (2, 3))


def test_rebuild_of_a_single_value_applies_the_leaf():
    assert redact.rebuild(5, lambda v: v * 2) == 10
    assert redact.rebuild("a", str.upper) == "A"


def test_rebuild_refuses_a_value_that_contains_itself():
    loop: list = [1]
    loop.append(loop)
    with pytest.raises(ValueError, match="contains itself"):
        redact.rebuild(loop, lambda v: v)
    d: dict = {}
    d["me"] = d
    with pytest.raises(ValueError, match="contains itself"):
        redact.walk(d)


def test_rebuild_copies_a_value_seen_twice_side_by_side():
    shared = [1]
    assert redact.rebuild([shared, shared], lambda v: v) == [[1], [1]]


def test_walk_with_stringify_keeps_none_numbers_and_flags():
    assert redact.walk([None, 1, 2.5, True], stringify=True) == [None, 1, 2.5, True]


def test_rebuild_asks_field_only_about_a_dicts_values():
    marked = redact.rebuild({"a": 1, "b": [2, {"c": 3}]}, lambda v: v, field=lambda k, v: "X" if k == "c" else redact.KEEP)
    assert marked == {"a": 1, "b": [2, {"c": "X"}]}
    # a list's items are never offered to field, even under an index the rule would take
    assert redact.rebuild([1, 2], lambda v: v, field=lambda k, v: "X") == [1, 2]
    assert redact.rebuild({"a": 1, "b": {"c": [1, [2]]}}, lambda v: v + 1) == {"a": 2, "b": {"c": [2, [3]]}}


def test_without_webhook_replaces_the_whole_url_first():
    url = "https://example.webhook.office.com/webhookb2/abc/IncomingWebhook/def?sig=xyz"
    assert redact.without_webhook(f"post to {url} failed", url) == "post to [webhook] failed"


def test_without_webhook_replaces_the_path_with_its_query():
    url = "https://example.webhook.office.com/hook/abc?sig=xyz"
    assert redact.without_webhook("POST /hook/abc?sig=xyz failed", url) == "POST [webhook] failed"


def test_for_support_hides_an_email_but_keeps_other_words():
    assert redact.for_support("mail ann@contoso.com today") == "mail [email] today"
    assert redact.for_support("plain words stay") == "plain words stay"
