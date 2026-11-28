#!/usr/bin/env bash
# Write the release zip's size to .github/badges/size.json on main and push it.
# The README's download-size badge reads that file (shields.io can't read
# release-download URLs). Usage: update-size-badge.sh <zip> <tag>
# Run from a checkout whose `origin` can be pushed to (actions/checkout keeps
# the job token). Pushes made with the job token don't start other workflows.
set -euo pipefail

ZIP="$1"
TAG="$2"
FILE=".github/badges/size.json"

json=$(python3 - "$ZIP" <<'PY'
import json, os, sys
size = os.path.getsize(sys.argv[1])
msg = "%.1f KB" % (size / 1024) if size < 1024 * 1024 else "%.1f MB" % (size / 1024 / 1024)
print(json.dumps({"schemaVersion": 1, "label": "download", "message": msg, "color": "blue"}))
PY
)
echo "$json"

# The release job runs on the tag's commit; the file goes on the tip of main.
git fetch -q origin main
git checkout -q -B main origin/main
mkdir -p "$(dirname "$FILE")"
printf '%s' "$json" > "$FILE"
if git diff --quiet -- "$FILE" && git ls-files --error-unmatch "$FILE" > /dev/null 2>&1; then
    echo "Size unchanged, nothing to commit"
    exit 0
fi
git add "$FILE"
git -c user.name="github-actions[bot]" \
    -c user.email="41898282+github-actions[bot]@users.noreply.github.com" \
    commit -q -m "Download-size badge for ${TAG}"

# main may move while the release runs: rebase and retry a few times.
for attempt in 1 2 3; do
    if git push -q origin main; then
        echo "Pushed ${FILE}"
        exit 0
    fi
    echo "Push failed (attempt ${attempt}), rebasing on origin/main"
    git pull -q --rebase origin main
done
echo "Could not push ${FILE}"
exit 1
