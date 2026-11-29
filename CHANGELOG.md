# Changelog

## Picture-making — 2026-11-29

- New `generate_image` tool: make a picture from a text description and save it to the outbox. Uses `IMAGE_MODEL` (default `openrouter/google/gemini-2.5-flash-image`) through LiteLLM; needs `OPENROUTER_API_KEY`. Tested with a fake model, no internet and no key.

## Round D — 2026-11-29

- Paid/tech job finder using the public Arbeitnow and Remotive APIs. Listings are saved, and applications are drafted to the outbox (not sent). `accept_job` waits for approval.
- An SSDI / disability-income notice is shown on the dashboard and included in job search, draft, and accept results.
- Phone calls and texts go out through the owner's own phone with a free bridge (HTTP webhook or KDE Connect). Pairing steps are in `docs/PHONE_BRIDGE.md`. Twilio is an optional paid backup and stays off by default. Every call or text still waits for approval.
- Kraken cash/crypto tracking through the official REST API. Read-only by default once keys are set. Trades also need `KRAKEN_ALLOW_TRADES=true` and approval.
- Grant and funding search on the free Grants.gov API, with application drafts written to the outbox (not submitted).

## Round C — 2026-11-29

- Gmail drafts through the official Gmail API (OAuth). Off until `data/gmail-client.json` is saved and `gmail_connect` is finished. Drafts are created, not sent.
- GitHub Pages publishing for a workspace folder, via `gh pages deploy`. Waits for approval. Off until `gh` or `GITHUB_TOKEN` is available.
- Low-data watch list using ETag / If-None-Match and a short Range GET, not full-page scrapes.
- Trend spotting from the public Google Trends RSS feed. YouTube most-popular stays off until `YOUTUBE_API_KEY` is set.
- Patent search through the free USPTO publications API, with a Google Patents fallback. Results are stored only in the private data folder.
- Undo/rewind snapshots before the agent overwrites a file (PDFs, signatures, and videos), with `rewind_undo` to restore.
- Self-repair: if an MCP tool returns an error, the agent restarts the MCP host once and retries.
- Night-shift morning report written to the outbox from real approvals, outbox items, action-log events, and the watch list.
- Always-on background run: `python -m universal_mcp_agent service`, plus a sample systemd unit in `deploy/`.
- Camera record and `camera_go_live` (livestream waits for approval and needs `CAMERA_STREAM_URL`).
- Visitor live chat at `/live`, off until `LIVE_CHAT_TOKEN` is set.
- Free GitHub Actions schedule in `.github/workflows/routine.yml`. It no-ops until the `ROUTINE_ENABLED` repository secret is set to true. Two UTC crons cover 8 AM America/New_York through daylight saving time.

## Round B — 2026-11-29

- Two persistent Chrome screens (a and b) with tabs, a saved profile for sign-ins, and unpacked extension install.
- Site helpers for YouTube, YouTube Music, TikTok, and Facebook/Marketplace. Posts and uploads wait for approval.
- Video maker using ffmpeg that joins moving clips, adds a pan, and will not accept a slideshow of stills. Optional Pexels stock clips stay off until a free API key is set.
- Music bed mixed under a video with ffmpeg.
- Voice input in the dashboard through the browser's own speech-to-text (Chrome).

## Round A — 2026-11-29

- Multi-AI back-and-forth conversations with a real JSONL log of what each model actually said. Failed models are recorded as errors, not invented replies.
- Email notices for new outbox files and pending approvals, using SMTP settings. Off until `SMTP_HOST`, `SMTP_FROM`, and `NOTICE_EMAIL` are set.
- Encrypted password vault using Fernet and a master passphrase. Secrets are not stored in plaintext and are redacted in the action log.
- PDF tools: read, create, fill fillable forms, merge, split, and print through CUPS (`lp`).
- Cursive e-signature using the bundled Dancing Script font, or an uploaded signature image, stamped onto a PDF only after approval.
- Flash drive detection from mounted removable devices, with read and write that stay on the drive.
- Printing through CUPS, with an honest message when no printer tools are installed.

## Core — 2026-11-29

- First working core: LiteLLM loop, MCP tools, worker API, dashboard, approval gate, outbox, tests.
