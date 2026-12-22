# Swiggy CampusLoop: web app

The phone-first web app for CampusLoop: **Party Split**, **Hostel Windows**, **Flash Deals**, and the two combos
**Party Pack** and **Deal Window**. It follows the approved **Clean UI v3** design (all 11 screens) and talks only
to the FastAPI backend in `campusloop-backend/`.

* **Next.js 16** (App Router) + **Tailwind CSS 4**, exported as a **static site** (`out/`), so it runs on the free
  plan of **Netlify** or **Cloudflare Pages** with no server.
* **Live updates** from the backend's realtime channels over Server-Sent Events, with the 3-second polling
  fallback (`/realtime/{channel}/last`) if the stream drops.
* **Demo mode**: switch between Rahul, Priya, Aman and Sneha (or join as a guest) in Account, and drive the
  evening timeline with the demo clock (Jump to 9 PM, +15 minutes, add students to a window, reset).
* All colours, radii and shadows are in one theme block in `src/app/globals.css`, so a restyle is a one-file change.

## Run locally

```bash
# 1. backend (see campusloop-backend/README.md)
cd campusloop-backend && uvicorn app.main:app --reload        # http://localhost:8000

# 2. web app
cd campusloop-frontend
cp .env.example .env.local                                    # NEXT_PUBLIC_API_URL=http://localhost:8000
npm install
npm run dev                                                   # http://localhost:3000
```

`npm run build` writes the static site to `out/`.

## Screens and routes

Static export has no server-side route params, so pages read ids from the query string.

| Design screen | Route | Backend calls | Live channel |
|---|---|---|---|
| 01 Home | `/` | `GET /home` | |
| 02 Plan with agent | `/party/new/` (`?id=` once planned) | `POST /party/plan`, `PATCH /party/{id}/constraints` (tap a chip to fix it), `POST /party/{id}/chat`, `POST /party/{id}/choose` | |
| 03 Invite friends | `/party/invite/?id=` and invite links `/j/<code>` | `GET /party/{id}`, `GET /party/join/{code}`, `POST /party/{id}/join` | `party:{id}` |
| 04 Personal picks | `/party/picks/?id=` | `GET /party/{id}/picks`, `GET /party/{id}/menu`, `POST /party/{id}/pick` | `party:{id}` |
| 05 Split & pay | `/party/bill/?id=` | `GET /party/{id}/bill`, `POST /party/{id}/pay`, `POST /payments/verify` or `/payments/{order}/demo-paid`, `POST /party/{id}/order`, `GET /party/{id}/track`, `POST /party/{id}/finalize` | `party:{id}` |
| 06 Hostel window | `/windows/` (`?id=`), ordering at `/windows/order/?id=` | `GET /windows`, `GET /windows/{id}`, `POST /windows/{id}/join`, `GET /windows/{id}/restaurants`, `GET /restaurants/{id}/menu`, `POST /windows/{id}/order` | `window:{id}` |
| 07 Hostel community | `/community/` | `GET /feed`, `POST /windows/suggest`, `POST /windows/suggestions/{id}/vote` | `zone:{id}:feed` |
| 08 Flash deals | `/deals/` | `GET /deals?veg=&under=99&within_km=2` | `deal:{id}` per card |
| 09 Deal checkout | `/deals/checkout/?id=` | `GET /deals/{id}`, `GET /deals/{id}/quote`, `POST /windows/{id}/join` (toggle), `POST /deals/{id}/checkout` | `deal:{id}` |
| 10 Party Pack | `/party/pack/?id=` | `GET /party-packs?party_id=`, `POST /party/{id}/pack/reserve` | |
| 11 Deal Window | `/windows/?id=<deal window>` (shown automatically when the window has a deal) | `GET /windows/{id}`, `GET /leaderboard` | `window:{id}` |
| Ops panel | `/admin/` | `GET /admin/deals/suggested`, `POST /admin/deals/{id}/confirm`, `/cancel`, `/quantity` | `ops:alerts` |
| Model view | `/admin/models/` | `GET /admin/models`, `GET /admin/models/picks-explained` | |
| Account + demo | `/account/` | `GET /auth/me`, `POST /auth/guest`, `GET/POST /admin/clock`, `POST /admin/demo/evening`, `/demo/bots`, `/demo/reset`, `POST /auth/swiggy/start` | |

## Payments

`POST /party/{id}/pay`, `/deals/{id}/checkout` and `/windows/{id}/order` return a Razorpay order. With Razorpay
**test** keys on the backend, the app opens Razorpay Checkout (UPI first) and sends the result to
`POST /payments/verify`. Without keys the backend simulates payments and the app calls the demo
"mark as paid" endpoint, so the demo never blocks on UPI.

## Deploy for ₹0

The backend must be up first (Render free plan, see the backend README). Free Render instances sleep when idle,
so open the app a few minutes before judging; the app shows a "waking up" message until the API answers.

### Netlify (recommended)

1. Put this folder in a GitHub repo (or drag-and-drop the built `out/` folder at app.netlify.com/drop).
2. New site from Git. `netlify.toml` already sets build command `npm run build` and publish dir `out`.
3. Site settings → Environment variables: `NEXT_PUBLIC_API_URL = https://<your-api>.onrender.com`.
4. Deploy. `public/_redirects` serves invite links `/j/<code>`.
5. In the backend's Render settings set `PUBLIC_WEB_URL` to the Netlify URL (used in invite links) and
   `CORS_ORIGINS` to the same URL (or leave `*`).

### Cloudflare Pages (alternative)

Framework preset: none. Build command `npm run build`, output directory `out`, environment variable
`NEXT_PUBLIC_API_URL` as above, `NODE_VERSION=22`. Invite links work through `_redirects`, and the 404 page also
forwards `/j/<code>` to the invite page as a fallback.

## Project layout

```
src/app/                 one folder per route (see table above)
src/components/ui.tsx    Screen, Header, cards, CTA bars, bottom nav, avatars, bars, toasts
src/lib/api.ts           API client (X-Demo-User header or Supabase bearer token), ₹ and time formatting
src/lib/hooks.ts         useApi (SWR), useChannel (SSE + polling fallback), useCountdown, useServerClock
src/lib/pay.ts           Razorpay Checkout or demo payment
src/lib/types.ts         response types taken from the live API
src/app/globals.css      the theme (Clean UI v3 tokens)
e2e/                     Playwright scripts that walk both demo stories against a local backend
```

## End-to-end check

With the backend on :8000 and `npx serve out -l 3000` (or any static server) on :3000:

```bash
cd e2e && npm i playwright-core
CHROME=/path/to/chrome node flow1.mjs   # Party Split: plan → invite → join link → picks → bill → pay → order
CHROME=/path/to/chrome node flow2.mjs   # Evening: 9 PM, ops, models, deals, checkout, windows, Deal Window, community, Party Pack
```

Screenshots go to `e2e/shots/`. Reset the demo data first (`POST /api/v1/admin/demo/reset`).
