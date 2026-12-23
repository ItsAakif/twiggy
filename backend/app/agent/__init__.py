"""The Genie agent: a LangGraph ordering assistant over the same MCP tools.

Why a package instead of one module: the agent is four separable concerns - which
model answers, what the model is allowed to know, how a turn is routed and gated,
and how the turn is streamed out - and each one is easier to defend and to test on
its own. Nothing in this package enforces a guardrail: allergen, diet, budget and
the confirmation id are decisions of app.guardrails and app.commerce. The agent
chooses wording and tool calls; the server decides what is allowed.
"""

from __future__ import annotations
