#!/usr/bin/env bash
# Preflight a merge batch (WR-688): main as it is now, with each pull request's head merged in the order
# given, pushed to preflight/<main>-<numbers>-at-<time>. ci.yml runs its full suite on that branch (compat included)
# and publishes nothing, so a batch whose pull requests passed alone but clash together fails here, not on
# main. Merge the batch when that run is green on the same main; if main has moved since (anything but
# docs), preflight again.
#
#   bash .github/scripts/preflight.sh 3881 3886 ...
#
# Run it from a clone with push access and gh signed in; a push from inside a workflow wouldn't start CI.
# PREFLIGHT_PREFIX=claude/<name>-preflight-batch- pushes under an agent's own branch prefix instead.
# Each run's branch ends in the time, so running a batch again never needs a force push.
# It works in a temporary worktree, so your own checkout is left as it is. Each pull request must be open
# and from this repository: a fork's code never runs in a push build. Branches older than 3 days are
# deleted by preflight-cleanup.yml. PREFLIGHT_DRY_RUN=1 builds the merge and stops before the push.
set -euo pipefail
repo="${GITHUB_REPOSITORY:-KratosDataGod/KratosForge}"
prefix="${PREFLIGHT_PREFIX:-preflight/}"
die() { echo "preflight: $*" >&2; exit 1; }
[[ "$prefix" == preflight/ || "$prefix" =~ ^claude/[A-Za-z0-9._/-]*-preflight-batch-$ && "$prefix" != *..* ]] ||
  die "PREFLIGHT_PREFIX must be preflight/ or claude/<name>-preflight-batch- (the branches ci.yml runs on)"
[ "$#" -ge 1 ] || die "usage: preflight.sh PR [PR...]"
for n in "$@"; do [[ "$n" =~ ^[1-9][0-9]{0,6}$ ]] || die "'$n' isn't a pull request number"; done
[ "$(printf '%s\n' "$@" | sort -u | wc -l)" -eq "$#" ] || die "a pull request is listed twice"

git fetch --quiet origin main
main=$(git rev-parse origin/main)
work=$(mktemp -d)
trap 'git worktree remove --force "$work" >/dev/null 2>&1 || true; rm -rf "$work"' EXIT
git worktree add --quiet --detach "$work" "$main"
heads=()
for n in "$@"; do
  read -r state from ref sha < <(gh api "repos/$repo/pulls/$n" --jq '[.state, (.head.repo.full_name // "a deleted fork"), .head.ref, .head.sha] | map(gsub("\\s"; "_")) | @tsv')
  [ -n "${sha:-}" ] || die "couldn't read #$n from GitHub"
  [ "$state" = open ] || die "#$n is $state"
  [ "$from" = "$repo" ] || die "#$n comes from $from, not $repo; a fork's code never runs in a push build"
  git -C "$work" fetch --quiet origin "refs/heads/$ref"
  [ "$(git -C "$work" rev-parse FETCH_HEAD)" = "$sha" ] || die "#$n's branch $ref has moved since GitHub read its head $sha; run it again"
  if ! git -C "$work" -c user.name="Preflight" -c user.email="preflight@users.noreply.github.com" \
      merge --quiet --no-ff --no-edit -m "Preflight: merge #$n ($sha)" "$sha"; then
    git -C "$work" merge --abort || true
    die "#$n doesn't merge cleanly onto main ${main:0:9} plus the pull requests before it"
  fi
  heads+=("#$n $sha")
done
stamp=$(date -u +%Y%m%d%H%M%S)
branch="$prefix${main:0:9}-$(IFS=-; echo "$*")-at-$stamp"
[ "${#branch}" -le 200 ] || branch="$prefix${main:0:9}-$1-and-$(($# - 1))-more-at-$stamp"
echo "main ${main:0:9}, then:"
printf '  %s\n' "${heads[@]}"
if [ "${PREFLIGHT_DRY_RUN:-}" = 1 ]; then
  echo "Dry run: would push $(git -C "$work" rev-parse --short HEAD) to $branch"
  exit 0
fi
git -C "$work" push --quiet origin "HEAD:refs/heads/$branch"
echo "Pushed $branch ($(git -C "$work" rev-parse --short HEAD)). Its CI run is named 'Preflight $branch'."
