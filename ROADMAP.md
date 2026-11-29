# Roadmap

Features already shipped are listed in [CHANGELOG.md](CHANGELOG.md). This file is the remaining work.

## Next rounds

- **Cursive signature.** Done in Round A. Saved cursive or uploaded images can be stamped on a PDF after approval.
- **Paid jobs, switched on.** Find and do paid tech work (build apps, fix websites, set up tools) and keep the steps simple. Accepting a job or taking payment still needs approval. Any pay may count as income and can affect disability benefits, so the owner should tell their benefits helper before the first payment.
- **Talk back and forth with other AIs.** Done in Round A (`ai_conversation` with a real per-model log).
- **Live phone and buyer email.** Calls and texts will go out through the owner's own phone with a free bridge app (Twilio stays an optional backup, off by default). Email drafts are already in Round C. Still later: the phone bridge itself.
- **Cash, crypto, and funding search.** Track cash and crypto, connect a Kraken account, and hunt grants, inventor programs, and pitch contests, then fill out the applications. Every transfer, trade, or spend waits for approval.
- **Files in and out.** Read, upload, and send files beyond the workspace folder, including email attachments.
- **Live chat with people.** Done in Round C (`/live`, off until `LIVE_CHAT_TOKEN` is set).
- **Camera.** Done in Round C. Record is available when a camera device is present; going live always needs approval and a stream URL.
- **Alerts when you are away.** Email notices are done in Round A (SMTP, off until configured). Phone pings are still later.
- **Flash drive.** Done in Round A for mounted removable drives.
- **Any app.** Drive YouTube Music, Facebook, and other sites in the browser (the Playwright tool in the core is the start). Later, also operate installed desktop apps.
- **Keep running without being opened.** Done in Round C (`service` command, a systemd unit, and a GitHub Actions morning cron that stays off until a secret is set).
- **More than two AIs, using tabs.** The core allows two API controllers. Extra work can already go through more browser tabs. A later round can add more controllers if the owner wants that.

## Rules that stay in every later round

- Do not lie. Only report what was actually done or seen.
- Sends, posts, payments, signatures, livestreams, and paid jobs wait for the owner, including when an AI issued the command.
- API keys can be revoked at any time.
- No secrets belong in git.
