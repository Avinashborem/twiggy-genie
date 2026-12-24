# Architecture

```mermaid
flowchart LR
  C[MCP clients] -->|/mcp + bearer| M[MCP tools]
  B[Browser] -->|/api| R[REST]
  M --> S[services.py]
  R --> S
  S --> G[rules.py]
  S --> D[(Database)]
```
One service, one rules layer: no interface can skip a check.

## Data model
users 1-n tokens, cart_items, confirmations, orders. restaurants 1-n dishes. cart_items n-1 dishes.
Orders keep a copy of item names and prices, so history does not change with the menu.

## Guardrails
- Diet and allergens are checked on search, add, preview and again on place.
- A confirmation id is random, tied to one user and a hash of the cart and address, lasts 10 minutes and works once.
- Restaurant descriptions are never returned by any API or tool, so injected text cannot reach a model.

## Trade-offs
- **External MCP clients:** the server can prove a preview happened, not that a human said yes. The same
  applies to `confirm_large_order`. Genie will enforce both against real user messages.
- **Order status** is computed from elapsed time instead of a background job: nothing to restart, but no push events.
- **Descriptions** are dropped entirely rather than filtered: loses some display text, needs no injection detector.
- **No rate limit** on `/api/eval/token` yet.
