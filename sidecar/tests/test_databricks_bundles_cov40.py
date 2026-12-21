"""databricks.yml reading (engines/databricks_bundles.py): keys and merge sources YAML allows but a bundle
can't use. A key that is itself a list or mapping, and a merge key that points at a plain value, pass the
duplicate-key and merge-size checks untouched and are then refused as unreadable, without a traceback."""

from __future__ import annotations

import pytest

from fabric_desktop.engines import databricks_bundles as db

UNREADABLE = "databricks.yml can't be read: ConstructorError."


def _write(tmp_path, text):
    path = tmp_path / "databricks.yml"
    path.write_text(text, encoding="utf-8")
    return path


@pytest.mark.parametrize("text", [
    "? [a, b]\n: 1\n",                                   # a key that is a list
    "b: &b {k: 1}\nt:\n  <<: [*b]\n  ? {x: 1}\n  : 2\n",  # beside a merge key
    "b: &b {? [x] : 1, k: 2}\nt:\n  <<: *b\n",           # inside a merged source
])
def test_a_key_that_isnt_a_plain_value_is_refused_as_unreadable(tmp_path, text):
    with pytest.raises(db.BundleError) as exc:
        db._load(_write(tmp_path, text))
    assert str(exc.value) == UNREADABLE


@pytest.mark.parametrize("text", ["s: &s 5\nt:\n  <<: [*s]\n  k: 1\n", "s: &s 5\nt:\n  <<: *s\n"])
def test_a_merge_key_pointing_at_a_plain_value_is_refused_as_unreadable(tmp_path, text):
    with pytest.raises(db.BundleError) as exc:
        db._load(_write(tmp_path, text))
    assert str(exc.value) == UNREADABLE


def test_targets_refuses_such_a_file_by_its_name(tmp_path):
    _write(tmp_path, "bundle: {name: b}\ntargets:\n  ? [dev]\n  : {mode: development}\n")
    with pytest.raises(db.BundleError, match="^databricks.yml can't be read: ConstructorError.$"):
        db.targets(str(tmp_path))
