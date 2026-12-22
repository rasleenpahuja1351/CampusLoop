# Swiggy CampusLoop: backend, APIs, agent and models

Backend for the CampusLoop hackathon project: **Party Split**, **Hostel Community windows**,
**Leftover Flash Deals**, and the two combos **Party Pack** (1 + 3) and **Deal Window** (2 + 3).

* **FastAPI** backend with 65 endpoints under `/api/v1` (full list in [docs/API.md](docs/API.md), live docs at `/docs`)
* **Swiggy MCP** adapter (Food server, OAuth 2.1 + PKCE) with a mock fallback, so the demo never depends on network luck
* **LLM agent** with tool calling (Groq or Gemini **free tier**) over Swiggy MCP tools and our own tools
* **Deep learning recommender**: SASRec in PyTorch, plus a 4-slot re-ranker, group-fit scoring and deal matching
* **LightGBM** leftover forecaster (p10 / p50 / p90) + discount curve, LightGBM window-demand forecaster, **DBSCAN** hostel zones
* **Razorpay test mode** payments, realtime over WebSocket / SSE / Supabase Realtime, a demo clock, and nightly retraining
* Every service has a **free plan**: Supabase, Render, Hugging Face Spaces, Netlify, GitHub Actions, Groq / Gemini, Razorpay test mode, OpenStreetMap / OSRM

Everything runs locally with **no keys at all** (SQLite, mock Swiggy, rule-based agent, simulated payments).

---

## Quick start (local, about 2 minutes)

```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements-dev.txt          # API + ML (PyTorch CPU, LightGBM) + pytest
uvicorn app.main:app --reload                # first start seeds the synthetic campus (~4 s)
open http://localhost:8000/docs
pytest -q                                    # 9 end-to-end tests
```

The trained weights are already in `ml/artifacts/`. To retrain from scratch: `python -m ml.train_all --regen` (about 1.5 minutes on a laptop CPU).

In demo mode you can act as any seeded student by sending a header, for example `X-Demo-User: priya`
(golden users: `rahul`, `priya`, `aman`, `sneha`). Judges can create a guest with `POST /api/v1/auth/guest`.

### Try the whole story with curl

```bash
A=http://localhost:8000/api/v1
# 1. Party Split: the agent parses the request and returns 3 restaurants where everyone can eat
curl -s -X POST $A/party/plan -H 'X-Demo-User: rahul' -H 'content-type: application/json' \
     -d '{"text":"Dinner for 4, ₹200 each, one veg person"}' | jq '.candidates[] | {name, reason, detail}'
# 2. choose -> share link; friends join with consent and get 4 personal picks each
curl -s -X POST $A/party/$PID/choose -H 'X-Demo-User: rahul' -H 'content-type: application/json' -d "{\"restaurant_id\":\"r001\"}"
curl -s -X POST $A/party/$PID/join   -H 'X-Demo-User: priya' -H 'content-type: application/json' -d '{"consent_history":true}' | jq .picks
# 3. pick, follow-up chat, bill, pay
curl -s -X POST $A/party/$PID/pick -H 'X-Demo-User: priya' -H 'content-type: application/json' -d '{"dish_id":"r001_d22"}'
curl -s -X POST $A/party/$PID/chat -H 'X-Demo-User: rahul' -H 'content-type: application/json' -d '{"message":"swap Aman to something spicy"}'
curl -s $A/party/$PID/bill | jq '.rows[] | {name, food, shared, total}'
curl -s -X POST $A/party/$PID/pay -H 'X-Demo-User: priya'     # -> razorpay_order_id; then POST /payments/verify
# 4. Jump the demo clock to the evening: 9 PM alerts, Punjabi Dhaba confirmed, 9:15 deals live, windows open
curl -s -X POST $A/admin/demo/evening -H 'X-Demo-User: rahul'
curl -s $A/admin/deals/suggested -H 'X-Demo-User: rahul' | jq '.deals[].alert_text'
#    "Punjabi Dhaba: ~14 paneer kathi rolls left, suggest 45% off (₹79, was ₹140)"
curl -s $A/deals -H 'X-Demo-User: priya' | jq '.deals[0]'
curl -s $A/windows -H 'X-Demo-User: priya' | jq '.windows[] | {label, joined_count, fee_per_person, deal}'
```

With the golden data, the Party Split demo reproduces the pitch's bill exactly:
Rahul Chicken Biryani ₹220 + ₹20 = **₹240**, Priya Paneer Kathi Roll ₹140 + ₹20 = **₹160**, Aman Veg Thali ₹180 + ₹20 = **₹200**.

---

## Put it online: website on Vercel, backend on Render

The backend files are at the top of this repo and the website is in `campusloop-frontend/`. Do the backend first.

1. **Render** (backend): New → Blueprint → this repo → Apply. `render.yaml` fills in the settings.
   For real AI replies, add `GROQ_API_KEY` later under Environment. Without it, Budieee uses built-in replies.
   When it is live, copy its address, for example `https://campusloop-api.onrender.com`. Opening that address with `/health` should show `"ok":true`.
2. **Vercel** (website): Add New → Project → import this repo, then set:
   * **Root Directory**: `campusloop-frontend`
   * **Environment Variable**: `NEXT_PUBLIC_API_URL` = the Render address, with no `/` at the end
   * Leave everything else as it is and press **Deploy**.

If you change `NEXT_PUBLIC_API_URL` later, redeploy on Vercel, because the address is built into the site.

On Render's free plan the backend sleeps when idle, so open the site a few minutes before a demo. Orders and changes reset when it restarts.
PyTorch is too heavy for that plan, so online the dish picks use popularity instead of SASRec. Flash Deals and Community Orders use the LightGBM models as normal.

---

## Architecture

```
 Next.js web app (Netlify)  ──HTTP──►  FastAPI backend (Render)  ──MCP (streamable HTTP, OAuth)──►  Swiggy Food MCP
        ▲                                  │   │   │                                         (mock fallback)
        │  Supabase Realtime / WebSocket   │   │   └──HTTP──►  ML service (Hugging Face Space): SASRec, LightGBM, DBSCAN
        └──────────────────────────────────┘   └──────────►  Groq / Gemini (OpenAI-compatible tool calling)
                                           │
                                Supabase Postgres + Auth          Razorpay test mode (UPI)       GitHub Actions cron → /jobs/*
```

The web app only talks to the backend. The backend is the only thing that calls Swiggy MCP, the LLM and the ML service.

### Project layout

```
app/
  main.py               FastAPI app, routers under /api/v1
  config.py             all settings from env vars (.env.example)
  models.py             28 tables (plan's 14 core tables + community + support); money in paise
  clock.py              demo clock (the whole app reads time from here)
  money.py              bill split, window fee tiers, Deal Window discount steps
  realtime.py           in-process hub + Supabase Realtime broadcast
  seed.py               loads the synthetic campus; `python -m app.seed --reset`
  routers/              auth, onboarding, home, party, windows, deals, payments, admin, jobs, realtime, budieee
  services/
    swiggy/             SwiggyClient interface, LiveSwiggyClient (MCP SDK + raw JSON-RPC), Mock, OAuth, factory
    agent/              LLM client (Groq/Gemini), request parser, group solver, tool-calling agent
    party.py            Party Split flow, bill, payment, one MCP cart, edge cases
    deals.py            8 PM forecast, alerts, ops confirm, go live, matching, claims, checkout
    windows.py          window scheduling, joins, fee tiers, Deal Windows, votes, rider route
    budieee.py          Budieee food buddy chat: reads mood/money/diet, picks dishes, builds combos
    foods.py            estimated nutrition and taste notes per dish
    packs.py            Party Pack bundles and reservations
    community.py        feed, badges, streaks, leaderboard
    jobs.py             the tick job (everything due at the current time)
ml/
  data/gen_data.py      seeded synthetic campus: 12 hostels, 31 restaurants, 859 dishes, 2,000 students, 58k orders, 90 days of sales
  sasrec/               SASRec model + training (PyTorch)
  recommender.py        serving: 4-slot re-ranker, cold start, group fit, deal matching
  forecast/leftover.py  LightGBM quantile forecaster + price-response discount curve
  forecast/window_demand.py  LightGBM demand per zone per 20-minute slot
  zones/dbscan.py       DBSCAN (haversine, 400 m) hostel zones with pickup point and polygon
  engine.py, service.py the ML service (HF Space) with a rule-based fallback for every model
  train_all.py          train everything; promote only if the offline metric did not drop
supabase/migrations/    0001 schema (generated from models.py), 0002 RLS + realtime + pgvector
scripts/                export_schema.py, fake_swiggy_mcp.py (local MCP server with Swiggy's tool names)
tests/                  end-to-end flows on SQLite and Postgres, MCP SDK + raw client, LLM tool loop
.github/workflows/      jobs.yml (cron), retrain.yml (nightly 3 AM IST), ci.yml
```

---

## Features and their endpoints

Full table in [docs/API.md](docs/API.md). Screens from the Clean UI v3 map to these calls:

| Screen | Endpoint(s) |
|---|---|
| 01 Home | `GET /home` |
| 02 Plan with agent | `POST /party/plan`, `PATCH /party/{id}/constraints` (editable chips) |
| 03 Invite | `POST /party/{id}/choose`, `GET /party/join/{code}`, `POST /party/{id}/join`, realtime `party:{id}` |
| 04 Personal picks | `GET /party/{id}/picks`, `GET /party/{id}/menu`, `POST /party/{id}/pick`, `POST /party/{id}/chat` |
| 05 Split & pay | `GET /party/{id}/bill`, `POST /party/{id}/pay`, `POST /payments/verify`, `POST /party/{id}/order`, `GET /party/{id}/track` |
| 06 Hostel window | `GET /windows`, `GET /windows/{id}`, `POST /windows/{id}/join`, `POST /windows/{id}/order`, realtime `window:{id}` |
| 07 Hostel community | `GET /feed`, `POST /windows/suggest`, `POST /windows/suggestions/{id}/vote`, `GET /leaderboard` |
| 08 Flash deals | `GET /deals?veg=&under=99&within_km=2`, realtime `deal:{id}` |
| 09 Deal checkout | `GET /deals/{id}`, `GET /deals/{id}/quote`, `POST /deals/{id}/checkout` |
| 10 Party Pack | `GET /party-packs?party_id=`, `POST /party/{id}/pack/reserve` |
| 11 Deal Window | `GET /windows/{id}` (discount steps + leaderboard), `POST /windows/{id}/join` |
| Ops panel | `GET /admin/deals/suggested`, `POST /admin/deals/{id}/confirm`, `/cancel`, `/quantity` |
| Model view | `GET /admin/models`, `GET /admin/models/picks-explained?user_id=u_priya` |
| Demo controls | `POST /admin/clock`, `POST /admin/demo/evening`, `POST /admin/demo/bots`, `POST /admin/demo/reset` |

### Business rules implemented

* **Bill**: own food + (delivery + platform fee + 5% GST) ÷ n. Rounding paise go to the host. A pick may stretch 10% over "₹200 each" (Rahul's ₹220 biryani) while the solver keeps the group inside the total.
* **₹1000 cart cap**: a bigger group order is split into two carts from the same restaurant.
* **Edge cases**: no pick by the lock time → budget pick auto-selected; no payment by the pay deadline → dropped and the shared fee re-split (`POST /party/{id}/finalize`, also run by the tick job).
* **Real orders are off**: `place_food_order` needs both `ALLOW_REAL_ORDERS=true` and the party's `real_order` flag. Otherwise orders are simulated. Each party has an idempotency key, so the order is never placed twice.
* **Windows**: fee tiers 1–3 ₹40, 4–7 ₹20, 8–11 ₹10, 12+ ₹8 (`WINDOW_FEE_TIERS`). Earlier joiners get the difference back as credit when the window closes. 5 votes on a time opens a trial window.
* **Flash deals**: alert at closing − 2 h, live at + 15 min, cancelled if unconfirmed by closing − 90 min, last order at closing − 45 min, rider at closing − 30 min. Only food made today, quantity can only go down, discount capped at 60%, at most 2 alerts per student per night, none after 3 skipped alerts.
* **Party Pack**: only while deals are live; groups get first access for 15 minutes (individuals can take at most half the stock then). A deal dish takes one of a person's 4 slots only if it is in their top 20% by taste.
* **Deal Window**: opens only with ≥ 10 confirmed units and ≥ 8 forecast joiners; discount 30% → 40% at 10 joiners → 50% at 20, never above the restaurant's cap; leaderboard counts 0.25 kg per deal dish.

---

## Swiggy MCP

* `SWIGGY_MODE=live_with_fallback` (default): live call with a 4 s timeout, mock on any error. `live` and `mock` force one side.
* Tools used, with the argument names from Swiggy's order-food recipe: `get_addresses`, `create_address`, `search_restaurants`, `get_restaurant_menu`, `search_menu`, `update_food_cart`, `get_food_cart`, `flush_food_cart`, `fetch_food_coupons`, `apply_food_coupon`, `place_food_order`, `get_food_orders`, `track_food_order`.
* Login: `POST /auth/swiggy/start` does OAuth discovery, Dynamic Client Registration and PKCE, and returns the Swiggy URL to open; the callback stores the token encrypted (Fernet) on the user. `http://localhost` redirect URIs work for development; staging needs Builders Club approval.
* Read calls are cached for 10 minutes in `mcp_cache`.
* `scripts/fake_swiggy_mcp.py` is a local MCP server with the same tool names, so the **live** code path can be developed and tested before Builders Club access: `SWIGGY_MODE=live SWIGGY_MCP_URL=http://127.0.0.1:8765/mcp`.

## LLM agent

* Provider: `LLM_PROVIDER=groq` (default model `openai/gpt-oss-120b`) or `gemini` (`gemini-3.5-flash-lite`), both through their OpenAI-compatible endpoints, temperature 0. Get a free key at console.groq.com or aistudio.google.com.
* Parsing: structured JSON output into a `Constraints` model, cached; regex fallback for "for N, ₹X each, K veg".
* Tools: Swiggy MCP `search_restaurants`, `get_restaurant_menu`, `search_menu`, plus `solve_group`, `group_fit`, `get_picks`, `swap_pick`, `live_deals`, `update_constraints`. The solver drops impossible restaurants before the LLM sees them.
* With no key, a rule router handles the demo follow-ups ("swap Aman to something spicy", "make it ₹250 each", "any deals?").

## Budieee (food buddy chat)

* Rules in `services/budieee.py` read mood, budget, diet, allergies, last meal and cravings from every message; the dish search enforces diet, allergies and budget in code. With an LLM key the model writes the replies and calls the same search; without one, built-in lines are used.
* "Something new" compares taste notes (sweet, creamy, spicy...) of untried dishes with what the user orders or says they love.
* Nutrition in `services/foods.py` is **estimated** per dish, not from Swiggy or a lab, and is labelled that way in the app.

## Models (trained on the synthetic campus)

| Model | What it does | Result on held-out data |
|---|---|---|
| SASRec (2 blocks, d = 64, max length 50, side features) | next-dish scores per student | HitRate@4 within the restaurant menu **0.398** vs popularity **0.295**; NDCG@4 0.284 (target was > 0.35) |
| 4-slot re-ranker | favourite, similar (embedding sim > 0.7), budget (≤ 70% of budget), new (untried cuisine) | hard filters for budget, veg, Jain, no egg, allergens |
| Cold start | < 5 orders: hostel popularity (14 days) + 3 taste answers, blending into SASRec | |
| Group fit | 0.6 × min + 0.4 × mean of each member's best dish | the weakest member's dish becomes the reason line |
| Leftover LightGBM (quantile 0.1 / 0.5 / 0.9) | unsold units per dish at closing | MAE **0.63** units vs same-weekday baseline 2.54; 98% of actuals inside p10–p90 |
| Discount | rule 20% + 2%/unit, then a price-response curve picks the lowest discount with ≥ 85% sell-through | capped at 60% |
| Window demand LightGBM (Poisson) | orders per zone per 20-minute slot | MAE **1.84** vs last-week baseline 2.52 |
| DBSCAN (haversine, eps 400 m, min 2) | 12 hostels → 5 delivery zones, medoid gate as pickup point | |
| Deal matching | SASRec score of the deal dish for every student in range, filtered by diet and budget | top 200 alerted |

These numbers come from synthetic data (seeded, `ml/data/gen_data.py`), so they show the pipeline works, not real-world accuracy.
`ml.train_all` promotes a model only if its metric did not drop, logs to `ml/artifacts/model_runs.jsonl`, and the nightly GitHub Action pushes the new weights to the Hugging Face Space.

---

## Deploy for ₹0

1. **Supabase** (free): create a project; run `supabase/migrations/0001_schema.sql` then `0002_rls_realtime.sql` in the SQL editor. Copy the Session pooler connection string into `DATABASE_URL` as `postgresql+psycopg://…`, plus `SUPABASE_URL` and the service role key. The API seeds the campus on first start.
2. **Hugging Face Space** (free CPU, Docker): new Space → copy `deploy/hf-space/Dockerfile`, `deploy/hf-space/README.md`, `requirements-ml.txt` and the `ml/` folder into it. Add a `ML_SERVICE_TOKEN` secret.
3. **Render** (free web service): New → Blueprint → this repo (`render.yaml`). Set the secrets it asks for; `ML_MODE=remote` and `ML_SERVICE_URL=https://<user>-<space>.hf.space`. Free instances sleep when idle, so open the app a few minutes before judging.
4. **LLM**: a free Groq key (`GROQ_API_KEY`) or Gemini key (`GEMINI_API_KEY` with `LLM_PROVIDER=gemini`).
5. **Razorpay**: switch the dashboard to Test mode, copy the test key id and secret, and add a webhook to `https://<api>/api/v1/webhooks/razorpay` (`payment.captured`) with a secret.
6. **GitHub Actions**: repo secrets `API_URL`, `JOB_TOKEN` (same as Render), `HF_TOKEN`, `HF_SPACE`. `jobs.yml` calls `/jobs/tick` every 5 minutes in the evening; `retrain.yml` runs nightly at 3 AM IST.
7. **Netlify** hosts the Next.js app; set its API base URL to the Render URL and `PUBLIC_WEB_URL` here to the Netlify URL (used in invite links).

Free-plan limits move, so check them on day 1. GitHub cron can run a few minutes late; for the demo, the clock endpoints run the jobs directly.

## Realtime channels

`party:{id}` (members, picks, bill, payments, order), `window:{id}` (joined count, fee, discount), `deal:{id}` (stock, live, closed),
`zone:{id}:feed` (feed, votes, leaderboard), `user:{id}` (deal alerts, badges), `ops:alerts`.
Subscribe with supabase-js (`supabase.channel('party:<id>').on('broadcast', { event: '*' }, …)`), or the built-in
`WS /api/v1/ws/{channel}` / `GET /api/v1/sse/{channel}`, with `GET /api/v1/realtime/{channel}/last` for 3-second polling.

## What is real and what is simulated

* Real: the API, data model, agent and tool calling, solver, all models and their training, bill split, payment signature checks, the MCP client (tested against a local MCP server with Swiggy's tool names over the official Python SDK and raw JSON-RPC), Postgres schema and RLS (tested on Postgres 16).
* Simulated by default: Swiggy data (recorded-shape mock of 31 restaurants near IIT Delhi until Builders Club access), the final order placement, payments without Razorpay keys, and restaurant confirmation (an ops button).
* Not yet verified against the real `mcp.swiggy.com/food` server: response field names are read defensively, but check one live call per tool once access is granted.
