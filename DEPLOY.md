# Deploying the events backend to Render (free tier)

Verified Dec 30, 2026: the service runs clean locally — `/api/health`
returned **307 live events** (152 LibCal + 164 Durham calendar, 9
duplicates removed) and 37 festivals, with Ticketmaster skipped until a
key is set. `render.yaml` in this folder is ready to deploy as-is.

## What Render free gives you

- 750 instance hours/month — one service fits (720 hrs in a 30-day month).
- 0.1 CPU, 512 MB RAM — plenty for this service (in-memory cache, ~300 events).
- **Spins down after 15 minutes with no traffic.** First request after a
  sleep takes ~30–60 seconds to wake. The Android app's local cache plus
  its bundled seed fallback covers that slow first load.
- The 6-hour refresh loop only runs while the service is awake — but the
  service refreshes on startup, and `/api/events` triggers a refresh when
  its cache is empty, so data stays fresh enough.
- No card is usually required for the free tier. Some recent guides say
  Render now asks for a card even on free — if it asks, it is verification
  only; the plan itself is $0.
- If you ever need always-on (no sleep), the Starter plan is $7/month.

## Steps

1. **Push this folder to GitHub** as its own repo (e.g.
   `durham-community-events`), including `render.yaml`, `app.py`,
   `requirements.txt`, `sources/` and `data/`. Do not commit a real
   `.env` — only `.env.example` belongs in git.
   - If you push the whole `gta-durham-community-app` folder instead,
     move `render.yaml` to that repo's root and add `rootDir: backend`
     under the service in it.
2. **Render dashboard** (dashboard.render.com) → **New → Blueprint** →
   pick the repo. Render reads `render.yaml` and asks for the secret.
3. **TICKETMASTER_API_KEY is optional.** Leave it blank and Ticketmaster
   is skipped gracefully (LibCal + Durham calendar still serve 300+
   events). To enable it later: free key at
   https://developer.ticketmaster.com/ (self-serve, no card), then set it
   in the Render dashboard → your service → Environment. No redeploy
   needed for an env var change — Render restarts the service.
4. Click **Apply**. First deploy takes ~3–5 minutes. Your URL will be
   `https://durham-community-events.onrender.com`.
5. **Check it:** open `https://durham-community-events.onrender.com/api/health`
   — expect `"status": "ok"` and `total_events` around 300.
6. **Point the Android app at it.** The Retrofit client currently uses
   `http://10.0.2.2:8000/` (emulator-only). Change the base URL in
   `ApiClient` to `https://durham-community-events.onrender.com/` and
   rebuild. The app's local cache + bundled seed stay as the offline
   fallback.

## Testing-only alternative (no cloud account)

Run the backend on the Legion and reach it over Tailscale: start
`uvicorn app:app --host 0.0.0.0 --port 8000` on the PC, and the phone
reaches it at the PC's Tailscale IP. Free and immediate, but the PC must
stay on and awake — fine for testing, not for real users.
