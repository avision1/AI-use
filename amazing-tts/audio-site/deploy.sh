#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
flags=(--project=novelreader-498904 --region=us-central1)
if [[ $# == 0 ]]; then
  gcloud run deploy novel-audio "${flags[@]}" --source=. --allow-unauthenticated \
    --min-instances=0 --max-instances=1 --cpu=1 --memory=256Mi --cpu-throttling
else
  [[ "$1" == *.apps.googleusercontent.com ]] || { echo "Expected a web client ID"; exit 1; }
  gcloud run services update novel-audio "${flags[@]}" --update-env-vars="GOOGLE_CLIENT_ID=$1"
fi
gcloud run services describe novel-audio "${flags[@]}" --format='value(status.url)'
