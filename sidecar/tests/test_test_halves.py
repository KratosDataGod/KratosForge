"""The parts of the engine suite in CI (.github/scripts/test_halves.py, WR-964): balanced by each file's time,
always the same for the same timings, and never missing or repeating a file, whatever the timings say."""

from __future__ import annotations

import importlib.util
import json
import math
import random
from pathlib import Path
from types import ModuleType

import pytest

ROOT = Path(__file__).resolve().parents[2]
TESTS = Path(__file__).resolve().parent


def _module() -> ModuleType:
    spec = importlib.util.spec_from_file_location("test_halves", ROOT / ".github" / "scripts" / "test_halves.py")
    module = importlib.util.module_from_spec(spec)  # type: ignore[arg-type]
    spec.loader.exec_module(module)  # type: ignore[union-attr]
    return module


halves = _module()
FILES = [f"test_{i:03}.py" for i in range(40)]
ODD = {"test_000.py": "12", "test_001.py": -3, "test_002.py": math.nan, "test_003.py": math.inf,
       "test_004.py": True, "test_005.py": None, "test_006.py": [1], "not_here.py": 99.0}


def _every_file_once(parts: list[list[str]], files: list[str]) -> None:
    together = [name for part in parts for name in part]
    assert sorted(together) == sorted(set(files)), "a file is missing or in two parts"


@pytest.mark.parametrize("parts", [1, 2, 3, 4])
@pytest.mark.parametrize("timings", [
    {},
    {name: float(i) for i, name in enumerate(FILES)},
    {name: 5.0 for name in FILES[:10]},  # new files have no timing yet
    ODD,
    {**ODD, **{name: 1.0 for name in FILES[20:]}},
])
def test_every_file_is_in_exactly_one_part(parts, timings):
    _every_file_once(halves.split(FILES, timings, parts), FILES)


def test_the_parts_are_the_same_for_the_same_files_and_timings():
    timings = {name: float((i * 7) % 11) for i, name in enumerate(FILES)}  # ties included
    first = halves.split(FILES, timings, 2)
    shuffled = FILES[:]
    for seed in range(5):
        random.Random(seed).shuffle(shuffled)
        assert halves.split(shuffled + shuffled[:3], dict(reversed(timings.items())), 2) == first


def test_with_no_usable_timing_the_parts_are_every_nth_file_by_name():
    by_name = [FILES[0::2], FILES[1::2]]  # what ci.yml's awk gave before (NR - I) % N == 0
    assert halves.split(FILES, {}, 2) == by_name
    assert halves.split(FILES, ODD, 2) == by_name  # a bad value is a missing one, never a dropped file


def test_the_slowest_files_are_spread_over_the_parts():
    timings = {name: 1.0 for name in FILES}
    timings |= {"test_000.py": 100.0, "test_002.py": 90.0, "test_004.py": 80.0}  # all in part 1 by name
    loads = [sum(timings[n] for n in part) for part in halves.split(FILES, timings, 2)]
    assert max(loads) - min(loads) <= max(timings.values()), loads


def test_timed_files_are_placed_largest_first_into_the_lightest_part():
    # Largest first: d(10)->1, c(9)->2, b(8)->2 (9 < 10), a(1)->1.
    # Name order, smallest first and every-second-file all give [a, c], [b, d].
    timings = {"test_a.py": 1.0, "test_b.py": 8.0, "test_c.py": 9.0, "test_d.py": 10.0}
    assert halves.split(list(timings), timings, 2) == [["test_a.py", "test_d.py"], ["test_b.py", "test_c.py"]]


def test_a_missing_or_unreadable_timings_file_reads_as_no_timings(tmp_path):
    bad = tmp_path / "t.json"
    assert halves.load(tmp_path / "missing.json") == {}
    for text in ("{", "[]", '{"seconds": [1]}', '"x"', ""):
        bad.write_text(text, encoding="utf-8")
        assert halves.load(bad) == {}, text
    bad.write_text('{"seconds": {"test_a.py": 2.5}}', encoding="utf-8")
    assert halves.load(bad) == {"test_a.py": 2.5}


def test_the_part_lists_the_real_test_files(tmp_path):
    files = sorted(p.name for p in TESTS.glob("test_*.py"))
    timings = ROOT / ".github" / "test-timings.json"
    prefix = TESTS.as_posix() + "/"
    one, two = (halves.part_files(p, timings, TESTS) for p in ("1/2", "2/2"))
    assert all(f.startswith(prefix + "test_") for f in one + two)
    _every_file_once([[f.removeprefix(prefix) for f in one], [f.removeprefix(prefix) for f in two]], files)
    with pytest.raises(SystemExit):
        halves.part_files("3/2", timings, TESTS)


def test_the_committed_timings_are_usable_and_name_test_files():
    seconds = halves.load(ROOT / ".github" / "test-timings.json")
    assert seconds and all(halves.usable(v) for v in seconds.values())
    assert all(name.startswith("test_") and name.endswith(".py") for name in seconds)


def test_timings_come_from_junit_per_file(tmp_path):
    junit = tmp_path / "junit.xml"
    junit.write_text("""<testsuites><testsuite>
      <testcase classname="tests.test_a" name="t1" time="1.25"/>
      <testcase classname="tests.test_a.TestThing" name="t2" time="2.5"/>
      <testcase classname="tests.test_b" name="t3" time="0.4"/>
      <testcase classname="conftest" name="odd" time="9"/>
    </testsuite></testsuites>""", encoding="utf-8")
    assert halves.from_junit([junit]) == {"test_a.py": 3.8, "test_b.py": 0.4}
    out = tmp_path / "timings.json"
    assert halves.main(["--from-junit", str(out), str(junit)]) == 0
    assert json.loads(out.read_text(encoding="utf-8")) == {"seconds": {"test_a.py": 3.8, "test_b.py": 0.4}}


def test_ci_picks_each_part_with_this_script():
    ci = (ROOT / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")
    assert "test_halves.py \"$PART\" ../.github/test-timings.json tests" in ci
    assert "(NR - i) % n == 0" not in ci.split("sidecar-compat:")[0]
