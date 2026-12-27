"""spark_udf.py: behavior that mutation batch 542 (a re-score with --kinds all) showed no test checked: the
pandas_udf kind read from type hints that are real types (no ``from __future__ import annotations`` here, on
purpose), and a numpy scalar going by its item() rather than the array path."""

import datetime as dt
from collections.abc import Iterator

import numpy as np
import pandas as pd

from fabric_desktop import spark_udf as U


def test_the_pandas_udf_kind_is_read_from_hints_that_are_real_types():
    def mean(v: pd.Series) -> float:
        return float(v.mean())

    def plus(v: pd.Series) -> pd.Series:
        return v + 1

    def batches(it: Iterator[pd.Series]) -> Iterator[pd.Series]:
        yield from it

    def frame(v: pd.Series) -> pd.DataFrame:
        return v.to_frame()

    assert U._pandas_kind(mean) == "aggregate"
    assert U._pandas_kind(plus) == "scalar"
    assert U._pandas_kind(batches) == "iterator"
    assert U._pandas_kind(frame) == "scalar"
    assert U._pandas_kind(lambda v: v) == "scalar"


def test_a_numpy_scalar_goes_by_its_item_and_only_an_array_by_the_array_path():
    ns = np.datetime64("2026-11-17T01:02:03.000004", "ns")
    # A scalar is what numpy's item() gives: whole nanoseconds for a datetime64[ns], a datetime in microseconds.
    assert U._plain(ns) == ns.item() == 1_794_877_323_000_004_000
    assert U._plain(np.datetime64("2026-11-17T01:02:03.000004", "us")) == dt.datetime(2026, 11, 17, 1, 2, 3, 4)
    assert U._plain(np.timedelta64(5, "ns")) == 5
    # An array of the same goes by the array path, in microseconds.
    assert U._plain(np.array([ns])) == [dt.datetime(2026, 11, 17, 1, 2, 3, 4)]
