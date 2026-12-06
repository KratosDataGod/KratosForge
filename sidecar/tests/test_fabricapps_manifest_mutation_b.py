"""fabricapps/manifest.py paths its first mutation run (batch 719, docs/quality/mutation/batch-719.md) found
untested: a new manifest in full, the saved text's exact form, the size and list limits by their numbers,
and the wording that names the manifest or one of its parts."""

from __future__ import annotations

import json

import pytest

from fabric_desktop.fabricapps import manifest as mf


def problems_of(change) -> list[str]:
    m = mf.new("Ops app", "ops-app")
    change(m)
    return mf.validate(m)


def test_a_new_manifest_in_full():
    assert mf.new("Ops app", "ops-app") == {
        "manifest": 1,
        "identity": {"id": "ops-app", "name": "Ops app", "version": "1.0.0", "description": ""},
        "audience": "internal", "workspace_kind": "unknown",
        "auth": {"enabled": True, "fabric_sso": True, "external_entra_exchange": False, "email_sign_in_local": False,
                 "redirect_uris": []},
        "database": {"kind": "none", "dialect": None},
        "functions": {"enabled": False, "identity": None},
        "storage": {"enabled": False},
        "hosting": {"enabled": True, "access": "protected", "embedded_only": False},
        "sources": [], "template": {"name": None},
    }


def test_version_1_is_read_and_another_is_refused_by_number():
    m = mf.new("Ops app", "ops-app")
    assert mf.loads(json.dumps(m))["manifest"] == 1
    with pytest.raises(mf.ManifestError) as err:
        mf.loads(json.dumps({**m, "manifest": 0}))
    assert err.value.problems == ["This manifest is version 0; App Studio reads version 1."]


def test_the_saved_text_is_sorted_two_space_json_with_text_as_written():
    m = mf.new("Ops app", "ops-app")
    m["identity"]["description"] = "Café orders"
    text = mf.dumps(m)
    assert text == json.dumps(m, indent=2, sort_keys=True, ensure_ascii=False) + "\n"
    assert '\n  "audience": "internal",\n  "auth": {\n    "email_sign_in_local": false,' in text
    assert "Café" in text


def _padded(size: int) -> str:
    text = json.dumps(mf.new("Ops app", "ops-app"))
    return text[:-1] + " " * (size - len(text.encode("utf-8"))) + "}"


def test_a_file_of_exactly_256000_bytes_is_read_and_one_byte_more_is_not():
    assert len(_padded(256_000).encode("utf-8")) == 256_000
    assert mf.loads(_padded(256_000))["manifest"] == 1
    with pytest.raises(mf.ManifestError) as err:
        mf.loads(_padded(256_001))
    assert err.value.problems == ["The manifest is larger than 256 KB, so it wasn't read."]


def test_up_to_20_redirect_addresses():
    uris = [f"http://localhost:{5000 + i}" for i in range(21)]
    assert problems_of(lambda m: m["auth"].update(redirect_uris=uris[:20])) == []
    assert problems_of(lambda m: m["auth"].update(redirect_uris=uris)) == [
        "auth.redirect_uris must be up to 20 http or https addresses."]


def test_a_choice_that_isnt_optional_refuses_none():
    assert problems_of(lambda m: m.update(audience=None)) == [
        "audience must be one of: internal, external, public, customer, partner."]
    assert problems_of(lambda m: m["hosting"].update(access=None)) == [
        "hosting.access must be one of: protected, public."]


def test_text_that_isnt_utf8_is_named():
    assert mf._utf8("\ud800") is False and mf._utf8("é") is True
    assert problems_of(lambda m: m["identity"].update(description="a\ud800")) == [
        "identity.description holds text that can't be saved as UTF-8."]


def test_unknown_and_missing_settings_name_the_manifest_or_the_part():
    def extra(m):
        for i in range(11):
            m[f"x{i:02d}"] = 1
        del m["template"]

    assert problems_of(extra) == [
        "The manifest has settings App Studio doesn't know: x00, x01, x02, x03, x04, x05, x06, x07, x08, x09.",
        "The manifest is missing template.", "template must be a set of named settings."]
    assert problems_of(lambda m: (m["identity"].update(extra=1), m["identity"].pop("version"))) == [
        "identity has settings App Studio doesn't know: extra.", "identity is missing version.",
        "identity.version must be a version like 1.0.0."]


def test_a_description_of_exactly_2000_characters_is_allowed():
    assert problems_of(lambda m: m["identity"].update(description="d" * 2000)) == []
    assert problems_of(lambda m: m["identity"].update(description="d" * 2001)) == [
        "identity.description must be text of up to 2000 characters."]
