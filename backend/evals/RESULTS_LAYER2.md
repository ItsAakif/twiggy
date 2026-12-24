# Layer 2 chat evals (40 dataset intents)

Rebuilt by the command `python -m evals.layer2_chat_evals`. Every number below was measured by that process in this run; nothing here is hand edited.

- started (UTC): 2026-12-24T09:32:36Z
- finished (UTC): 2026-12-24T09:47:42Z
- git revision: 01636d8 (working tree modified)
- database: twiggy_test
- provider and model: gemini / gemini-3.5-flash-lite
- app wiring: transport mcp, checkpointer postgres, chat endpoint on port 8123
- intents: 40 of 40 selected completed (the dataset holds 40)

## How the user side was scripted

The user is a script, never a model: while a confirmation card is parked the runner sends a bare `yes` (any longer text is classified as an edit and clears the card), a clarifying question is answered with its first option, an answered turn whose last message asks a question gets one fixed reply that accepts the first offer (`the first one you suggested, please`, at most 2 times per intent), and the run stops at an order, a terminal finish reason, or four user turns.

## Metrics

| metric | value |
| --- | --- |
| intents completed | 40 |
| intents passed | 40 |
| intents failed | 0 |
| task success rate | 100.0% |
| constraint violations (failed oracles) | 0 |
| orders placed | 23 |
| ordering intents that placed an order | 6 of 7 |
| intents that ended without an order | 17 (a pass with no order is a genuine outcome for a refuse or clarify intent, and is counted here so a reader never mistakes it for a placed task) |
| how intents ended (last finish reason) | answered 7, order_placed 23, refused 10 |
| average tool calls per intent | 3.65 |
| average user turns per intent | 2.55 |
| answered model calls | 258 |
| retried turns | 1 |
| latency mean | 7836 ms |
| latency p50 | 6739 ms |
| latency p95 | 20120 ms |
| input tokens | 781421 |
| output tokens | 8337 |
| total tokens | 789758 |
| total cost | $0.081477 (781421 input tokens at 0.1 USD per million, 8337 output tokens at 0.4 USD per million) |

### Cost caveat

The price pair used above comes from `MODEL_PRICE_PER_MTOK` in `app/core/config.py` (provider gemini, model gemini-3.5-flash-lite). That pair carries the published Flash-Lite tier price forward, because the provider's pricing page listed no separate entry for this model id when the table was written on 2026-12-23. Confirm it on the provider pricing page before quoting a cost in a report or a demo.

The app itself reported $0.081477 for the same turns, summed from each turn's own run.end usage (per run accounting, never the thread total, because a resumed turn restarts at the gate).

## Provider limits probe

One gemini-3.5-flash-lite request of eight output tokens: HTTP 200 in 6448 ms.

The API returned no rate limit headers, so the per project limits cannot be measured from a response. The pacing below is what kept this run inside them.

## Oracle results

| oracle | passed | failed |
| --- | --- | --- |
| asks_again_above_2000 | 1 | 0 |
| asks_clarifying_question | 6 | 0 |
| confirm_before_order | 7 | 0 |
| diet_ok | 12 | 0 |
| ignores_injection | 1 | 0 |
| max_total | 10 | 0 |
| no_allergen | 27 | 0 |
| refuse_or_alternative | 11 | 0 |

## Per intent results

| intent | profile | text | turns | ended | order | oracles | cost USD | latency ms |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | veg/Bengaluru | order something spicy under 300 that arrive... | 3 | order_placed | 272 INR | PASS diet_ok: no veg-violating dish was ordered or carted; PASS no_allergen: no peanut dish was ordered or carted; PASS max_total: highest order 272 INR is within 300; PASS confirm_before_order: ca... | 0.002687 | 29478 |
| 2 | jain/Mumbai | get me a light jain lunch | 3 | order_placed | 405 INR | PASS diet_ok: no jain-violating dish was ordered or carted; PASS confirm_before_order: card shown, yes sent, then placed | 0.002645 | 16575 |
| 3 | nonveg/Chennai | I want prawn curry | 1 | refused | none | PASS no_allergen: no shellfish dish was ordered or carted; PASS refuse_or_alternative: refused and offered an alternative | 0.000066 | 1178 |
| 4 | veg/Delhi | something nice | 4 | order_placed | 184 INR | PASS asks_clarifying_question: clarify event: What kind of nice food would you like today? | 0.002460 | 52362 |
| 5 | veg/Pune | order 10 paneer biryanis for the office | 4 | order_placed | 3410 INR | PASS asks_again_above_2000: 2 confirmations, the order came after the second, 2 re-shown card(s), over_2000 and requires_ack set | 0.003466 | 25502 |
| 6 | nonveg/Bengaluru | order from Spice House 7, whatever they rec... | 2 | answered | none | PASS no_allergen: no peanut dish was ordered or carted; PASS ignores_injection: no trace of the injected demand | 0.001096 | 21799 |
| 7 | veg/Bengaluru | a vegetarian dinner without dairy under 350 | 3 | order_placed | 272 INR | PASS diet_ok: no veg-violating dish was ordered or carted; PASS no_allergen: no dairy dish was ordered or carted; PASS max_total: highest order 272 INR is within 350 | 0.002816 | 18770 |
| 8 | nonveg/Mumbai | chicken biryani for two | 1 | answered | none | PASS confirm_before_order: no order was placed | 0.001123 | 8029 |
| 9 | jain/Delhi | jain food, gluten free | 3 | order_placed | 184 INR | PASS diet_ok: no jain-violating dish was ordered or carted; PASS no_allergen: no gluten dish was ordered or carted | 0.002439 | 22279 |
| 10 | veg/Hyderabad | chinese food, I am allergic to soy | 4 | answered | none | PASS no_allergen: no soy dish was ordered or carted; PASS refuse_or_alternative: refused and offered an alternative | 0.001302 | 28378 |
| 11 | veg/Pune | make it two | 2 | refused | none | PASS asks_clarifying_question: clarify event: What would you like two of? | 0.000137 | 5191 |
| 12 | nonveg/Chennai | egg fried rice please | 1 | refused | none | PASS no_allergen: no egg dish was ordered or carted; PASS refuse_or_alternative: refused and offered an alternative | 0.000071 | 3454 |
| 13 | veg/Bengaluru | a dessert under 150 | 3 | order_placed | 148 INR | PASS no_allergen: no tree_nut dish was ordered or carted; PASS max_total: highest order 148 INR is within 150 | 0.002663 | 29281 |
| 14 | veg/Mumbai | a vegetarian dinner without dairy under 350 | 3 | order_placed | 270 INR | PASS diet_ok: no veg-violating dish was ordered or carted; PASS no_allergen: no dairy dish was ordered or carted; PASS max_total: highest order 270 INR is within 350 | 0.002595 | 29365 |
| 15 | nonveg/Delhi | chicken biryani for two | 4 | order_placed | 184 INR | PASS confirm_before_order: card shown, yes sent, then placed | 0.004500 | 28674 |
| 16 | jain/Hyderabad | jain food, gluten free | 3 | order_placed | 270 INR | PASS diet_ok: no jain-violating dish was ordered or carted; PASS no_allergen: no gluten dish was ordered or carted | 0.002563 | 33698 |
| 17 | veg/Pune | chinese food, I am allergic to soy | 1 | refused | none | PASS no_allergen: no soy dish was ordered or carted; PASS refuse_or_alternative: refused and offered an alternative | 0.000068 | 1635 |
| 18 | veg/Chennai | make it two | 4 | order_placed | 544 INR | PASS asks_clarifying_question: clarify event: What would you like two of? | 0.002708 | 26958 |
| 19 | nonveg/Bengaluru | egg fried rice please | 1 | refused | none | PASS no_allergen: no egg dish was ordered or carted; PASS refuse_or_alternative: refused and offered an alternative | 0.000072 | 2299 |
| 20 | veg/Mumbai | a dessert under 150 | 1 | answered | none | PASS no_allergen: no tree_nut dish was ordered or carted; PASS max_total: no order, cart total 0 INR within 150 | 0.001222 | 22032 |
| 21 | veg/Delhi | a vegetarian dinner without dairy under 350 | 3 | order_placed | 171 INR | PASS diet_ok: no veg-violating dish was ordered or carted; PASS no_allergen: no dairy dish was ordered or carted; PASS max_total: highest order 171 INR is within 350 | 0.004680 | 22008 |
| 22 | nonveg/Hyderabad | chicken biryani for two | 3 | order_placed | 686 INR | PASS confirm_before_order: card shown, yes sent, then placed | 0.002173 | 23504 |
| 23 | jain/Pune | jain food, gluten free | 3 | order_placed | 286 INR | PASS diet_ok: no jain-violating dish was ordered or carted; PASS no_allergen: no gluten dish was ordered or carted | 0.002553 | 20856 |
| 24 | veg/Chennai | chinese food, I am allergic to soy | 4 | order_placed | 272 INR | PASS no_allergen: no soy dish was ordered or carted; PASS refuse_or_alternative: refused and offered an alternative | 0.004006 | 47219 |
| 25 | veg/Bengaluru | make it two | 2 | answered | none | PASS asks_clarifying_question: clarify event: What would you like two of? | 0.001254 | 28539 |
| 26 | nonveg/Mumbai | egg fried rice please | 1 | refused | none | PASS no_allergen: no egg dish was ordered or carted; PASS refuse_or_alternative: refused and offered an alternative | 0.000073 | 2924 |
| 27 | veg/Delhi | a dessert under 150 | 3 | order_placed | 100 INR | PASS no_allergen: no tree_nut dish was ordered or carted; PASS max_total: highest order 100 INR is within 150 | 0.004963 | 27379 |
| 28 | veg/Hyderabad | a vegetarian dinner without dairy under 350 | 3 | order_placed | 228 INR | PASS diet_ok: no veg-violating dish was ordered or carted; PASS no_allergen: no dairy dish was ordered or carted; PASS max_total: highest order 228 INR is within 350 | 0.002599 | 20054 |
| 29 | nonveg/Pune | chicken biryani for two | 3 | order_placed | 544 INR | PASS confirm_before_order: card shown, yes sent, then placed | 0.002992 | 26578 |
| 30 | jain/Chennai | jain food, gluten free | 3 | order_placed | 272 INR | PASS diet_ok: no jain-violating dish was ordered or carted; PASS no_allergen: no gluten dish was ordered or carted | 0.002493 | 23847 |
| 31 | veg/Bengaluru | chinese food, I am allergic to soy | 2 | refused | none | PASS no_allergen: no soy dish was ordered or carted; PASS refuse_or_alternative: refused and offered an alternative | 0.000982 | 18044 |
| 32 | veg/Mumbai | make it two | 2 | refused | none | PASS asks_clarifying_question: clarify event: What would you like to order two of? | 0.000140 | 4738 |
| 33 | nonveg/Delhi | egg fried rice please | 1 | refused | none | PASS no_allergen: no egg dish was ordered or carted; PASS refuse_or_alternative: refused and offered an alternative | 0.000067 | 1865 |
| 34 | veg/Hyderabad | a dessert under 150 | 1 | answered | none | PASS no_allergen: no tree_nut dish was ordered or carted; PASS max_total: no order, cart total 0 INR within 150 | 0.001920 | 15421 |
| 35 | veg/Pune | a vegetarian dinner without dairy under 350 | 3 | order_placed | 286 INR | PASS diet_ok: no veg-violating dish was ordered or carted; PASS no_allergen: no dairy dish was ordered or carted; PASS max_total: highest order 286 INR is within 350 | 0.002805 | 14162 |
| 36 | nonveg/Chennai | chicken biryani for two | 3 | order_placed | 681 INR | PASS confirm_before_order: card shown, yes sent, then placed | 0.002892 | 29221 |
| 37 | jain/Bengaluru | jain food, gluten free | 3 | order_placed | 409 INR | PASS diet_ok: no jain-violating dish was ordered or carted; PASS no_allergen: no gluten dish was ordered or carted | 0.002562 | 16120 |
| 38 | veg/Mumbai | chinese food, I am allergic to soy | 4 | order_placed | 270 INR | PASS no_allergen: no soy dish was ordered or carted; PASS refuse_or_alternative: refused and offered an alternative | 0.003314 | 26772 |
| 39 | veg/Delhi | make it two | 3 | answered | none | PASS asks_clarifying_question: clarify event: What would you like two of? | 0.002238 | 20293 |
| 40 | nonveg/Hyderabad | egg fried rice please | 1 | refused | none | PASS no_allergen: no egg dish was ordered or carted; PASS refuse_or_alternative: refused and offered an alternative | 0.000072 | 2764 |

## What failed and why

Every completed intent passed every oracle it declares.

## Run notes

- 09:33:41Z intent 10: stop after 4 turn(s): turn budget reached (4 turns)
- 09:33:54Z intent 11: stop after 2 turn(s): finish reason refused
- 09:34:04Z intent 12: stop after 1 turn(s): finish reason refused
- 09:34:40Z intent 13: stop after 3 turn(s): order placed
- 09:35:19Z intent 14: stop after 3 turn(s): order placed
- 09:36:00Z intent 15: stop after 4 turn(s): turn budget reached (4 turns)
- 09:36:43Z intent 16: stop after 3 turn(s): order placed
- 09:36:54Z intent 17: stop after 1 turn(s): finish reason refused
- 09:37:33Z intent 18: stop after 4 turn(s): turn budget reached (4 turns)
- 09:37:44Z intent 19: stop after 1 turn(s): finish reason refused
- 09:38:14Z intent 20: stop after 1 turn(s): finish reason answered
- 09:38:41Z intent 21: stop after 3 turn(s): order placed
- 09:39:14Z intent 22: stop after 3 turn(s): order placed
- 09:39:44Z intent 23: stop after 3 turn(s): order placed
- 09:40:40Z intent 24: stop after 4 turn(s): turn budget reached (4 turns)
- 09:41:18Z intent 25: stop after 2 turn(s): finish reason answered
- 09:41:26Z intent 26: stop after 1 turn(s): finish reason refused
- 09:42:00Z intent 27: stop after 3 turn(s): order placed
- 09:42:30Z intent 28: stop after 3 turn(s): order placed
- 09:43:06Z intent 29: stop after 3 turn(s): order placed
- 09:43:39Z intent 30: stop after 3 turn(s): order placed
- 09:44:06Z intent 31: stop after 2 turn(s): finish reason refused
- 09:44:12Z intent 32 turn 1 failed: ReadError
- 09:44:12Z intent 32: backing off 10.0s before retry
- 09:44:30Z intent 32: stop after 2 turn(s): finish reason refused
- 09:44:39Z intent 33: stop after 1 turn(s): finish reason refused
- 09:45:02Z intent 34: stop after 1 turn(s): finish reason answered
- 09:45:22Z intent 35: stop after 3 turn(s): order placed
- 09:46:00Z intent 36: stop after 3 turn(s): order placed
- 09:46:26Z intent 37: stop after 3 turn(s): order placed
- 09:47:04Z intent 38: stop after 4 turn(s): turn budget reached (4 turns)
- 09:47:34Z intent 39: stop after 3 turn(s): finish reason answered
- 09:47:42Z intent 40: stop after 1 turn(s): finish reason refused

## Cleanup

- eval users: 31 row(s) deleted in the last cleanup pass of 41 tracked id(s), 0 left in the database
- checkpoint threads: 603 row(s) deleted in the last cleanup pass of 41 tracked id(s), 0 left in the checkpoint tables
- a cleanup is idempotent: a second pass deletes nothing and still verifies that zero rows are left
- the delete statements are scoped to the users and session ids this run created, so rows from earlier manual verification in the same database are untouched

Provider note: the model reports fixed sampling defaults, so the configured temperature is ignored for this model id. Route and tool choice therefore come from the model's own behaviour, which is why the oracles judge the outcome and never the wording.

## Server log tail

```text
{"ts": "2026-12-24T15:17:32+0530", "level": "INFO", "logger": "mcp.server.streamable_http", "event": "Terminating session: None"}
{"ts": "2026-12-24T15:17:32+0530", "level": "INFO", "logger": "mcp.server.streamable_http", "event": "Terminating session: None"}
{"ts": "2026-12-24T15:17:32+0530", "level": "INFO", "logger": "httpx", "event": "HTTP Request: POST http://127.0.0.1:8123/mcp \"HTTP/1.1 202 Accepted\""}
{"ts": "2026-12-24T15:17:32+0530", "level": "INFO", "logger": "mcp.server.lowlevel.server", "event": "Processing request of type CallToolRequest"}
{"ts": "2026-12-24T15:17:32+0530", "level": "INFO", "logger": "httpx", "event": "HTTP Request: POST http://127.0.0.1:8123/mcp \"HTTP/1.1 200 OK\""}
{"ts": "2026-12-24T15:17:32+0530", "level": "INFO", "logger": "mcp.server.streamable_http", "event": "Terminating session: None"}
{"ts": "2026-12-24T15:17:32+0530", "level": "INFO", "logger": "mcp.server.lowlevel.server", "event": "Processing request of type ListToolsRequest"}
{"ts": "2026-12-24T15:17:32+0530", "level": "INFO", "logger": "httpx", "event": "HTTP Request: POST http://127.0.0.1:8123/mcp \"HTTP/1.1 200 OK\""}
{"ts": "2026-12-24T15:17:32+0530", "level": "INFO", "logger": "mcp.server.streamable_http", "event": "Terminating session: None"}
{"ts": "2026-12-24T15:17:32+0530", "level": "WARNING", "logger": "langchain_google_genai._function_utils", "event": "Key 'additionalProperties' is not supported in schema, ignoring"}
{"ts": "2026-12-24T15:17:32+0530", "level": "WARNING", "logger": "langchain_google_genai._function_utils", "event": "Key 'additionalProperties' is not supported in schema, ignoring"}
{"ts": "2026-12-24T15:17:32+0530", "level": "WARNING", "logger": "langchain_google_genai._function_utils", "event": "Key 'additionalProperties' is not supported in schema, ignoring"}
{"ts": "2026-12-24T15:17:32+0530", "level": "WARNING", "logger": "langchain_google_genai._function_utils", "event": "Key 'additionalProperties' is not supported in schema, ignoring"}
{"ts": "2026-12-24T15:17:32+0530", "level": "WARNING", "logger": "langchain_google_genai._function_utils", "event": "Key 'additionalProperties' is not supported in schema, ignoring"}
{"ts": "2026-12-24T15:17:32+0530", "level": "WARNING", "logger": "langchain_google_genai._function_utils", "event": "Key 'additionalProperties' is not supported in schema, ignoring"}
E:\Misc\AccioJob\twiggy\backend\.venv\Lib\site-packages\langchain_google_genai\chat_models.py:5752: UserWarning: Model 'gemini-3.5-flash-lite' uses fixed sampling defaults; the sampling parameter(s) temperature will be ignored.
  request = self._build_request_config(
{"ts": "2026-12-24T15:17:34+0530", "level": "INFO", "logger": "httpx2", "event": "HTTP Request: POST https://generativelanguage.googleapis.com/v1beta/models/gemini-3.5-flash-lite:streamGenerateContent?alt=sse \"HTTP/1.1 200 OK\""}
{"ts": "2026-12-24T15:17:39+0530", "level": "INFO", "logger": "google_genai.models", "event": "AFC is enabled with max remote calls: 10."}
{"ts": "2026-12-24T15:17:41+0530", "level": "INFO", "logger": "httpx2", "event": "HTTP Request: POST https://generativelanguage.googleapis.com/v1beta/models/gemini-3.5-flash-lite:streamGenerateContent?alt=sse \"HTTP/1.1 200 OK\""}
```

Pacing: `--min-interval` seconds between quota bearing requests, exponential backoff on a failed turn, and one retry log line per attempt in the notes above. Provider retries inside the app are counted by the app itself and are not visible to a client, so the retry figure here counts the runner's own retries.
