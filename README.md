# Mr Beast by Pluto — Phase 1

A self-hosted email platform you run on your own VPS. It sends through **any valid
SMTP credentials** — AWS SES, Gmail/Workspace, Mailgun, Postmark, your own mail
server — with no code change. **Phase 1** is the foundation: secure login (with 2FA),
an SMTP connection test, and **Stable-mode** campaigns sent through a throttled,
per-provider-paced, crash-safe engine — with a **dry-run** mode so you can prove a
run before a single real email leaves.

Rotate (the AI that writes a personal email per customer) is Phase 4 in the proposal.

## What's inside

```
backend/    FastAPI + SQLAlchemy + Redis/RQ worker  — the API and send engine
frontend/   React + Vite + framer-motion            — the animated dashboard
docker-compose.yml                                   — runs the whole stack
```

## Run it (local or VPS)

1. **Configure.** Copy the env template and set just the secret:
   ```bash
   cp backend/.env.example backend/.env
   # edit backend/.env — set JWT_SECRET (SMTP can be left blank; you'll fill it
   # in from the dashboard). Generate a secret: openssl rand -hex 32
   ```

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

## AI provider settings

The dashboard supports OpenAI, Anthropic, Google Gemini, Mistral, DeepSeek,
xAI (Grok), Groq, Fireworks AI, Oathbreaker AI, NoMask AI, OpenUncensored,
SudoRoute and Venice AI. Select a provider in
**Settings**, confirm an available model ID, enter that provider's API key,
save, and use **Test AI key**. Only use AI for lawful, consent-based communications.
Model availability and API usage charges depend on your provider and account.
Venice AI uses the provider\'s `default` model alias by default; you can enter a specific
Venice text-model ID in Settings instead.

Each user has one active provider and an encrypted key. Changing providers
clears the old key unless you supply a replacement, so a key cannot accidentally
be reused on a different service. No database schema migration is required.

Offline backend tests (install backend requirements first): `cd backend && python -m unittest discover -s tests -v`.
Frontend provider-catalog tests: `cd frontend && node --test tests/aiProviders.test.js`.
These tests use mock responses and do not consume API credits.

## The engine, in one breath

Every recipient is a row that moves `pending → sending → sent`. The worker only ever
picks `pending` rows, so a crash or restart **never double-sends**. Recipients are
interleaved round-robin across mailbox providers — Gmail, Outlook, Yahoo, Comcast,
and every other domain on its own lane — so none gets a burst. The global throttle
holds you under your provider's per-second limit, and a batch pause runs every N
sends. A failed send closes the bad connection and briefly cools that provider down
instead of hammering it.

## On your VPS

- Put it behind a reverse proxy (Caddy or Nginx) with HTTPS on `mail.yourdomain.com`.
- Set `PUBLIC_API_URL` and `CORS_ORIGINS` to your real domain before `docker compose up --build`.
- Use a **dedicated** SMTP credential set for this mailer so you can revoke it without
  touching your other automations. If you use AWS SES, confirm the account has
  **production access** (sandbox only sends to verified addresses).

## Next phases (from the proposal)

2. Lists & compose polish (file upload, segments, saved templates)
3. Scheduling, pause/resume, live tracking, bounce/complaint ingestion
4. Rotate (AI) — per-customer writing with locked prices, dates and links
5. AI command bar
6. Automations + the full 3D interface
