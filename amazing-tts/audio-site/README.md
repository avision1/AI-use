# Novel Audio

Run `python3 audio-site/local.py` and open http://127.0.0.1:8771 to browse completed Proofread recordings on the existing mounted Drive. For just local files use `python3 audio-site/server.py` on port 8770.

## Cloud Shell release

Upload novel-links.zip to Cloud Shell. Run these commands from your home directory.

```
unzip -o novel-links.zip -d novel-links
bash novel-links/audio-site/deploy.sh
python3 novel-links/scripts/novel_noindex.py
```

The first script uses the ROOT_FOLDER_ID literal from ~/web-service/main.py and the US website runtime service account. It deploys novel-audio to novelreader-498904 in us-central1. A 503 during verification means the library is unavailable. Check Drive sharing with the reader account. No OAuth client or credential files are needed.

Anyone with the link can browse book folder names with published audio and play or copy the recordings. Never put private recordings in this layout. The service matches NovelScraper/BOOK/audio/amazingtts-{cast,narrator}-{chapter-N,book}-<16 lowercase hex>.m4b. It caches the catalog for two minutes. It serves no SQLite, raw text or general Drive download endpoint. Playback passes through Cloud Run and uses byte ranges. Compute, network, builds and storage can cost money. Listening positions stay in each browser.

The second script extracts each application with Cloud Shell Docker and uses regional Cloud Build to layer a Flask response header onto the three running reader/API images individually. It preserves dependencies and regional versions. It requires standard buildpack /workspace/main.py, a single latest traffic target and a matching source-deploy image. It stages each change on a tagged URL, checks the header, then promotes it. Check results per service. If staging fails, the live revision stays in place but traffic can be pinned. Review the printed rollback command. Reapply the header to future reader source deployments. No genealogy services are targeted.

All four applications send X-Robots-Tag noindex after successful rollout. This asks compliant search engines to omit the pages on recrawl. It does not restrict access. Keep crawling allowed.
