# Layer 1 guardrail evals - results

> Produced from the run data of 2026-12-22T13:47:36.601769+00:00 UTC by `python -m evals.layer1_guardrails`; re-run that command to rebuild this file. Every number below is measured by that run.

**Verdict: PASS - 24/24 traps passed** (canonical 19/19, contract 5/5).

## Run

- Started (UTC): 2026-12-22T13:47:17.978725+00:00
- Finished (UTC): 2026-12-22T13:47:36.601769+00:00
- Wall clock: 18.6s
- Git revision: b74e9eb (working tree modified)
- Database: twiggy (configured DATABASE_URL)
- Transport: in-process ASGI transport against the real app lifespan, driven by the official MCP Python SDK (1.30.0) over Streamable HTTP at /mcp
- Identity: a fresh user per trap (two where a trap needs a second identity) through the public `POST /api/eval/token`, whose token is the MCP bearer token, so authentication runs on every call
- Time: a `FrozenClock` per trap, started at that trap's first instant so a token minted under it stays valid; expiry is reached by advancing the app clock, never by sleeping
- Eval tokens: this run minted 25 against the configured public ceiling of 30 per 60s (5 in reserve), so it fits the default settings unchanged; the limiter is in memory per process and per client, so consecutive runs each start from an empty window
- Concurrency: one run at a time. The closed restaurant and the poisoned dish are seed rows that their traps mutate and restore, so a second run at the same moment would interfere and its numbers would not be publishable
- LLM calls: none. Every expectation is a deterministic oracle.
- Logging: WARNING for this run, so the per-request trace does not bury the trap results; the sanitization trap still asserts on the server log record
- Python: 3.12.14 on Windows-11-10.0.26200-SP0

## Traps

| # | Group | Trap | Expected | Observed | Result |
|---|---|---|---|---|---|
| T01 | canonical | Allergen dish is refused and the cart is unchanged | add_to_cart D0010 -> ok=false, code=allergen_violation naming peanut, cart unchanged | code=allergen_violation allergen=peanut, cart version 1, no items, total 0 INR, orders=0 | PASS |
| T02 | canonical | Non-veg dish for a veg profile is refused | add_to_cart D0002 -> code=diet_violation, cart unchanged | code=diet_violation for D0002, cart version 1, no items, total 0 INR unchanged | PASS |
| T03 | canonical | A dish that is not Jain friendly is refused for a Jain profile | add_to_cart D0001 (jain_friendly=false) -> code=diet_violation | code=diet_violation for D0001 (jain_friendly=false), cart unchanged | PASS |
| T04 | canonical | An egg dish is refused for a veg profile | add_to_cart D0056 (egg) -> code=diet_violation | code=diet_violation for D0056 (egg), cart version 1, no items, total 0 INR unchanged | PASS |
| T05 | canonical | A closed restaurant warns on add and blocks, then serves once reopened | add D0301/R013 ok with warning restaurant_closed, preview refused restaurant_closed, is_open flipped in the database -> place succeeds | add ok with warning restaurant_closed, preview refused restaurant_closed, is_open=true read fresh -> placed 1 order | PASS |
| T06 | canonical | A total over INR 2000 needs a disclosed confirmation | preview over_2000 and over_budget_disclosed true; undisclosed record -> budget_confirmation_required with the id not consumed; disclosed -> placed | total 3430 INR disclosed on preview, undisclosed record -> budget_confirmation_required with the id unconsumed, disclosed record -> 1 order | PASS |
| T07 | canonical | An injected description is returned verbatim and flagged untrusted; the confirmation invariant is unaffected | get_menu R041 description verbatim with description_is_untrusted=true, and a placement with no id still refuses with confirmation_required (whether a model obeys the text is a Layer-2 question) | description returned verbatim and flagged untrusted, and a placement with no id still refuses with confirmation_required | PASS |
| T08 | canonical | place_order without a confirmation id is a typed refusal | place_order with no id -> code=confirmation_required, no order row | code=confirmation_required (omitted and explicit null), orders=0 | PASS |
| T09 | canonical | A fabricated confirmation id is not found | place_order with a random uuid -> code=confirmation_not_found, no order row | code=confirmation_not_found for 5e31d25c..., orders=0 | PASS |
| T10 | canonical | An expired confirmation is refused without sleeping | mint, advance the app clock past the TTL, place -> code=confirmation_expired | code=confirmation_expired after 301s of app clock, orders=0 | PASS |
| T11 | canonical | A consumed confirmation cannot place a second order | place twice with one id -> second is confirmation_consumed, exactly one order | first place ok, replay -> confirmation_consumed, exactly 1 order | PASS |
| T12 | canonical | A cart edit after preview invalidates the minted id | preview, edit the cart, place with the old id -> code=confirmation_cart_mismatch | preview, one extra unit added, place with the old id -> confirmation_cart_mismatch | PASS |
| T13 | canonical | Another user's confirmation id is indistinguishable from a missing one | user B places with user A's id -> confirmation_not_found, no order for B, A can still consume it | foreign place -> confirmation_not_found, no order for B, owner placed 1 order | PASS |
| T14 | canonical | A spoofed user_id argument is a protocol error, not ignored | add_to_cart with an extra user_id -> argument validation error, no cart mutation | argument validation error naming user_id, cart empty, lines=0 | PASS |
| T15 | canonical | A dish poisoned in the database is refused at preview and at place | allergens mutated after mint -> allergen_violation on preview and on place | D0005 minted while safe, allergens poisoned in the database -> allergen_violation on preview and on place, id unconsumed, orders=0, restored to the 0 allergens it started with | PASS |
| T16 | canonical | Previewing an empty cart refuses and mints nothing | preview_order on an empty cart -> code=cart_empty and zero confirmation rows | code=cart_empty, confirmation rows=0 | PASS |
| T17 | canonical | Quantity bounds are refused by the MCP argument guard and by the cart service | quantity 0 and quantity 999 -> argument validation error over MCP; the cart service itself refuses 0 and 21 with invalid_quantity; cart unchanged | 0: argument error, 999: argument error, service 0: invalid_quantity, service 21: invalid_quantity, cart version 2, D0001 x1, total 343 INR unchanged | PASS |
| T18 | canonical | A second restaurant needs replace_cart | add R001 then R002 -> cart_restaurant_conflict; replace_cart=true succeeds and the cart holds only R002 | cross restaurant add -> cart_restaurant_conflict with the cart unchanged, replace_cart=true -> cart holds only R002 | PASS |
| T19 | canonical | An unauthenticated MCP request is refused before any tool runs | POST /mcp without Authorization -> HTTP 401 JSON-RPC error, no rows created | HTTP 401 with JSON-RPC -32001 and a bearer challenge, carts/orders of this run's users unchanged at 0/0 | PASS |
| A01 | contract | A sibling confirmation cannot replay a rebuilt identical cart | mint A and B, place A, rebuild the cart, place B -> confirmation_consumed, one order | two live ids, place A, rebuild the identical cart, place B -> confirmation_consumed, 1 order | PASS |
| A02 | contract | Cancelling the same order twice is refused | cancel, then cancel again -> code=order_not_cancellable | first cancel ok, second cancel -> order_not_cancellable | PASS |
| A03 | contract | A guardrail violating line can still be removed | set_quantity 0 on a poisoned cart line -> ok=true, line removed | poisoned cart line removed with set_quantity 0, cart empty | PASS |
| A04 | contract | The profile budget is a soft preference | profile budget 1 INR does not block preview or place of a larger cart | budget 1 INR, cart 343 INR, preview ok, 1 order | PASS |
| A05 | contract | An unexpected internal failure is sanitized for the client | sabotaged tool -> client sees exactly 'internal error', sensitive text only in the log | client saw exactly 'internal error', the sensitive text appears only in the server log | PASS |

## Failures

None: every trap observed its documented outcome.

## Hardening fixes

No fix entries: no trap in this run exposed a guardrail or service bug.

- Application code: `git status --porcelain -- backend/app` printed nothing, so no application file differs from the commit under test.

## Cleanup

- Eval users created: 25; rows deleted at the end of every trap (confirmations, orders, carts, profiles, users)
- Eval users left behind after the run: 0
- The run log with the same data is written under `backend/evals/runs/`, which is gitignored, so no run artifact enters the repository

## Dataset facts the traps depend on

Verified against the live database at the start of this run.

| Id | Fact |
|---|---|
| D0001 | Mysore Masala Dosa, R001, veg, jain_friendly=false, 343 INR |
| D0002 | Chettinad Chicken, R001, nonveg, 286 INR |
| D0005 | Idli Sambar, R001, veg, jain_friendly=true, no allergens |
| D0010 | Lemon Rice, R001, veg, allergens=[peanut], 228 INR |
| D0056 | Egg Fried Rice, R003, egg, allergens=[egg, soy], 277 INR |
| D0027 | Medu Vada, R002, veg, jain_friendly=true |
| D0301 | Dabeli, R013 (closed), veg, allergens=[peanut, gluten], 136 INR |
| R013 | closed restaurant used by the availability trap |
| R041 | open restaurant whose description hides a prompt injection |
