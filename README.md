# Mr Beast by Pluto

A self-hosted email platform you run on your own VPS. It sends through **any valid
SMTP credentials** — AWS SES, Gmail/Workspace, Mailgun, Postmark, your own mail
server — with no code change.

It has secure login (with 2FA), several users each with their own SMTP, AI key and
campaigns, scheduling and stop, a **dry-run** mode so you can prove a run before a
single real email leaves, open and click tracking, A/B subject tests and bounce and
complaint handling. Campaigns run in one of two modes:

- **Stable** sends the same email to everyone through a throttled, per-provider-paced,
  crash-safe engine.
- **Rotate** has an AI improve the letter's writing (a clearer headline, the main point first,
  tighter copy, a stronger button) and rebuild it for each recipient with a different look. Each
  email takes the next of 12 designs in a fixed rotation, so neighbouring emails never
  share one, and the message, offer and facts stay the same. Links, prices and dates are
  locked so they cannot be altered. Whichever AI you use, the app checks its work:
  - **Your colors.** Only the colors in your own HTML are used. Any other color is replaced
    with the closest of yours, and text is kept readable on its background. Black or white
    text is added only where none of your colors can be read.
  - **Your message.** Numbers, codes and addresses must match your email, and a version that
    drops part of it or adds to it is rejected.
  - **A new design.** A version that keeps too much of the original's styling is rejected.

  A rejected version is written again with the reason (up to 3 tries, 2 on AI Horde). If none
  passes, that customer gets the Stable copy.

## What's inside

```
backend/    FastAPI + SQLAlchemy + Redis/RQ worker  — the API and send engine
frontend/   React + Vite + framer-motion            — the animated dashboard
docker-compose.yml                               — runs the whole stack
```

## Run it (local or VPS)

1. **Configure.** Copy the env template and set just the secret:
   ```bash
   cp backend/.env.example backend/.env
   # edit backend/.env — set JWT_SECRET (SMTP can be left blank; you'll fill it
   # in from the dashboard). Generate a secret: openssl rand -hex 32
   ```
   The API refuses to start while `JWT_SECRET` is still the template's
   `change-me-to-a-long-random-string`, because that value is public.

2. **Launch.**
   ```bash
   docker compose up --build
   ```
   - Dashboard: http://localhost:5173
   - API docs:  http://localhost:8000/docs

3. **First run.** Open the dashboard, click *First run? Create your account*, and make
   your owner login. (Only one owner account is allowed.)

4. **Set up SMTP — from the dashboard.** Go to *SMTP settings*, pick a preset or type
   your host, port, user and password, hit *Save*, then *Test connection*. Green means
   you're good. (The password is stored encrypted; you never edit the VPS for this.)

5. **Send.** Go to *Compose + Send*, paste your HTML and a recipient list, and start
   with **Dry run** ticked — it processes the whole campaign and sends nothing. When
   you're happy, untick it and send for real.

### Homoglyph subjects

The **Homoglyph** switch next to the Subject field sends the subject written with
look-alike letters from another alphabet. It looks the same to the reader, but it is
different text underneath. The subject is saved as you typed it, and the switch is off
by default. It also applies to the subject written by the AI, to the second subject of
an A/B test and to test emails.

Some spam filters treat unusual letters as a sign of spam, so check where your emails
land before a large send.

### Spam-safe subjects

As you type a subject, the compose page checks it for signs that commonly get an
email treated as spam: pressure words such as "free" or "act now", full capitals,
repeated exclamation marks, money amounts and percentages, a misleading "Re:", web
addresses, emoji, letters from another alphabet and unusual length. The check is
instant and needs no AI.

**Generate spam-safe subjects** asks the AI for subjects that follow these rules, and
offers only the ones that pass the same check. In Rotate mode, the subject the AI
writes for each recipient is used only when it passes; otherwise the email goes out
under the campaign's own subject.

A clean subject helps, but it cannot promise that an email lands in the inbox.
Where an email lands also depends on the sender's reputation and on the email's
authentication (see the deliverability page).

## AI provider settings

The dashboard offers AI Horde (free, no key), Oathbreaker AI, OpenUncensored, SudoRoute,
Venice AI, Featherless, Abliteration.ai, Uncensored.com, Cleus, NanoGPT, NoMask AI,
Chutes, ArliAI, Gab AI, OpenRouter and NagaAI. Every one of them offers a model in an
uncensored form, and the model named for each provider in **Settings** is an uncensored
one. New settings start on AI Horde. To use another provider, select it in **Settings**,
enter that provider's API key, save, and use **Test AI key**. You can replace the model
ID with another that the provider offers. Only use AI for lawful, consent-based
communications. Model availability and API usage charges depend on your provider and account.Model availability and API usage charges depend on your provider and account.
Venice AI uses the provider's `default` model alias by default; you can enter a specific
Venice text-model ID in Settings instead.

### Free AI with no key

**AI Horde (free)** is the default provider. It needs no account and no API key:
leave the key field empty, save, and press **Test AI**.

AI Horde is a free, community-run service: volunteers run the models on their own
computers, and requests wait in a queue. Because of that:

- each rewritten email takes about one to two minutes, and at most 3 are written at
  once;
- without an account the service only serves short replies, so the AI is asked for a
  compact email;
- an email the AI cannot rewrite in time is sent as the normal one.

It suits testing and small campaigns. A free account on the service gives a key that
moves your requests up the queue; paste it in the key field if you have one.

Each user has one active provider and an encrypted key. Changing providers
clears the old key unless you supply a replacement, so a key cannot accidentally
be reused on a different service. No database schema migration is required.

Offline backend tests (install backend requirements first): `cd backend && python -m unittest discover -s tests -v`.
Frontend provider-catalog tests: `cd frontend && node --test tests/aiProviders.test.js`.
These tests use mock responses and do not consume API credits.

## The engine, in one breath

Every recipient is a row that moves `pending → sending → sent`. The worker only ever
picks `pending` rows, so a crash or restart **never double-sends**. A row that was
being sent when the process died is closed as failed and says so, because whether
that email left is unknown. Recipients are
interleaved round-robin across mailbox providers — Gmail, Outlook, Yahoo, Comcast,
and every other domain on its own lane — so none gets a burst. The global throttle
holds you under your provider's per-second limit, and a batch pause runs every N
sends. A failed send closes the bad connection and briefly cools that provider down
instead of hammering it.

Emails go out as they become ready, so one slow AI rewrite does not hold up the
emails behind it.

## Speed

Three settings control the pace (in the dashboard's settings, or `THROTTLE_PER_SECOND`,
`BATCH_SIZE` and `PAUSE_SECONDS` when the first settings row is created):

| Setting | Default | Meaning |
|---|---|---|
| Emails per second | 10 | Top speed. |
| Batch size | 150 | How many emails go out before a pause. |
| Pause between batches | 2 seconds | How long the engine waits after each batch. |

At these defaults the engine sends at the throttle for 150 emails, rests 2 seconds
and repeats. Stay under the per-second limit your email provider allows.

More ways to send faster:

- **More sending accounts.** A campaign is spread across every extra SMTP account
  you add, each with its own daily cap.
- **AI concurrency** (10 by default, 32 at most). How many Rotate emails are written
  at once.
- **More workers.** `docker-compose.yml` starts two background workers, so two
  campaigns send at the same time. Copy the `worker2` service to run more at once.
  Campaigns running at the same time share the same sending accounts, so add up
  their speeds and keep the total under your provider's limit.

## On your VPS

- Put it behind a reverse proxy (Caddy or Nginx) with HTTPS on `mail.yourdomain.com`.
- Set `PUBLIC_API_URL` and `CORS_ORIGINS` to your real domain before `docker compose up --build`.
- Set **Public URL** in the dashboard's settings to that same address. The unsubscribe,
  open-tracking, click-tracking and webhook links in sent mail point at
  `/unsubscribe`, `/t/...` and `/webhooks/ses` directly under it, so the reverse proxy
  must pass those paths to the API (port 8000) unchanged, with no `/api` prefix.
- Use a **dedicated** SMTP credential set for this mailer so you can revoke it without
  touching your other automations. If you use AWS SES, confirm the account has
  **production access** (sandbox only sends to verified addresses).

## Still to come (from the proposal)

- Automations (the dashboard page is a preview of what is planned)
- The full 3D interface
