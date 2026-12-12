# Novel Audio

Run `python3 audio-site/local.py` and open http://127.0.0.1:8771 to browse completed Proofread recordings on the existing mounted Drive without OAuth setup. This local-only helper stays out of the Cloud Run image.

Run `python3 audio-site/server.py` from the checkout and open http://127.0.0.1:8770.
**Open audio files** plays local M4B, M4A or MP3 files without a Google account.
Choose recordings from one novel at a time for local chapter ordering.

## Separate US service

The public service serves player assets and a public OAuth client ID only. It has no
reader routes, Drive proxy, service credentials or database connection. Each listener
authorizes their own Google account. Audio goes directly from Drive to their browser.
Use the small site ZIP only. Never upload the project root or a credentials file.

1. Upload `novel-audio.zip` to Cloud Shell in your home directory and run
   `unzip novel-audio.zip -d novel-audio-release && bash novel-audio-release/audio-site/deploy.sh`.
   This builds a new public Cloud Run service named novel-audio in novelreader-498904,
   us-central1. Save its printed HTTPS URL. It scales to zero with a one-instance
   maximum. Builds, image storage and requests can incur charges.
2. In Google Auth Platform for novelreader-498904 configure branding and audience.
   For personal testing use External, Testing and add your Google account as a test user.
   Add the restricted scope `https://www.googleapis.com/auth/drive.readonly` under
   Data Access. It allows reading **all** Drive files accessible to that account.
   Only grant it if comfortable with that access. For broader publication review
   [Google's scope requirements](https://developers.google.com/workspace/drive/api/guides/api-specific-auth).
3. Under Clients create a Web application with the printed HTTPS origin under
   Authorized JavaScript origins (no path). Only the public client ID is needed.
   Run `bash novel-audio-release/audio-site/deploy.sh YOUR_ID.apps.googleusercontent.com`.
   For local testing optionally register http://localhost:8770 and run
   `GOOGLE_CLIENT_ID=YOUR_ID.apps.googleusercontent.com python3 audio-site/server.py`.
4. Open the service URL, choose Connect Drive, then Sign in to Drive. Choose the
   account containing NovelScraper. Sign in again after token expiry or reload.
   The [browser token](https://developers.google.com/identity/oauth2/web/guides/use-token-model)
   stays in memory. Playback offsets stay in this browser profile. Use a private
   browser profile on shared devices.

## Library

Render in Proofread mode, wait for Drive sync, then reconnect. The site matches
`NovelScraper/<book>/audio/amazingtts-{cast,narrator}-{chapter-N,book}-<16 hex>.m4b`.
Keep novel folder names unique. Auto-next follows contiguous chapters in the
same voice mode and chooses the newest upload for duplicate chapter numbers.
A full export is one recording of the imported selection. Select individual
chapters for lower transfer and memory use. Each play downloads the selected
file in full before playback. Large exports can exceed mobile browser memory.
Local selection also works on synced files. The player never downloads SQLite.
