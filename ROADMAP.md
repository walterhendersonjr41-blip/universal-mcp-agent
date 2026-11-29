# Roadmap

Features already shipped are listed in [CHANGELOG.md](CHANGELOG.md). This file is the remaining work.

## Next rounds

- **Cursive signature.** Done in Round A. Saved cursive or uploaded images can be stamped on a PDF after approval.
- **Paid jobs, switched on.** Done in Round D: public job search, auto-drafted applications, `accept_job` after approval, and an SSDI notice on the dashboard. The agent still does not auto-apply on third-party sites or take payment by itself.
- **Talk back and forth with other AIs.** Done in Round A (`ai_conversation` with a real per-model log).
- **Live phone and buyer email.** Done in Round D for calls and texts through the owner's phone (webhook or KDE Connect; Twilio optional and off). Email drafts were added in Round C. A live two-way voice conversation still depends on the phone app you pair.
- **Cash, crypto, and funding search.** Done in Round D: Kraken tracking (read-only by default, trades gated) and Grants.gov search with application drafts. Other funding sites and actual online submissions are still later.
- **Files in and out.** Read, upload, and send files beyond the workspace folder, including email attachments.
- **Live chat with people.** Done in Round C (`/live`, off until `LIVE_CHAT_TOKEN` is set).
- **Camera.** Done in Round C. Record is available when a camera device is present; going live always needs approval and a stream URL.
- **Alerts when you are away.** Email notices are done in Round A (SMTP, off until configured). Phone pings can use the Round D phone bridge after it is paired, and still wait for approval if they send a text.
- **Flash drive.** Done in Round A for mounted removable drives.
- **Any app.** Drive YouTube Music, Facebook, and other sites in the browser (the Playwright tool in the core is the start). Later, also operate installed desktop apps.
- **Keep running without being opened.** Done in Round C (`service` command, a systemd unit, and a GitHub Actions morning cron that stays off until a secret is set).
- **More than two AIs, using tabs.** The core allows two API controllers. Extra work can already go through more browser tabs. A later round can add more controllers if the owner wants that.

## Rules that stay in every later round

- Do not lie. Only report what was actually done or seen.
- Sends, posts, payments, signatures, livestreams, and paid jobs wait for the owner, including when an AI issued the command.
- API keys can be revoked at any time.
- No secrets belong in git.
