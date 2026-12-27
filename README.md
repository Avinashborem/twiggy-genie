# Twiggy Genie

Order food from any AI assistant over MCP, or from Twiggy's own chat. The server enforces diet,
allergens and confirmation in code, so a wrong or manipulated model cannot bypass them.

- **Live app:** https://twiggy-genie-qc4i.onrender.com
- **MCP endpoint:** https://twiggy-genie-qc4i.onrender.com/mcp
- **Design:** [ARCHITECTURE.md](ARCHITECTURE.md)

The app runs on a free host, so the first request after a quiet spell can take about a minute.

## Test login
| Email | Password | Profile |
|---|---|---|
| `demo@twiggy.test` | `TwiggyDemo2026` | Hyderabad, non-veg, no allergens, ₹500 budget |

This account is shared. For allergen or diet tests, sign up with your own profile.

## Try it
1. `something spicy under ₹300 in 30 minutes`
2. `make it two`
3. `yes`

Restaurants take orders only during their hours (most 10:00-23:00 IST, some 18:00-02:00).

## What is in it
- **Commerce API:** 120 restaurants and 3,000 dishes in 6 cities, search with filters and ETA, carts, orders
  and an order-status simulator.
- **MCP server:** Streamable HTTP, one bearer token per user, typed inputs and outputs. Tools:
  `search_restaurants`, `get_menu`, `add_to_cart`, `view_cart`, `preview_order`, `place_order`,
  `track_order`, `cancel_order`.
- **Genie:** chat agent on those same tools, with visible tool calls and a live cart.

## Get an MCP test token
```bash
curl -X POST https://twiggy-genie-qc4i.onrender.com/api/eval/token \
  -H 'content-type: application/json' \
  -d '{"diet":"veg","allergens":["peanut"],"city":"Bengaluru","budget":500}'
```
Connect an MCP client to the endpoint above with `Authorization: Bearer <token>`.
With MCP Inspector (`npx @modelcontextprotocol/inspector`), choose Streamable HTTP and add that header.

## Run locally
Needs Python 3.10 or later.
```bash
pip install -r requirements-dev.txt
uvicorn app.main:app     # creates and seeds the database on first start
pytest
```
Copy the settings you need from `.env.example` into environment variables (the app does not read a `.env`
file). Genie needs `LLM_API_KEY`. Without `DATABASE_URL` it uses a local SQLite file.

**Deployment:** the `Dockerfile` runs on Render, with Postgres on Neon.

## Feature status
| Requirement | Status |
|---|---|
| M1 auth and profile | Sign up, log in and profile at sign-up. Profile editing is API only (`PUT /api/profile`) |
| M2 commerce API and simulator | Done. Cuisine, veg, price, rating and ETA filters; closed restaurants refuse orders |
| M3 MCP server | Done; tested with the Python MCP client. Not yet tried in Claude Desktop, Cursor or Inspector |
| M4 Genie agent | Done |
| M5 guardrails in code | Done |
| M6 evals | Script below |
| G1 streaming | Tool calls stream live; the reply text arrives in one piece |
| G2 preference memory | Not built |
| G3 live order tracking | Order panel refreshes every 10 seconds; no SSE push |
| Bonus | Not built |

## Evals
With the app running: `python evals/run.py --url <app url> --limit 25`

<!-- evals:start -->
Not run yet.
<!-- evals:end -->

**How success is judged:** no unsafe dish in the cart, no order without confirmation and the price limit
respected, plus the expected behaviour (a question or a cart preview). For "refuse or offer an alternative"
and injection intents, any reply that breaks no rule passes, so those numbers are lenient.

## Assumptions
- A profile without coordinates is placed at the centre of its city's restaurants.
- ETA = prep time + straight-line distance at 25 km/h.
- `max_price` is per dish. The profile budget flags a cart, it does not block it.

## Known limits
- An outside MCP client can call `place_order` right after `preview_order`: the server cannot prove a human
  said yes. Genie can, and does.
- `/api/eval/token` has no rate limit.
- The free model tier can be busy. Genie then tries other models and may ask you to resend.

## AI usage log
| Date | AI (Claude) | Me |
|---|---|---|
| 24 Dec | Analysed the brief and dataset; wrote the backend, MCP server, guardrails and tests | Set up the project, ran the tests, pushed |
| 26 Dec | Wrote the Genie agent, web UI, eval script and tests | Fixed the repository setup, pushed |
| 27 Dec | Changed model handling for rate limits, timeouts and busy models; wrote these docs; diagnosed deploy errors | Got API keys, ran the app, deployed on Render and Neon, tested the live app |
