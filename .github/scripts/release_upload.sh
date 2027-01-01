#!/usr/bin/env bash
# Uploads files to a GitHub release, one at a time, retrying each: release_upload.sh TAG FILE...
# `gh release upload --clobber` deletes a release's file before it uploads the new one, so an upload that
# fails part way (GitHub answered HTTP 500 once) leaves the release without that file: Preview's "latest"
# then had no kratosforge.exe or engine until the next merge published (WR-1000). Each file is tried up to
# 3 times, RETRY_PAUSE seconds apart (15 unless set), and the script fails if one still won't upload.
set -euo pipefail

if [ $# -lt 2 ]; then
  echo "usage: release_upload.sh TAG FILE..." >&2
  exit 2
fi
tag=$1
shift
pause=${RETRY_PAUSE:-15}
[[ "$pause" =~ ^[0-9]+$ ]] || { echo "RETRY_PAUSE must be a whole number of seconds" >&2; exit 2; }

for file in "$@"; do
  for try in 1 2 3; do
    if gh release upload "$tag" "$file" --clobber; then
      break
    fi
    if [ "$try" -eq 3 ]; then
      echo "::error::Couldn't upload $file to the $tag release after 3 tries; it may be missing there now. Re-run this job."
      exit 1
    fi
    echo "Uploading $file to $tag failed (try $try of 3); trying again in $((pause * try)) s."
    sleep $((pause * try))
  done
done
