"""Kill tests for publish.py (docs/quality/mutation/batch-798.md).

When Fabric can't say whether a lakehouse has schemas, the refusal names the lakehouse, or says
"the lakehouse" when the list gave it no name. Fabric is a stand-in; nothing is written.
"""

from __future__ import annotations

import pytest

from fabric_desktop import publish as P


class _Down:
    def get_lakehouse(self, workspace_id, lakehouse_id):
        raise ConnectionError("no route to Fabric")


def test_a_failed_schema_lookup_names_the_lakehouse():
    with pytest.raises(RuntimeError, match=r"^Couldn't ask Fabric whether LH_Sales uses schemas"):
        P._has_schemas(_Down(), "ws1", {"id": "lh1", "displayName": "LH_Sales"})


def test_a_failed_schema_lookup_without_a_name_says_the_lakehouse():
    with pytest.raises(RuntimeError, match=r"^Couldn't ask Fabric whether the lakehouse uses schemas"):
        P._has_schemas(_Down(), "ws1", {"id": "lh1"})
