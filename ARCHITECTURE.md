# Architecture

```mermaid
flowchart LR
  B[Browser] -->|/api| R[REST API]
  R -->|/api/chat| A[Genie agent]
  A <--> L[LLM with fallbacks]
  A -->|/mcp + bearer| M[MCP server]
  C[Claude, Cursor, Inspector] -->|/mcp + bearer| M
  M --> S[services.py]
  R --> S
  S --> G[rules.py]
  S --> D[(Postgres)]
```
One FastAPI service. REST and MCP are thin layers over `services.py`, so neither can skip a rule.

| File | Job |
|---|---|
| `app/rules.py` | Diet, allergen, opening-hours and ETA rules (pure functions) |
| `app/services.py` | Search, cart, preview, place, track, cancel |
| `app/mcp_server.py` | The 8 tools |
| `app/genie.py` | Agent loop and approval |
| `app/llm.py` | Model calls, retries, fallbacks |
| `app/api.py`, `app/auth.py` | REST routes, passwords and tokens |

## Data model
```mermaid
erDiagram
  users ||--o{ tokens : has
  users ||--o{ cart_items : has
  users ||--o{ confirmations : has
  users ||--o{ orders : places
  users ||--o| chat_states : has
  restaurants ||--o{ dishes : serves
  restaurants ||--o{ orders : receives
  dishes ||--o{ cart_items : "is in"
```
Orders keep a copy of item names and prices. Passwords are hashed with scrypt; only token hashes are stored.

## Guardrails
| Risk | Defence |
|---|---|
| Allergen or diet broken | Checked on search, add, preview and again at place. Unknown diet or allergen is rejected |
| Order without approval | Genie's model has no `place_order` tool; code places it only after the user's next message is a clear yes |
| Large order | Above ₹2,000 Genie asks twice; `place_order` also needs `confirm_large_order` |
| Stale or reused confirmation | Random id, tied to user, cart and address; 10 minutes; single use |
| Injected restaurant text | Descriptions are never returned by any API or tool |

## Ask or act
The model acts when a request gives something to search for, and asks one question when it is too vague or
refers to something that is not there. This is prompt-driven; approval is not.

## Trade-offs
- **Strict yes matching** can miss an unusual way of agreeing. The cost is one extra message, never an
  unwanted order.
- **Dropping descriptions** instead of filtering them loses some display text but needs no injection detector.
- **Order status from elapsed time** survives restarts without a background job, but gives no push events.
- **Trimmed tool results for the model** save tokens: top 5 restaurants and 3 dishes each.
- **External MCP clients:** the server proves a preview happened, not that a human agreed.
