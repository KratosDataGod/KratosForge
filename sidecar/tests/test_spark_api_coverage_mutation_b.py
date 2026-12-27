"""Kill tests for spark_api_coverage.py (docs/quality/mutation/batch-673.md).

A method is "not checked", with no note, when it has no examples, or when Spark's own results for
them vary or stop. Nothing is run then: the kernel is never touched.
"""

from __future__ import annotations

import pytest

from fabric_desktop import spark_api_coverage as sac


class _NoKernel:
    """A kernel that fails the test if anything is run on it."""

    namespace: dict = {}

    def run(self, code):  # pragma: no cover - reaching it is the failure
        raise AssertionError(f"ran {code!r}")


def _method(**extra):
    return {"class": "DataFrame", "name": "kfNoSuchMethod", **extra}


def test_a_method_with_no_examples_is_not_checked():
    assert sac.check(_method(), _NoKernel()) == ("not checked", "")
    assert sac.check(_method(examples=[]), _NoKernel()) == ("not checked", "")


@pytest.mark.parametrize("flag", ["varying", "spark_error"])
def test_a_method_whose_spark_results_vary_or_stop_is_not_checked(flag):
    method = _method(examples=[{"source": "1 + 1", "outcome": {"value": 2}}], **{flag: True})
    assert sac.check(method, _NoKernel()) == ("not checked", "")
