#!/usr/bin/env bash
# The engine tests again on other versions of three packages pyproject allows, run from sidecar/ after
# the pinned install (ci.yml's sidecar-compat job, and compat-nightly.yml):
#   sqlglot  the SQL tests on the oldest and newest sqlglot of pyproject's range (#1252)
#   duckdb   the whole engine suite on the next DuckDB major (#1341)
#   deltalake  the whole engine suite on the newest deltalake pyproject allows (WR-185)
# Each sqlglot version goes into its own folder ahead of the pinned one on PYTHONPATH; the next DuckDB and
# the newer deltalake are installed over the pinned ones. Nothing else changes.
# Results also go to $RUNNER_TEMP/junit-*.xml, where failed_tests.py names the failures. A worker that
# dies stops the run (--max-worker-restart 0; ci.yml's sidecar job says why).
set -euo pipefail
case "${1:-}" in
  sqlglot)
    for v in $(python tests/test_sqlglot_version.py); do
      python -m pip install --quiet --no-deps --target "$RUNNER_TEMP/sqlglot-$v" "sqlglot==$v"
      PYTHONPATH="$RUNNER_TEMP/sqlglot-$v:$PWD" python -m pytest -q -n auto --dist loadfile --max-worker-restart 0 -p no:cacheprovider \
        -k "sql or spark or sqlglot or ossie or databricks or tsql or snowflake" \
        --junitxml "$RUNNER_TEMP/junit-sqlglot-$v.xml"
    done
    ;;
  duckdb)
    # Installed over the pinned one, not put on PYTHONPATH: a learner's exercise runs in a process that
    # gets none of the engine's environment (academy/sandbox.py), so it only ever saw the pinned DuckDB.
    v=$(python tests/test_duckdb_version.py)
    python -m pip install --quiet --no-deps --only-binary=:all: --force-reinstall "duckdb==$v"
    # The run below is only worth its name if it imports that DuckDB.
    python -c "import duckdb, sys; sys.exit(0 if duckdb.__version__ == '$v' else f'duckdb {duckdb.__version__}, not $v')"
    python -m pytest -q -n auto --dist loadfile --max-worker-restart 0 -p no:cacheprovider \
      --junitxml "$RUNNER_TEMP/junit-duckdb-$v.xml"
    ;;
  deltalake)
    # Installed over the pinned one, as DuckDB is (a learner's Delta exercise imports it in its own
    # process), and put back after, so a DuckDB run that follows in the same job (compat-nightly.yml)
    # still has the pinned deltalake. 1.7 has the same dependencies as the pin.
    v=$(python tests/test_deltalake_version.py)
    pinned=$(python -c "import deltalake; print(deltalake.__version__)")
    trap 'python -m pip install --quiet --no-deps --only-binary=:all: --force-reinstall "deltalake==$pinned"' EXIT
    python -m pip install --quiet --no-deps --only-binary=:all: --force-reinstall "deltalake==$v"
    python -c "import deltalake, sys; sys.exit(0 if deltalake.__version__ == '$v' else f'deltalake {deltalake.__version__}, not $v')"
    python -m pytest -q -n auto --dist loadfile --max-worker-restart 0 -p no:cacheprovider \
      --junitxml "$RUNNER_TEMP/junit-deltalake-$v.xml"
    ;;
  *)
    echo "usage: compat_tests.sh sqlglot|duckdb|deltalake" >&2
    exit 2
    ;;
esac
