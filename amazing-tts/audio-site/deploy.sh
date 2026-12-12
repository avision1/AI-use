#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
flags=(--project=novelreader-498904 --region=us-central1)
root=$(python3 - <<'PY'
from pathlib import Path
import ast, re
tree = ast.parse((Path.home() / "web-service/main.py").read_text())
value, = [ast.literal_eval(node.value) for node in tree.body if isinstance(node, ast.Assign)
          and any(getattr(t, "id", "") == "ROOT_FOLDER_ID" for t in node.targets)]
if not re.fullmatch("[a-zA-Z0-9_-]+", value):
    raise ValueError("Check ROOT_FOLDER_ID")
print(value)
PY
)
account=$(gcloud run services describe novel-website "${flags[@]}" --format='value(spec.template.spec.serviceAccountName)')
test -n "$account"
gcloud run deploy novel-audio "${flags[@]}" --source=. --allow-unauthenticated \
  --service-account="$account" --update-env-vars="READER_ROOT=$root" \
  --min-instances=0 --max-instances=1 --cpu=1 --memory=256Mi --cpu-throttling
url=$(gcloud run services describe novel-audio "${flags[@]}" --format='value(status.url)')
echo "$url"
curl -fsS -D - "$url/library.json" -o /dev/null | grep -i '^x-robots-tag:.*noindex'
