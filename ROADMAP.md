# Roadmap

This file lists features that were asked for and are not in the first working core. The core already has the brain, tools, worker hookup, outbox, dashboard, approval gate, action log, truth rule, typo-tolerant listening, and a second-opinion tool.

## Next rounds

- **Cursive signature.** Save one signature the owner likes, then place it on PDFs and forms after they approve.
- **Paid jobs, switched on.** Find and do paid tech work (build apps, fix websites, set up tools) and keep the steps simple. Accepting a job or taking payment still needs approval. Any pay may count as income and can affect disability benefits, so the owner should tell their benefits helper before the first payment.
- **Talk back and forth with other AIs.** Hold a real conversation with Gemini, Grok, ChatGPT, Claude, or a free model. Let them check each other and keep a written record of what each one actually said. The `second_opinion` tool in the core is the first slice of this.
- **Live phone and buyer email.** Hold live phone calls and answer buyers by voice and email. Real phone numbers need a service such as Twilio (about a dollar a month plus a few cents a minute). Ask the owner before turning this on.
- **Cash, crypto, and funding search.** Track cash and crypto, connect a Kraken account, and hunt grants, inventor programs, and pitch contests, then fill out the applications. Every transfer, trade, or spend waits for approval.
- **Files in and out.** Read, upload, and send files beyond the workspace folder, including email attachments.
- **Live chat with people.** Talk with buyers or others in a live chat, not only in the dashboard.
- **Camera.** Record or go live. Going live always needs approval.
- **Alerts when you are away.** Email or phone ping when something is waiting in the approval queue or a file lands in the outbox.
- **Flash drive.** Read and save files on a USB drive plugged into the computer.
- **Any app.** Drive YouTube Music, Facebook, and other sites in the browser (the Playwright tool in the core is the start). Later, also operate installed desktop apps.
- **Keep running without being opened.** Run as a background service so an AI can use it even when the owner is not looking at the dashboard.
- **More than two AIs, using tabs.** The core allows two API controllers. Extra work can already go through more browser tabs. A later round can add more controllers if the owner wants that.

## Rules that stay in every later round

- Do not lie. Only report what was actually done or seen.
- Sends, posts, payments, signatures, livestreams, and paid jobs wait for the owner, including when an AI issued the command.
- API keys can be revoked at any time.
- No secrets belong in git.
