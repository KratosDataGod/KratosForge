"""engines/databricks_bundles.py paths that mutation testing (batch 559, a re-score of batch 87) showed no
test checked: the limits on a bundle file once its YAML aliases and merge keys are written out, each met
exactly and passed by one, and a key two merge sources give when one of them merges it in itself."""

from __future__ import annotations

import pytest

from fabric_desktop.engines import databricks_bundles as db

TOO_LARGE = ("databricks.yml wasn't read, because its YAML aliases make it too large to check once they are "
             "written out. Use fewer aliases, then try again.")


def _write(tmp_path, text):
    path = tmp_path / "databricks.yml"
    path.write_bytes(text.encode("utf-8"))
    return path


def _sized(extra):
    """A file whose size with its aliases written out is 4,991,009 + ``extra`` (a 999-character text, 4,990
    aliases of it, and one more text of ``extra`` characters)."""
    return ('a: &s "' + "x" * 999 + '"\nb: [' + ", ".join(["*s"] * 4990) + ']\nc: "' + "y" * extra + '"\n')


def test_a_file_of_exactly_the_size_limit_is_read_and_one_more_is_refused(tmp_path):
    data = db._load(_write(tmp_path, _sized(8991)))
    assert len(data["b"]) == 4990 and len(data["c"]) == 8991
    with pytest.raises(db.BundleError) as exc:
        db._load(_write(tmp_path, _sized(8992)))
    assert str(exc.value) == TOO_LARGE


def test_text_counts_by_its_length(tmp_path):
    # 5,000 aliases of a 1,000-character text are over 5,000,000 only when each counts its full length.
    text = 'a: &s "' + "x" * 1000 + '"\nb: [' + ", ".join(["*s"] * 5000) + "]\n"
    with pytest.raises(db.BundleError) as exc:
        db._load(_write(tmp_path, text))
    assert str(exc.value) == TOO_LARGE


def _merged(n):
    """A mapping that merges in ``n`` entries (copies of one key), from bases that double at each level."""
    lines = ["l0: &l0 {a: 1}"]
    lines += [f"l{i}: &l{i} {{<<: [*l{i - 1}, *l{i - 1}]}}" for i in range(1, 17)]
    bits = [f"*l{i}" for i in range(17) if n >> i & 1]
    lines.append(f"t: {{<<: [{', '.join(bits)}]}}")
    return "\n".join(lines) + "\n"


def test_a_mapping_of_exactly_the_merge_limit_is_read_and_one_more_is_refused(tmp_path):
    assert db._MAX_MERGED == 100_000
    assert db._load(_write(tmp_path, _merged(100_000)))["t"] == {"a": 1}
    with pytest.raises(db.BundleError) as exc:
        db._load(_write(tmp_path, _merged(100_001)))
    assert str(exc.value) == TOO_LARGE


def test_a_key_merged_in_by_a_merged_source_clashes_with_another_sources(tmp_path):
    text = "x: &x {k: 1}\nb2: &b2 {k: 2}\nt:\n  <<: [{<<: *x}, *b2]\n"
    with pytest.raises(db.BundleError) as exc:
        db._load(_write(tmp_path, text))
    assert str(exc.value) == ("databricks.yml wasn't read, because it gives 'k' twice in one section (line 4). "
                              "Keep one, then try again.")
    same = "x: &x {k: 1}\nt:\n  <<: [{<<: *x}, *x]\n"
    assert db._load(_write(tmp_path, same))["t"] == {"k": 1}
