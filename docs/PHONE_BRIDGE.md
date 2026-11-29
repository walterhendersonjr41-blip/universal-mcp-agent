# Phone bridge (use your own phone, free)

Calls and texts from this agent go out through **your own phone**, not a rented number. Every `send_text` or `place_call` still waits for your approval on the dashboard.

Twilio is an optional paid backup and stays **off** unless you turn it on on purpose.

## Option 1 — HTTP webhook (recommended, works on Android)

Pick a free app on the phone that can receive an HTTP request and then send an SMS or open the dialer. Common choices:

- [Tasker](https://tasker.joaoapps.com/) with an HTTP Autoremote / Tasker event, or a small local HTTP server plugin
- MacroDroid
- HTTP Request Shortcuts, or an SMS Gateway app that exposes a local or relay URL

1. In the app, create a scene or task:
   - When a POST arrives, read the JSON body.
   - If `action` is `send_text`, send an SMS to `to` with body `body`.
   - If `action` is `place_call`, open the phone dialer (or start a call) to `to`.
2. Give the endpoint a shared secret header or a long random path.
3. On the computer that runs the agent, set:

```
PHONE_BRIDGE_WEBHOOK_URL=https://your-phone-or-relay.example/bridge
PHONE_BRIDGE_WEBHOOK_TOKEN=a-long-random-string
PHONE_BRIDGE_BACKEND=webhook
```

The agent will POST:

```json
{"action": "send_text", "to": "+15551234567", "body": "Hello"}
{"action": "place_call", "to": "+15551234567"}
```

with `Authorization: Bearer <PHONE_BRIDGE_WEBHOOK_TOKEN>` when that token is set.

The phone and the computer do not have to be the same brand of app, as long as the URL accepts that JSON.

## Option 2 — KDE Connect (free, same Wi-Fi or trusted network)

1. Install [KDE Connect](https://kdeconnect.kde.org/) on the computer and on the phone.
2. Pair the devices and allow SMS permissions on the phone.
3. Confirm `kdeconnect-cli --list-devices` shows the phone as reachable.
4. Optional: set `KDECONNECT_DEVICE` to the device id, and `PHONE_BRIDGE_BACKEND=kdeconnect`.

Texts are sent with `kdeconnect-cli --send-sms`. KDE Connect cannot reliably place a voice call from the computer; for calls, use Option 1 so the phone app can open the dialer.

## Option 3 — Twilio (optional paid backup, off by default)

Only if you want a rented number instead of your own phone:

```
PHONE_BRIDGE_BACKEND=twilio
TWILIO_ACCOUNT_SID=
TWILIO_AUTH_TOKEN=
TWILIO_FROM=+1...
# For voice calls only:
TWILIO_CALL_TWIML_URL=https://example.com/twiml
```

With `PHONE_BRIDGE_BACKEND=auto` (the default), Twilio is **not** used even if those variables are present, unless you also set `PHONE_BRIDGE_ALLOW_TWILIO=true`. Prefer the webhook or KDE Connect so messages leave from your own phone.

## What the agent will not do

- It will not send a text or start a call until you press Approve.
- It will not print webhook tokens or Twilio auth tokens in the dashboard log (they are redacted).
- It will not invent a “sent” result if the phone app or `kdeconnect-cli` failed.
