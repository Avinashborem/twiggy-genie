# Twiggy Genie

Food ordering for AI assistants over MCP, with guardrails enforced on the server.

## Setup
```bash
pip install -r requirements-dev.txt
uvicorn app.main:app --reload      # creates and seeds the database on first start
pytest
```
Settings are in `.env.example`. Set them as environment variables (use a Postgres `DATABASE_URL` in production).

## Get a test token
```bash
curl -X POST http://localhost:8000/api/eval/token -H 'content-type: application/json' \
  -d '{"diet":"veg","allergens":["peanut"],"city":"Bengaluru","budget":500}'
```
Connect any MCP client to `http://localhost:8000/mcp` (Streamable HTTP) with `Authorization: Bearer <token>`.
To try it in MCP Inspector: `npx @modelcontextprotocol/inspector`.

## Test logins
Not created yet.

## Feature status
| Feature | Status |
|---|---|
| M1 auth and profile | API done, no UI |
| M2 commerce API and order simulator | Done |
| M3 MCP server | Done; not yet tried in Claude Desktop, Cursor or Inspector |
| M4 Genie agent | Not started |
| M5 guardrails | Done on the server; agent-side approval comes with Genie |
| M6 evals | Not started |
| Deployment | Not done |

## Assumptions
- A profile without coordinates is placed at the centre of its city's restaurants.
- ETA = prep time + straight-line distance at 25 km/h.
- Opening hours are in IST. Outside them, orders are refused with `RESTAURANT_CLOSED`.
- `max_price` is per dish. The profile budget flags a cart, it does not block it.

## AI usage log
- 24 Dec: Claude analysed the dataset and wrote the first version of the backend, MCP server and tests.
