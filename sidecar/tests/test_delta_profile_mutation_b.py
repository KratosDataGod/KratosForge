"""Kill tests for delta_profile.py (docs/quality/mutation/batch-667.md).

The modern profile and each table's one-feature choices allow reader version 3 and writer version 7,
and no higher, and a profile can't be changed once made. A table uses deletion vectors when its
setting says so, and V2 checkpoints when either its setting or its protocol's feature list says so.
Stand-in tables, so no Delta table is written.
"""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from fabric_desktop import delta_profile as dp


class _Table:
    def __init__(self, reader=1, writer=2, reader_features=None, writer_features=None, configuration=None):
        self._protocol = SimpleNamespace(min_reader_version=reader, min_writer_version=writer,
                                         reader_features=reader_features, writer_features=writer_features)
        self._metadata = SimpleNamespace(configuration=configuration or {})

    def protocol(self):
        return self._protocol

    def metadata(self):
        return self._metadata


PROFILES = [dp.MODERN, dp.DELETION_VECTORS_ONLY, dp.COLUMN_MAPPING_ONLY]


@pytest.mark.parametrize("p", PROFILES, ids=lambda p: p.name)
def test_reader_3_and_writer_7_are_inside_and_one_more_is_outside(p):
    assert (p.max_reader, p.max_writer) == (3, 7)
    assert dp.problems(_Table(reader=3, writer=7, reader_features=[], writer_features=[]), p) == []
    assert "reader version 4 > 3" in dp.problems(_Table(reader=4, writer=7, reader_features=[], writer_features=[]), p)
    assert "writer version 8 > 7" in dp.problems(_Table(reader=3, writer=8, reader_features=[], writer_features=[]), p)


def test_deletion_vectors_are_used_when_the_setting_says_so():
    assert dp.features_used(_Table(configuration={"delta.enableDeletionVectors": "true"})) == [dp.DELETION_VECTORS]
    assert dp.features_used(_Table(configuration={"delta.enableDeletionVectors": "false"})) == []
    assert dp.features_used(_Table()) == []


def test_v2_checkpoints_are_used_when_the_setting_or_the_protocol_says_so():
    assert dp.features_used(_Table(configuration={"delta.checkpointPolicy": "v2"})) == [dp.V2_CHECKPOINTS]
    assert dp.features_used(_Table(reader=3, writer=7, reader_features=["v2Checkpoint"],
                                   writer_features=["v2Checkpoint"])) == [dp.V2_CHECKPOINTS]
    assert dp.features_used(_Table(configuration={"delta.checkpointPolicy": "classic"})) == []


def test_a_profile_cannot_be_changed_once_made():
    import dataclasses
    with pytest.raises(dataclasses.FrozenInstanceError):
        dp.MODERN.max_reader = 4  # type: ignore[misc]
    assert dp.MODERN.max_reader == 3
