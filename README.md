# Twiggy Genie

Food ordering for AI assistants over MCP, with guardrails enforced on the server.

## Setup
```bash
pip install -r requirements-dev.txt
uvicorn app.main:app               # creates and seeds the database on first start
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
| M1 auth and profile | Done |
| M2 commerce API and order simulator | Done |
| M3 MCP server | Done; not yet tried in Claude Desktop, Cursor or Inspector |
| M4 Genie agent | Built and tested with a scripted model; not yet run with a real LLM |
| M5 guardrails | Done, on the server and in the agent |
| M6 evals | Script written, not yet run |
| G1 streaming | Tool calls stream live; reply text arrives in one piece |
| Deployment | Not done |

## Evals
With the server running and `LLM_API_KEY` set: `python evals/run.py`. Results: not run yet.

## Assumptions
- A profile without coordinates is placed at the centre of its city's restaurants.
- ETA = prep time + straight-line distance at 25 km/h.
- Opening hours are in IST. Outside them, orders are refused with `RESTAURANT_CLOSED`.
- `max_price` is per dish. The profile budget flags a cart, it does not block it.

## AI usage log
- 24 Dec: Claude analysed the dataset and wrote the first version of the backend, MCP server and tests.
- 26 Dec: Claude wrote the Genie agent, web UI, eval script and their tests.
