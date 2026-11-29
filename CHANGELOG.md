# Changelog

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
