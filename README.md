# Universal MCP Agent

A worker you (or another AI) can plug in and use. It can think with almost any AI model, use a browser, work with files, and put finished work in a pickup outbox. It will not send, post, pay, sign, go live, or take a paid job until you press **Approve**.

See [CHANGELOG.md](CHANGELOG.md) for what has been built, and [ROADMAP.md](ROADMAP.md) for later work.

## What works now

- Talk to it in a simple web dashboard
- Swap the brain with one setting (`LLM_MODEL`). The default is a free Gemini model
- Other AIs can command it with an API key (up to two at a time)
- Other AIs can also add it as an MCP tool
- A live log of every tool it uses
- An approval queue, including when another AI asked it to do something sensitive
- A pickup outbox for finished files
- A **Take over browser** button that pauses the agent until you give the browser back
- A written record of actions, with secrets removed
- A truth rule: it only reports what it actually did, and it says when something failed
- It tries to understand typos. If something is really unclear, it asks one short question
- A second-opinion tool that asks a second model
- Multi-AI conversations with a real log of each model's words
- Optional email notices (SMTP) when something lands in the outbox or needs approval
- An encrypted password vault (Fernet, master passphrase)
- PDF read, fill, create, merge, split, and print through CUPS
- Cursive or uploaded e-signatures stamped on a PDF only after you approve
- Flash drive read and write for mounted USB drives
- Two persistent Chrome screens with tabs, saved sign-ins, and unpacked extensions
- Helpers for YouTube, YouTube Music, TikTok, and Facebook/Marketplace (posts and uploads wait for approval)
- A video maker that joins moving clips with ffmpeg and can add a music bed (not a slideshow)
- Make a picture from a text description (OpenRouter image model, saved to the outbox)
- Voice input in the dashboard through the browser's speech-to-text
- Gmail drafts (OAuth; off until connected). Drafts are not sent automatically
- Publish a folder to GitHub Pages after approval (`gh` or `GITHUB_TOKEN`)
- A low-data URL watch list, Google Trends (and optional YouTube popular videos)
- Private patent search (USPTO / Google Patents)
- Undo/rewind for files the agent overwrites, and self-repair that restarts a failed MCP tool once
- A morning report, an always-on service mode, and a free GitHub Actions daily wake-up
- Camera record, livestream after approval, and a visitor live chat (off until a token is set)
- A paid/tech job finder that drafts applications (accepting a job waits for approval), with an SSDI notice on the dashboard
- Calls and texts through your own phone via a free bridge app (Twilio is optional and off)
- Kraken cash/crypto tracking (read-only by default; trades wait for approval)
- Grant and funding search on Grants.gov, with application drafts written to the outbox

## One-time setup (GitHub Codespaces)

1. Open this repository in a GitHub Codespace. It will install Python, Node, and the browser tool for you.
2. Get a free Gemini key at [Google AI Studio](https://aistudio.google.com/apikey).
3. In the Codespace, open **Settings → Secrets**, or the Codespaces secrets for this repo, and add:
   - `GEMINI_API_KEY` — the key you just created
   - `DASHBOARD_TOKEN` — any long random password you invent, used to open the dashboard
   - `WORKER_API_KEYS` — optional. One or two long random keys, separated by a comma, for other AIs
   - Optional later: `SMTP_HOST`, `SMTP_FROM`, and `NOTICE_EMAIL` for email notices; `VAULT_PASSPHRASE` to unlock the vault at startup
4. Restart the Codespace so the secrets show up, then run this one command:

```bash
./start.sh
```

5. Open the forwarded port **8080** and paste your dashboard token.

You can also copy `.env.example` to `.env` and fill it in if you are running on your own computer instead of Codespaces.

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
# put your keys in .env, then:
./start.sh
```

If `DASHBOARD_TOKEN` is missing, the agent prints a one-run token in the terminal when it starts. Use that to log in.

## Let another AI use this as a tool

**Option A — API key (easy hookup)**

Give the other AI this address and one worker key:

```
POST /v1/command
Authorization: Bearer YOUR_WORKER_KEY
Content-Type: application/json

{"prompt": "Write a short summary of the workspace files and put it in the outbox."}
```

You can have at most two worker keys active. To turn a key off, use the dashboard revoke call:

```
POST /api/keys/revoke
{"key": "the-key-to-turn-off"}
```

**Option B — MCP**

In the other AI's MCP settings, add:

```json
{
  "mcpServers": {
    "universal-mcp-agent": {
      "command": "python",
      "args": ["-m", "universal_mcp_agent", "mcp"],
      "cwd": "/path/to/universal-mcp-agent"
    }
  }
}
```

The tools it gets are `run_task`, `get_task`, `list_outbox`, and `status`. Sensitive work still waits for your approval on the dashboard.

## Daily routine (GitHub Actions, free)

A workflow at `.github/workflows/routine.yml` can run every morning at 8 AM Eastern (America/New_York). Until you set the `ROUTINE_ENABLED` repository secret to `true`, the job prints that it is off and does nothing else (it does not even install packages).

When you are ready:

1. Settings → Secrets and variables → Actions → New repository secret.
2. Add `ROUTINE_ENABLED` with the value `true`.
3. Optional: `ROUTINE_WEBHOOK_URL` (your running agent's `https://.../api/routine`) and `ROUTINE_WEBHOOK_TOKEN` (or reuse `DASHBOARD_TOKEN`) so the workflow wakes that process. If those are omitted, the job runs the morning report, watch list, and trends inside the Actions runner itself.
4. Optional: `YOUTUBE_API_KEY` for popular-video trend lines.

You can also run `python -m universal_mcp_agent routine` on your own computer; it exits 0 and does no work when `ROUTINE_ENABLED` is unset. To keep the dashboard running in the background, use `./start.sh service` or the sample unit in `deploy/universal-mcp-agent.service`.

## Changing the brain

Set `LLM_MODEL` to any [LiteLLM](https://docs.litellm.ai/docs/providers) model string, or pick one in the dashboard. Examples:

- `gemini/gemini-2.5-flash` (default, free key)
- `openai/gpt-4o-mini` (needs `OPENAI_API_KEY`)
- `anthropic/claude-sonnet-4-5` (needs `ANTHROPIC_API_KEY`)
- `xai/grok-4-fast` (needs `XAI_API_KEY`)

Pictures use `IMAGE_MODEL` (default `openrouter/google/gemini-2.5-flash-image`, needs `OPENROUTER_API_KEY`). Set it to any OpenRouter image model.

## What always needs your OK

These wait in the approval queue, even if another AI asked for them:

- Send a message, email, or text under your name
- Post or publish
- Pay or buy
- Move cash or crypto
- Sign a document
- Go live on camera
- Accept a paid job

The rules live in `approval_policy.yaml`. You can edit that file.

## Tests

```bash
source .venv/bin/activate
pytest
```

The tests use a fake model and fake tools. They do not need an API key and they do not talk to the internet.

## Honest limits of this first version

The browser and file tools need Node.js, because they start through `mcp_servers.json`. If one of those tools fails to start, the dashboard will say so and the rest of the agent still runs.

See [CHANGELOG.md](CHANGELOG.md) for what has been built so far, and [ROADMAP.md](ROADMAP.md) for anything still later.

Email notices stay off until SMTP settings are filled in. Printing needs CUPS (`lp`) on the computer. The vault stays locked until you unlock it with a passphrase. The two Chrome screens use a persistent profile (sign in once, it stays). Voice input uses the browser's own speech-to-text and needs a microphone permission in Chrome. Free Pexels stock clips stay off until `PEXELS_API_KEY` is set. Gmail drafts stay off until you add `data/gmail-client.json` and finish sign-in. GitHub Pages publishing stays off until `gh` or `GITHUB_TOKEN` is available. Live chat stays off until `LIVE_CHAT_TOKEN` is set. YouTube popular videos stay off until `YOUTUBE_API_KEY` is set. The GitHub Actions routine stays off until `ROUTINE_ENABLED` is set. Going live on camera also needs a stream URL you own (`CAMERA_STREAM_URL`) after you approve it. The phone bridge stays off until you pair a phone (see [docs/PHONE_BRIDGE.md](docs/PHONE_BRIDGE.md)). Kraken tracking stays off until API keys are set, and trades also need `KRAKEN_ALLOW_TRADES=true`.

Money this agent helps you earn can count as income. If you receive disability or other benefits, talk to your benefits helper before the first payment lands.
