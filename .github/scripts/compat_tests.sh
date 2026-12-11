#!/usr/bin/env bash
# The engine tests again on other versions of two packages pyproject allows, run from sidecar/ after
# the pinned install (ci.yml's sidecar-compat job, and compat-nightly.yml):
#   sqlglot [oldest|newest]  the SQL tests on the oldest and newest sqlglot of pyproject's range (#1252),
#                            or only one end
#   duckdb [I/N]             the whole engine suite on the next DuckDB major (#1341), or the I-th of N
#                            shares of its test files (every N-th file by name, from the I-th)
# With no second argument each runs all of it, as compat-nightly.yml does. ci.yml runs the parts as jobs of
# their own: whole, each lane took up to 83 minutes on a slow runner against the 90-minute limit.
# Each sqlglot version goes into its own folder ahead of the pinned one on PYTHONPATH; the next DuckDB is
# installed over the pinned one. Nothing else changes.
# Results also go to $RUNNER_TEMP/junit-*.xml, where failed_tests.py names the failures. A worker that
# dies stops the run (--max-worker-restart 0; ci.yml's sidecar job says why).
set -euo pipefail
case "${1:-}" in
  sqlglot)
    read -r oldest newest < <(python tests/test_sqlglot_version.py)
    case "${2:-}" in
      "") versions="$oldest $newest" ;;
      oldest) versions=$oldest ;;
      newest) versions=$newest ;;
      *) echo "usage: compat_tests.sh sqlglot [oldest|newest]" >&2; exit 2 ;;
    esac
    for v in $versions; do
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
    files=(tests)
    if [ -n "${2:-}" ]; then
      if ! [[ "$2" =~ ^([1-9][0-9]*)/([1-9][0-9]*)$ ]] || [ "${BASH_REMATCH[1]}" -gt "${BASH_REMATCH[2]}" ]; then
        echo "usage: compat_tests.sh duckdb [I/N], with 1 <= I <= N" >&2; exit 2
      fi
      mapfile -t files < <(LC_ALL=C ls tests/test_*.py | awk -v i="${BASH_REMATCH[1]}" -v n="${BASH_REMATCH[2]}" '(NR - i) % n == 0')
      echo "Share $2: ${#files[@]} test files"
    fi
    python -m pytest -q -n auto --dist loadfile --max-worker-restart 0 -p no:cacheprovider \
      --junitxml "$RUNNER_TEMP/junit-duckdb-$v${2:+-${2/\//-of-}}.xml" "${files[@]}"
    ;;
  *)
    echo "usage: compat_tests.sh sqlglot [oldest|newest] | duckdb [I/N]" >&2
    exit 2
    ;;
esac
