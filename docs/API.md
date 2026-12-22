# CampusLoop API reference

Base path `/api/v1`. Interactive docs at `/docs`, schema in `openapi.json`. Money is in **paise**.
Auth: `Authorization: Bearer <Supabase access token>`, or `X-Demo-User: <id or name>` in demo mode. Job endpoints need `X-Job-Token`.


## Auth

| Method | Path | What it does |
|---|---|---|
| POST | `/api/v1/auth/guest` | Judges join as guests (demo mode). Send the returned id as X-Demo-User. |
| GET | `/api/v1/auth/me` | The signed-in student: hostel, diet, Swiggy connection, order count. |
| POST | `/api/v1/auth/swiggy/start` | OAuth 2.1 + PKCE with Swiggy MCP. Returns the URL to open (phone + OTP login on Swiggy). |
| GET | `/api/v1/auth/swiggy/callback` | OAuth redirect target: exchanges the code (PKCE), stores the token encrypted, returns to the web app. |
| GET | `/api/v1/auth/swiggy/status` | Whether this user has a live Swiggy MCP token, and the adapter mode. |

## Onboarding

| Method | Path | What it does |
|---|---|---|
| GET | `/api/v1/onboarding/questions` | 3 quick taste questions for new users (cold start). |
| POST | `/api/v1/onboarding/answers` | Saves taste answers (veg, spice, budget, hostel); used for cold-start picks. |

## Home

| Method | Path | What it does |
|---|---|---|
| GET | `/api/v1/home` | Screen 01: hostel, the three feature cards with live window countdown and deal count. |
| GET | `/api/v1/swiggy/restaurants` | Swiggy MCP search_restaurants through the adapter (live, else mock). |
| GET | `/api/v1/swiggy/addresses` | Swiggy MCP get_addresses for the user. |

## Party Split

| Method | Path | What it does |
|---|---|---|
| POST | `/api/v1/party/plan` | Agent parses the request, searches Swiggy MCP, solves the group and returns 3 restaurant cards. |
| PATCH | `/api/v1/party/{party_id}/constraints` | Editable chips: fix a parsing slip in one tap, then re-plan. |
| GET | `/api/v1/party/{party_id}` | Full party state: chips, 3 cards, members and status, my picks, pack, order, agent log. |
| POST | `/api/v1/party/{party_id}/choose` | Host picks a restaurant; creates the share link. |
| GET | `/api/v1/party/join/{share_code}` | Invite landing data for /j/[code] (no login needed to view). |
| POST | `/api/v1/party/{party_id}/join` | Joins with consent; pulls history through MCP and returns 4 personal picks. |
| GET | `/api/v1/party/{party_id}/picks` | Screen 04: 4 pick cards (favourite, similar, budget, new; a deal can take a slot). |
| GET | `/api/v1/party/{party_id}/menu` | Full menu with fits_budget / fits_diet flags for the member browsing it. |
| POST | `/api/v1/party/{party_id}/pick` | Records the pick and recalculates the bill (broadcast on party:{id}). |
| POST | `/api/v1/party/{party_id}/chat` | Follow-ups to the agent, e.g. "swap Aman to something spicy". |
| GET | `/api/v1/party/{party_id}/bill` | Screen 05: per-person food, shared fee and total (paise). |
| POST | `/api/v1/party/{party_id}/pay` | Creates a Razorpay (test mode) order for the caller's share. Confirm via POST /payments/verify. |
| POST | `/api/v1/party/{party_id}/order` | Builds the MCP cart and confirms (simulated unless real ordering is explicitly on). |
| GET | `/api/v1/party/{party_id}/track` | Swiggy MCP track_food_order for the group order (poll at most every 10 s). |
| POST | `/api/v1/party/{party_id}/finalize` | Applies the edge-case rules now: budget pick for non-pickers, drop non-payers, re-split. |
| GET | `/api/v1/party-packs` | Deal combos sized for the group (only while deals are live). |
| POST | `/api/v1/party/{party_id}/pack/reserve` | Reserve Pack |

## Budieee

| Method | Path | What it does |
|---|---|---|
| GET | `/api/v1/budieee` | The chat so far (starts with a hello). |
| POST | `/api/v1/budieee/chat` | One message to Budieee; returns its reply with dish cards and quick replies. |
| POST | `/api/v1/budieee/clear` | Forget everything Budieee knows from this chat and start over. |

## Hostel Windows

| Method | Path | What it does |
|---|---|---|
| GET | `/api/v1/windows` | Open and upcoming windows for the user's zone. |
| GET | `/api/v1/windows/{window_id}` | Countdown, joined count, fee tiers; with a deal: discount steps and leaderboard (Deal Window). |
| POST | `/api/v1/windows/{window_id}/join` | Joins a window and returns the live fee (broadcast on window:{id}). |
| GET | `/api/v1/windows/{window_id}/restaurants` | Any restaurant near the zone: everyone orders their own food. |
| GET | `/api/v1/restaurants/{restaurant_id}/menu` | A restaurant's menu from our synced copy of Swiggy MCP data. |
| POST | `/api/v1/windows/{window_id}/order` | Places the person's own order inside the window; pay with POST /payments/verify. |
| POST | `/api/v1/windows/suggest` | Student proposes a window time (5 votes opens a trial window). |
| POST | `/api/v1/windows/suggestions/{suggestion_id}/vote` | Vote |
| GET | `/api/v1/feed` | Popular tonight, badges, streaks, leaderboard, window-time suggestions (screen 07). |
| GET | `/api/v1/leaderboard` | Food saved per hostel (kg), for the Deal Window. |

## Flash Deals

| Method | Path | What it does |
|---|---|---|
| GET | `/api/v1/deals` | Live deals, matched to the user's taste first. Filters: veg, under=99, within_km=2. |
| GET | `/api/v1/deals/{deal_id}` | Deal detail with stock, timeline and (signed in) the checkout quote. |
| GET | `/api/v1/deals/{deal_id}/quote` | Item total, delivery (₹10 in a Deal Window), taxes and 'you save tonight'. |
| POST | `/api/v1/deals/{deal_id}/claim` | Reserves quantity for a person, party or window (groups first, live .. +15 min). |
| POST | `/api/v1/deals/{deal_id}/checkout` | Claim + Razorpay order. If the user's hostel has an open Deal Window, delivery is the window fee. |

## Payments

| Method | Path | What it does |
|---|---|---|
| POST | `/api/v1/payments/verify` | Razorpay Checkout success handler: verifies the signature, marks the share paid, and |
| POST | `/api/v1/payments/{razorpay_order_id}/demo-paid` | "Mark as paid" button, demo mode only (fallback if test UPI fails on stage). |
| POST | `/api/v1/webhooks/razorpay` | payment.captured / order.paid -> marks the share paid; when all paid, triggers the order. |

## Realtime

| Method | Path | What it does |
|---|---|---|
| GET | `/api/v1/sse/{channel}` | Server-sent events for a channel (alternative to the WebSocket). |
| GET | `/api/v1/realtime/{channel}/last` | Polling fallback (every 3 s) when realtime lags. |

## Admin & Demo

| Method | Path | What it does |
|---|---|---|
| GET | `/api/v1/admin/deals/suggested` | The 9 PM alert list: "Punjabi Dhaba: ~15 paneer rolls left, suggest 40% off". |
| POST | `/api/v1/admin/deals/{deal_id}/confirm` | Restaurant confirmation recorded by ops (real quantity; optional discount cap). |
| POST | `/api/v1/admin/deals/{deal_id}/cancel` | Restaurant said no: cancel the deal and release reservations. |
| POST | `/api/v1/admin/deals/{deal_id}/quantity` | Quantity can only go down after confirmation. |
| GET | `/api/v1/admin/models` | Model view for judges: forecasts with p10–p90, recommender metrics, zones, demand curve. |
| GET | `/api/v1/admin/models/picks-explained` | Why Priya got veg picks and Aman got something new: history + picks with reasons. |
| GET | `/api/v1/admin/clock` | Current demo time and the next timeline events to jump to. |
| POST | `/api/v1/admin/clock` | Demo clock: jump to 21:00, advance 15 minutes, freeze... and run the jobs that became due. |
| POST | `/api/v1/admin/demo/reset` | Drops and reseeds the database (golden users, Punjabi Dhaba, the whole synthetic campus). |
| POST | `/api/v1/admin/demo/bots` | Seeded bots join a window so the counter and discount climb on stage. |
| POST | `/api/v1/admin/demo/evening` | One tap for the 5-minute demo: 9:00 PM forecast + alerts, auto-confirm Punjabi Dhaba, |
| POST | `/api/v1/admin/jobs/{name}` | Run one job now from the ops panel (same jobs GitHub Actions triggers). |

## Jobs

| Method | Path | What it does |
|---|---|---|
| POST | `/api/v1/jobs/tick` | Runs everything due at the current time (idempotent). Called every 5 minutes. |
| POST | `/api/v1/jobs/run/{name}` | Runs one named job: forecast, alerts, deal_tick, open_windows, open_deal_windows, windows_tick, zones. |
| GET | `/api/v1/jobs/export/feedback.csv` | For the nightly retrain in GitHub Actions: new real orders + accepted suggestions as extra |
| POST | `/api/v1/jobs/model_runs` | The retrain workflow posts its promotion report here (shown in /admin/models). |

## -

| Method | Path | What it does |
|---|---|---|
| GET | `/` | Root |
| GET | `/health` | Health |
