# GTA Highlight AI

A mobile-friendly starter web app for creating short vertical gameplay clips from YouTube links.

## Included
- Paste multiple YouTube links (one per line).
- Add links to a queue; jobs process one at a time.
- Three 30-second clips per link.
- 9:16 output at 720 x 1280, 30 FPS.
- Blue-tinted blurred background with the original gameplay centered.
- MP4 output with source audio.
- Browser stores a local copy of the visible queue.

## Important limitations
This starter version chooses three evenly spaced sections of each video. It does **not** yet use AI to rank or recognize the best gameplay moments. It does not create ZIP downloads yet.

The free Render plan is not suitable for unlimited video processing. The app keeps job state in server memory and generated files on the container filesystem, so a restart/redeploy can lose jobs and clips. Video downloads and FFmpeg rendering may also time out on free resources. Reliable production use needs persistent storage and a separate background worker/database.

Only process videos you own or have permission to use. Follow YouTube's Terms of Service and respect copyright.

## Upload to GitHub
1. Download and extract this ZIP.
2. Open your `GTA-Highlight-AI` repository.
3. Choose **Add file -> Upload files**.
4. Upload the contents of this folder (not the ZIP file itself).
5. Commit the changes to the `main` branch.

## Deploy on Render
1. Sign in to Render.
2. Choose **New -> Blueprint**.
3. Connect the GitHub repository.
4. Render detects `render.yaml`; review and deploy.
5. Open the generated service URL on Android Chrome.
6. In Chrome, use the menu and choose **Add to Home screen** for an app-like shortcut.

Render Blueprint documentation: https://render.com/docs/blueprint-spec


## Optional YouTube cookies (session-only)
The website has an optional Cookie Settings panel. Cookies are held in the browser's
`sessionStorage` for the current tab session and are sent over HTTPS with each job
submission. The backend writes them to a per-job temporary file with restricted
permissions, passes that file to yt-dlp, and deletes it after processing. Cookie text
is not written to GitHub, job records, or persistent app storage.

The Hide button only masks the text on screen; it is not authentication or a security
lock. This is a public website with no user login, so anyone can open it and submit
their own jobs. Do not treat this as a private or fully secured cookie vault. Use only
your own cookies, revoke any cookies previously shared publicly, and prefer direct
video upload when possible.
