"""Mutation batch 682: availability.py. When a connection lacks one field the reason says the engine
needs "one"; when it lacks two it says "both", and the next step joins the two actions with the second
one starting in lower case."""

from __future__ import annotations

from fabric_desktop.availability import availability


def test_two_missing_fields_say_both_and_join_the_steps():
    a = availability("pyspark", {"platform": "fabric"}, "fabric")
    assert a["reason"] == ("The connection has no workspace and no lakehouse, and Fabric Spark (remote) needs "
                           "both to run a PySpark cell.")
    assert a["next_step"] == ("Pick the Fabric workspace in the connection and attach a lakehouse to this "
                              "notebook, then try again.")


def test_one_missing_field_says_one():
    a = availability("pyspark", {"platform": "fabric", "workspace": {"id": "ws-1"}}, "fabric")
    assert a["reason"] == ("The connection has no lakehouse, and Fabric Spark (remote) needs one to run a "
                           "PySpark cell.")
    a = availability("pyspark", {"platform": "fabric", "lakehouse_id": "lh-1"}, "fabric")
    assert a["reason"].startswith("The connection has no workspace, and ") and " needs one to " in a["reason"]
    assert a["next_step"] == "Pick the Fabric workspace in the connection, then try again."
